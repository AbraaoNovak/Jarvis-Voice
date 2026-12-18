"""Builds the assistant's components from the settings, degrading instead of failing.

The microphone with speech recognition, the voice and the language model are
prepared in parallel (each load takes seconds). If one part fails, the others
still work and the reason is reported as a warning: without a microphone,
typed questions are still answered; without a voice, answers are only written;
if Ollama is not running yet, the next question tries again. If the voice chosen
in the interface no longer loads, the one from the settings is used instead.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Generic, TypeVar

from app.core.config import Settings
from app.services.ai import AiError, OllamaChat, ollama_from_settings
from app.services.assistant.orchestrator import Components, LevelListener, Loader
from app.services.assistant.voice import VoiceLibrary, VoiceOutput, VoiceSetup
from app.services.audio import (
    AudioBackend,
    AudioDevice,
    AudioError,
    DeviceKind,
    DeviceSelection,
    Player,
    Recorder,
    list_devices,
    load_backend,
    select_device,
)
from app.services.stt import SpeechToText, SttError, WhisperEngine
from app.services.stt import config_from_settings as stt_config
from app.services.tts import Speaker, TextToSpeech, TtsError, VoiceChoice, library_from_settings

logger = logging.getLogger(__name__)

# The recorder's own limit sits just above the assistant's, which stops first.
RECORDER_MARGIN_SECONDS = 1.0


T = TypeVar("T")
Audio = tuple[AudioBackend, list[AudioDevice]]


@dataclass(frozen=True)
class _Loaded(Generic[T]):
    value: T | None
    detail: str | None = None  # model, device or voice name, for the ready event
    device: str | None = None
    warnings: tuple[str, ...] = ()


def _whisper(settings: Settings) -> tuple[SpeechToText, str]:
    engine = WhisperEngine(stt_config(settings))
    info = engine.load()
    return engine, f"{info.model} ({info.device})"


def _piper(settings: Settings) -> VoiceLibrary:
    return library_from_settings(
        settings,
        on_download=lambda voice: logger.info("downloading voice", extra={"voice": voice}),
    )


@dataclass(frozen=True)
class Factories:
    """What the loader creates; tests replace these with fakes."""

    backend: Callable[[], AudioBackend] = load_backend
    stt: Callable[[Settings], tuple[SpeechToText, str]] = _whisper
    voices: Callable[[Settings], VoiceLibrary] = _piper
    llm: Callable[[Settings], OllamaChat] = ollama_from_settings


def _select(
    devices: list[AudioDevice], kind: DeviceKind, wanted: str | None
) -> tuple[DeviceSelection, tuple[str, ...]]:
    selection = select_device(devices, kind, wanted)
    warnings: tuple[str, ...] = ()
    if selection.used_fallback:
        label = "Microfone" if kind is DeviceKind.INPUT else "Saída de áudio"
        warnings = (
            f"{label} '{wanted}' não encontrado; usando o padrão: {selection.device.name}.",
        )
    return selection, warnings


def _voice_input(
    settings: Settings,
    factories: Factories,
    audio: Audio | None,
    on_level: LevelListener,
) -> _Loaded[tuple[Recorder, SpeechToText]]:
    if audio is None:
        return _Loaded(None)
    backend, devices = audio
    try:
        selection, warnings = _select(devices, DeviceKind.INPUT, settings.audio_input_device)
        recorder = Recorder(
            backend,
            selection.device,
            max_seconds=settings.max_record_seconds + RECORDER_MARGIN_SECONDS,
            on_level=on_level,
        )
    except AudioError as exc:
        return _Loaded(None, warnings=(f"Microfone indisponível: {exc}",))
    try:
        stt, model = factories.stt(settings)
    except SttError as exc:
        return _Loaded(None, warnings=(*warnings, f"Reconhecimento de fala indisponível: {exc}"))
    return _Loaded((recorder, stt), model, selection.device.name, warnings)


def _load_voice(library: VoiceLibrary) -> tuple[TextToSpeech, VoiceChoice, tuple[str, ...]]:
    """The remembered voice, or the configured one if it fails. Raises if both fail."""
    choice = library.remembered()
    try:
        return library.load(choice.voice), choice, ()
    except (TtsError, OSError) as exc:
        fallback = library.default.voice
        if choice.voice == fallback:
            raise
        tts = library.load(fallback)
        warning = f"A voz escolhida ({choice.voice}) não carregou; usando {fallback}. {exc}"
        return tts, replace(choice, voice=fallback), (warning,)


def _voice_output(
    settings: Settings,
    factories: Factories,
    audio: Audio | None,
) -> _Loaded[tuple[VoiceOutput, VoiceSetup]]:
    if audio is None:
        return _Loaded(None)
    backend, devices = audio
    try:
        selection, warnings = _select(devices, DeviceKind.OUTPUT, settings.audio_output_device)
    except AudioError as exc:
        return _Loaded(None, warnings=(f"Saída de áudio indisponível: {exc}",))
    library = factories.voices(settings)
    try:
        tts, choice, fallback_warnings = _load_voice(library)
        catalog = tuple(library.catalog())
    except (TtsError, OSError) as exc:
        return _Loaded(None, warnings=(*warnings, f"Voz indisponível: {exc}"))
    speaker = Speaker(
        tts,
        Player(backend),
        selection.device,
        volume=settings.tts_volume,
        speed=choice.speed,
        pause_seconds=choice.pause_seconds,
    )
    setup = VoiceSetup(library, choice, catalog)
    return _Loaded(
        (speaker, setup), choice.voice, selection.device.name, (*warnings, *fallback_warnings)
    )


def _audio(factories: Factories) -> tuple[Audio | None, str | None]:
    try:
        backend = factories.backend()
        return (backend, list_devices(backend)), None
    except AudioError as exc:
        return None, f"Áudio indisponível (só texto): {exc}"


async def _language_model(llm: OllamaChat) -> _Loaded[str]:
    try:
        model = await llm.resolve_model()
        await llm.warm_up()
    except AiError as exc:
        return _Loaded(None, warnings=(f"Modelo de linguagem indisponível por enquanto: {exc}",))
    return _Loaded(model)


def local_loader(settings: Settings, factories: Factories | None = None) -> Loader:
    """The loader used by the server and ``jarvis-talk``: everything runs on this computer."""
    made = factories or Factories()

    async def load(on_level: LevelListener) -> Components:
        audio, audio_warning = await asyncio.to_thread(_audio, made)
        llm = made.llm(settings)
        try:
            voice_in, voice_out, language = await asyncio.gather(
                asyncio.to_thread(_voice_input, settings, made, audio, on_level),
                asyncio.to_thread(_voice_output, settings, made, audio),
                _language_model(llm),
            )
        except BaseException:
            await llm.aclose()
            raise
        recorder, stt = voice_in.value if voice_in.value is not None else (None, None)
        speaker, voices = voice_out.value if voice_out.value is not None else (None, None)
        warnings = (
            *((audio_warning,) if audio_warning else ()),
            *voice_in.warnings,
            *voice_out.warnings,
            *language.warnings,
        )
        return Components(
            llm=llm,
            recorder=recorder,
            stt=stt,
            speaker=speaker,
            model=language.value,
            input_device=voice_in.device,
            output_device=voice_out.device,
            stt_model=voice_in.detail,
            voices=voices,
            warnings=warnings,
            close=llm.aclose,
        )

    return load
