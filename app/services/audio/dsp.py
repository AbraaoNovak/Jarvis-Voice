"""Small, dependency-free signal processing helpers (NumPy only)."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

Samples = npt.NDArray[np.float32]

SILENCE_FLOOR_DBFS = -100.0
# A recording whose peak stays below this captured nothing useful (muted or wrong microphone).
SILENCE_PEAK_DBFS = -50.0


@dataclass(frozen=True)
class AudioLevel:
    """Signal level in dBFS (0 = full scale, more negative = quieter)."""

    rms_dbfs: float
    peak_dbfs: float


def to_dbfs(amplitude: float) -> float:
    if amplitude <= 0.0:
        return SILENCE_FLOOR_DBFS
    return max(SILENCE_FLOOR_DBFS, 20.0 * math.log10(amplitude))


def measure_level(samples: npt.NDArray[np.floating]) -> AudioLevel:
    if samples.size == 0:
        return AudioLevel(SILENCE_FLOOR_DBFS, SILENCE_FLOOR_DBFS)
    as64 = samples.astype(np.float64, copy=False)
    rms = float(np.sqrt(np.mean(np.square(as64))))
    peak = float(np.max(np.abs(as64)))
    return AudioLevel(to_dbfs(rms), to_dbfs(peak))


def clipped_ratio(samples: npt.NDArray[np.floating], threshold: float = 0.99) -> float:
    """Fraction of samples at (or near) full scale: a measure of distortion.

    A single full-scale sample is common with automatic gain and is inaudible;
    a sustained fraction means the input is really saturating.
    """
    if samples.size == 0:
        return 0.0
    return float(np.count_nonzero(np.abs(samples) >= threshold) / samples.size)


def to_mono(block: npt.NDArray[np.floating]) -> Samples:
    """Average channels of a ``[frames, channels]`` block into ``[frames]``."""
    if block.ndim == 1:
        return block.astype(np.float32, copy=False)
    return np.mean(block, axis=1, dtype=np.float32)


def resample(samples: Samples, source_rate: float, target_rate: float) -> Samples:
    """Band-limited resampling in the frequency domain.

    Downsampling discards content above the new Nyquist frequency, so it also
    acts as the anti-aliasing filter. Suited to short clips (seconds), which is
    what push-to-talk produces.
    """
    if source_rate <= 0 or target_rate <= 0:
        raise ValueError("sample rates must be positive")
    if samples.size == 0 or source_rate == target_rate:
        return samples.astype(np.float32, copy=False)
    target_length = max(1, round(samples.size * target_rate / source_rate))
    spectrum = np.fft.rfft(samples.astype(np.float64))
    resized = np.zeros(target_length // 2 + 1, dtype=np.complex128)
    keep = min(spectrum.size, resized.size)
    resized[:keep] = spectrum[:keep]
    result = np.fft.irfft(resized, n=target_length) * (target_length / samples.size)
    return result.astype(np.float32)
