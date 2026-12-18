from __future__ import annotations

import asyncio
from collections.abc import Callable

import httpx
import pytest

from app.core.config import Settings
from app.services.ai import OllamaChat
from app.services.assistant import Components, Factories, local_loader
from app.services.audio import AudioBackend, AudioLevel, AudioUnavailableError
from app.services.stt import SpeechToText, SttError
from app.services.tts import Speaker, TextToSpeech, TtsError
from tests.fakes.assistant import FakeStt
from tests.fakes.audio import FakeBackend
from tests.fakes.tts import FakeTts


def ollama(up: bool = True) -> Callable[[Settings], OllamaChat]:
    def handler(request: httpx.Request) -> httpx.Response:
        if not up:
            raise httpx.ConnectError("refused")
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "fake:1b"}]})
        return httpx.Response(200, json={"done": True})

    def factory(settings: Settings) -> OllamaChat:
        client = httpx.AsyncClient(
            base_url="http://ollama.test", transport=httpx.MockTransport(handler)
        )
        return OllamaChat("http://ollama.test", "fake:1b", client=client)

    return factory


def working_stt(settings: Settings) -> tuple[SpeechToText, str]:
    return FakeStt(), "small (cpu)"


def working_tts(settings: Settings) -> tuple[TextToSpeech, str]:
    return FakeTts(), "pt_BR-cadu-medium"  # type: ignore[return-value]


def factories(**overrides: object) -> Factories:
    values: dict[str, object] = {
        "backend": FakeBackend,
        "stt": working_stt,
        "tts": working_tts,
        "llm": ollama(),
    }
    values.update(overrides)
    return Factories(**values)  # type: ignore[arg-type]


def load(settings: Settings, made: Factories) -> Components:
    levels: list[AudioLevel] = []
    return asyncio.run(local_loader(settings, made)(levels.append))


def test_everything_available(settings: Settings) -> None:
    components = load(settings, factories())
    assert components.voice_input and isinstance(components.speaker, Speaker)
    assert components.model == "fake:1b"
    assert components.input_device == "Microfone (Realtek(R) Audio)"
    assert components.output_device == "Alto-falantes (Realtek(R) Audio)"
    assert components.stt_model == "small (cpu)" and components.voice == "pt_BR-cadu-medium"
    assert components.warnings == ()


def test_without_audio_it_still_answers_in_text(settings: Settings) -> None:
    def no_audio() -> AudioBackend:
        raise AudioUnavailableError("PortAudio não encontrado.")

    components = load(settings, factories(backend=no_audio))
    assert not components.voice_input and components.speaker is None
    assert components.model == "fake:1b"
    assert components.warnings == ("Áudio indisponível (só texto): PortAudio não encontrado.",)


def test_recognition_failure_disables_only_voice_input(settings: Settings) -> None:
    def broken(settings: Settings) -> tuple[SpeechToText, str]:
        raise SttError("Não foi possível carregar o modelo de fala.")

    components = load(settings, factories(stt=broken))
    assert not components.voice_input and components.speaker is not None
    assert components.ready_event().input_device is None
    assert "Reconhecimento de fala indisponível" in components.warnings[0]


def test_voice_failure_disables_only_voice_output(settings: Settings) -> None:
    def broken(settings: Settings) -> tuple[TextToSpeech, str]:
        raise TtsError("Voz não encontrada.")

    components = load(settings, factories(tts=broken))
    assert components.voice_input and components.speaker is None
    assert components.warnings == ("Voz indisponível: Voz não encontrada.",)


def test_ollama_down_is_a_warning_not_a_failure(settings: Settings) -> None:
    components = load(settings, factories(llm=ollama(up=False)))
    assert components.model is None
    assert components.voice_input and components.speaker is not None
    assert components.warnings[0].startswith("Modelo de linguagem indisponível por enquanto:")


@pytest.mark.parametrize("field", ["audio_input_device", "audio_output_device"])
def test_missing_named_device_falls_back_with_a_warning(field: str) -> None:
    settings = Settings(**{field: "Headset que não existe"})  # type: ignore[arg-type]
    components = load(settings, factories())
    assert len(components.warnings) == 1
    assert "'Headset que não existe' não encontrado; usando o padrão" in components.warnings[0]


def test_named_microphone_is_used(settings: Settings) -> None:
    named = Settings(audio_input_device="headset usb")
    components = load(named, factories())
    assert components.input_device == "Headset USB"
