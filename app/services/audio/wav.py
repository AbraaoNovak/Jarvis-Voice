"""WAV files, written only when the user asks (raw audio is not kept by default)."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from app.services.audio.dsp import Samples


def write_wav(path: Path, samples: Samples, sample_rate: int) -> None:
    """16-bit mono WAV."""
    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm.tobytes())
