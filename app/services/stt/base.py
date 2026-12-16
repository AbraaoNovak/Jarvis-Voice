"""Speech-to-text contract shared by every engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np
import numpy.typing as npt

STT_SAMPLE_RATE = 16_000


class SttError(Exception):
    """Speech recognition failed (model load or transcription)."""


@dataclass(frozen=True)
class SttEngineInfo:
    engine: str
    model: str
    device: str  # where it actually runs: "cuda" or "cpu"
    compute_type: str
    load_seconds: float
    fell_back_to_cpu: bool  # GPU was requested or available but failed


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str
    audio_seconds: float
    processing_seconds: float

    @property
    def real_time_factor(self) -> float:
        """Processing time / audio duration. Below 1.0 is faster than real time."""
        return self.processing_seconds / self.audio_seconds if self.audio_seconds else 0.0


class SpeechToText(Protocol):
    def load(self) -> SttEngineInfo:
        """Load the model (idempotent). Slow: call it off the event loop."""
        ...

    def transcribe(self, samples: npt.NDArray[np.float32]) -> Transcript:
        """Transcribe 16 kHz mono float32 audio. Blocking: run it in a worker thread."""
        ...
