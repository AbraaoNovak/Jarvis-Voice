"""faster-whisper engine with GPU detection and automatic CPU fallback."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
import numpy.typing as npt

from app.core.config import Settings
from app.services.stt.base import STT_SAMPLE_RATE, SttEngineInfo, SttError, Transcript
from app.services.stt.cuda import prepare_cuda_libraries

Device = Literal["cuda", "cpu"]

DEFAULT_MODEL: dict[Device, str] = {"cuda": "large-v3-turbo", "cpu": "small"}
DEFAULT_COMPUTE_TYPE: dict[Device, str] = {"cuda": "float16", "cpu": "int8"}
MIN_AUDIO_SECONDS = 0.1

# (model, device, compute_type, download_root) -> object with a faster-whisper ``transcribe``
ModelFactory = Callable[[str, str, str, str], Any]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WhisperConfig:
    model: str | None  # None: DEFAULT_MODEL for the device in use
    device: Literal["auto", "cuda", "cpu"]
    compute_type: str  # "auto": DEFAULT_COMPUTE_TYPE for the device in use
    language: str
    beam_size: int
    download_dir: Path


def create_whisper_model(model: str, device: str, compute_type: str, download_root: str) -> Any:
    prepare_cuda_libraries()
    from faster_whisper import WhisperModel  # heavy import, deferred until needed

    return WhisperModel(
        model, device=device, compute_type=compute_type, download_root=download_root
    )


def cuda_device_count() -> int:
    prepare_cuda_libraries()
    try:
        import ctranslate2

        return int(ctranslate2.get_cuda_device_count())
    except Exception:
        return 0


class WhisperEngine:
    """``SpeechToText`` backed by faster-whisper. Thread-safe; one transcription at a time."""

    def __init__(
        self,
        config: WhisperConfig,
        *,
        model_factory: ModelFactory = create_whisper_model,
        cuda_probe: Callable[[], int] = cuda_device_count,
    ) -> None:
        self._config = config
        self._model_factory = model_factory
        self._cuda_probe = cuda_probe
        self._lock = threading.Lock()
        self._model: Any = None
        self._info: SttEngineInfo | None = None

    def load(self) -> SttEngineInfo:
        with self._lock:
            if self._info is None:
                self._info = self._load()
            return self._info

    def _load(self) -> SttEngineInfo:
        started = time.perf_counter()
        wants_gpu = self._config.device == "cuda" or (
            self._config.device == "auto" and self._cuda_probe() > 0
        )
        fell_back = False
        if wants_gpu:
            try:
                return self._load_on("cuda", started, fell_back=False)
            except Exception as exc:
                fell_back = True
                logger.warning(
                    "STT could not use the GPU; falling back to CPU",
                    extra={"error": type(exc).__name__, "detail": str(exc)[:300]},
                )
        try:
            return self._load_on("cpu", started, fell_back=fell_back)
        except Exception as exc:
            raise SttError(f"Não foi possível carregar o modelo de fala: {exc}") from exc

    def _load_on(self, device: Device, started: float, *, fell_back: bool) -> SttEngineInfo:
        model_name = self._config.model or DEFAULT_MODEL[device]
        compute_type = self._config.compute_type
        if compute_type == "auto" or (fell_back and device == "cpu"):
            compute_type = DEFAULT_COMPUTE_TYPE[device]
        self._config.download_dir.mkdir(parents=True, exist_ok=True)
        model = self._model_factory(
            model_name, device, compute_type, str(self._config.download_dir)
        )
        # CUDA libraries load lazily: a short warm-up surfaces missing DLLs now,
        # not on the user's first sentence, and makes the first request faster.
        self._run(model, np.zeros(STT_SAMPLE_RATE, dtype=np.float32))
        self._model = model
        info = SttEngineInfo(
            engine="faster-whisper",
            model=model_name,
            device=device,
            compute_type=compute_type,
            load_seconds=round(time.perf_counter() - started, 2),
            fell_back_to_cpu=fell_back,
        )
        logger.info(
            "STT model loaded",
            extra={"model": model_name, "device": device, "compute_type": compute_type},
        )
        return info

    def _run(self, model: Any, samples: npt.NDArray[np.float32]) -> str:
        segments, _info = model.transcribe(
            samples,
            language=self._config.language,
            beam_size=self._config.beam_size,
            vad_filter=True,  # Silero VAD bundled with faster-whisper: skips silence
            condition_on_previous_text=False,
            without_timestamps=True,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()

    def transcribe(self, samples: npt.NDArray[np.float32]) -> Transcript:
        audio = np.asarray(samples, dtype=np.float32)
        if audio.ndim != 1:
            raise ValueError("expected mono audio (1-D array)")
        if not np.isfinite(audio).all():
            raise ValueError("audio contains NaN or infinite values")
        audio_seconds = audio.size / STT_SAMPLE_RATE
        if audio_seconds < MIN_AUDIO_SECONDS:
            return Transcript("", self._config.language, audio_seconds, 0.0)

        self.load()
        with self._lock:
            started = time.perf_counter()
            try:
                text = self._run(self._model, audio)
            except Exception as exc:
                raise SttError(f"Falha ao transcrever: {exc}") from exc
            elapsed = time.perf_counter() - started
        # Log sizes and timings only, never the transcribed text.
        logger.info(
            "transcription finished",
            extra={
                "audio_seconds": round(audio_seconds, 2),
                "processing_seconds": round(elapsed, 3),
                "characters": len(text),
            },
        )
        return Transcript(text, self._config.language, audio_seconds, elapsed)


def config_from_settings(settings: Settings) -> WhisperConfig:
    """Build the engine configuration from the application settings."""
    return WhisperConfig(
        model=settings.stt_model,
        device=settings.stt_device,
        compute_type=settings.stt_compute_type,
        language=settings.stt_language,
        beam_size=settings.stt_beam_size,
        download_dir=settings.models_dir / "whisper",
    )
