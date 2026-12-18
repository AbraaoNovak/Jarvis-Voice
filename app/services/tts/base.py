"""Text-to-speech contract shared by every voice engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np
import numpy.typing as npt

# Speaking rate: 1.0 is the voice's natural pace, 1.2 is 20% faster.
MIN_SPEED = 0.5
MAX_SPEED = 2.0
# Silence between sentences, in seconds.
MIN_PAUSE = 0.0
MAX_PAUSE = 1.0


class TtsError(Exception):
    """Base class for speech synthesis failures. Messages are user-facing."""


class VoiceNotFoundError(TtsError):
    """The voice is not installed and could not be downloaded."""


@dataclass(frozen=True)
class SpeechAudio:
    samples: npt.NDArray[np.float32]  # mono, in [-1, 1]
    sample_rate: int

    @property
    def seconds(self) -> float:
        return self.samples.size / self.sample_rate


@dataclass(frozen=True)
class TtsEngineInfo:
    engine: str
    voice: str
    device: str
    sample_rate: int
    load_seconds: float
    license: str | None  # as declared by the voice's model card, when found


class TextToSpeech(Protocol):
    def load(self) -> TtsEngineInfo:
        """Prepare the voice (downloading it if allowed). Safe to call more than once."""
        ...

    def synthesize(self, text: str, speed: float = 1.0) -> SpeechAudio:
        """Speak one sentence at ``speed`` (``MIN_SPEED``..``MAX_SPEED``). Blocking: call it
        from a worker thread in async code."""
        ...
