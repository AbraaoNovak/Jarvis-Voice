"""Piper text-to-speech engine (local, CPU).

The only module that imports ``piper_tts`` (GPL-3.0-or-later; see TD-05 in
docs/TECHNOLOGY_DECISIONS.md). It runs on the CPU on purpose: Piper is many times
faster than real time there, and the GPU memory stays for speech recognition and
the language model. Texts are never logged.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
import numpy.typing as npt

from app.core.config import Settings
from app.services.tts.base import SpeechAudio, TtsEngineInfo, TtsError, VoiceNotFoundError
from app.services.tts.voices import (
    Downloader,
    declared_license,
    download_voice,
    hf_downloader,
    voice_files,
)

logger = logging.getLogger(__name__)

WARM_UP_TEXT = "Olá."


class _Chunk(Protocol):
    @property
    def audio_float_array(self) -> npt.NDArray[np.float32]: ...

    @property
    def sample_rate(self) -> int: ...


class _Voice(Protocol):
    def synthesize(self, text: str, length_scale: float) -> Iterable[_Chunk]: ...


VoiceLoader = Callable[[Path, Path], _Voice]


class _PiperVoiceAdapter:
    """Narrows ``piper_tts.PiperVoice`` to what Jarvis uses."""

    def __init__(self, model: Path, config: Path) -> None:
        from piper_tts import PiperVoice

        self._voice = PiperVoice.load(model, config_path=config, use_cuda=False)

    def synthesize(self, text: str, length_scale: float) -> Iterable[_Chunk]:
        from piper_tts import SynthesisConfig

        return self._voice.synthesize(text, SynthesisConfig(length_scale=length_scale))


@dataclass(frozen=True)
class PiperConfig:
    voice: str
    voices_dir: Path
    revision: str = "main"
    speed: float = 1.0  # 1.0 = the voice's natural pace; 1.2 = 20% faster
    allow_download: bool = True

    def __post_init__(self) -> None:
        if not 0.5 <= self.speed <= 2.0:
            raise ValueError("speed must be between 0.5 and 2.0")


class PiperEngine:
    """``TextToSpeech`` with Piper. ``load`` and ``synthesize`` are thread-safe."""

    def __init__(
        self,
        config: PiperConfig,
        *,
        voice_loader: VoiceLoader = _PiperVoiceAdapter,
        downloader: Downloader = hf_downloader,
        on_download: Callable[[str], None] | None = None,
    ) -> None:
        self._config = config
        self._voice_loader = voice_loader
        self._downloader = downloader
        self._on_download = on_download
        self._lock = threading.Lock()
        self._voice: _Voice | None = None
        self._info: TtsEngineInfo | None = None

    @property
    def info(self) -> TtsEngineInfo | None:
        return self._info

    def load(self) -> TtsEngineInfo:
        with self._lock:
            if self._info is None:
                self._info = self._load()
            return self._info

    def _load(self) -> TtsEngineInfo:
        started = time.perf_counter()
        files = voice_files(self._config.voices_dir, self._config.voice)
        if not files.installed:
            if not self._config.allow_download:
                raise VoiceNotFoundError(f"A voz '{self._config.voice}' não está instalada.")
            if self._on_download is not None:
                self._on_download(self._config.voice)
            files = download_voice(
                self._config.voices_dir,
                self._config.voice,
                self._config.revision,
                self._downloader,
            )
        try:
            self._voice = self._voice_loader(files.model, files.config)
            # The first synthesis initializes espeak-ng and ONNX Runtime: pay it now.
            warm_up = self._run(WARM_UP_TEXT)
        except TtsError:
            raise
        except Exception as exc:
            self._voice = None
            raise TtsError(
                f"A voz '{self._config.voice}' não pôde ser carregada ({type(exc).__name__}). "
                "Se os arquivos estiverem corrompidos, apague a pasta da voz em data/models/piper."
            ) from exc
        info = TtsEngineInfo(
            engine="piper",
            voice=self._config.voice,
            device="cpu",
            sample_rate=warm_up.sample_rate,
            load_seconds=time.perf_counter() - started,
            license=declared_license(files.card),
        )
        logger.info(
            "tts voice loaded",
            extra={"voice": info.voice, "load_s": round(info.load_seconds, 3)},
        )
        return info

    def synthesize(self, text: str) -> SpeechAudio:
        self.load()
        return self._run(text)

    def _run(self, text: str) -> SpeechAudio:
        voice = self._voice
        if voice is None:
            raise TtsError("A voz não está carregada.")
        try:
            chunks = list(voice.synthesize(text.strip(), 1.0 / self._config.speed))
        except Exception as exc:
            raise TtsError(f"Falha ao sintetizar a fala ({type(exc).__name__}).") from exc
        if not chunks:  # nothing speakable, e.g. only punctuation
            return SpeechAudio(np.zeros(0, np.float32), self._fallback_rate())
        samples = np.concatenate([np.asarray(c.audio_float_array, np.float32) for c in chunks])
        return SpeechAudio(samples, int(chunks[0].sample_rate))

    def _fallback_rate(self) -> int:
        return self._info.sample_rate if self._info is not None else 22050


def config_from_settings(settings: Settings) -> PiperConfig:
    return PiperConfig(
        voice=settings.tts_voice,
        voices_dir=settings.voices_dir,
        revision=settings.tts_voice_revision,
        speed=settings.tts_speed,
    )
