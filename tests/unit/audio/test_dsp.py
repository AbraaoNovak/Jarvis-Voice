from __future__ import annotations

import numpy as np
import pytest

from app.services.audio.dsp import (
    SILENCE_FLOOR_DBFS,
    clipped_ratio,
    measure_level,
    resample,
    to_dbfs,
    to_mono,
)
from tests.fakes.audio import sine


def dominant_frequency(samples: np.ndarray, sample_rate: float) -> float:
    spectrum = np.abs(np.fft.rfft(samples))
    return float(np.argmax(spectrum) * sample_rate / samples.size)


def test_to_dbfs() -> None:
    assert to_dbfs(1.0) == 0.0
    assert to_dbfs(0.5) == pytest.approx(-6.02, abs=0.01)
    assert to_dbfs(0.0) == SILENCE_FLOOR_DBFS
    assert to_dbfs(1e-12) == SILENCE_FLOOR_DBFS


def test_measure_level_of_sine() -> None:
    level = measure_level(sine(1000, 16000, 1.0, amplitude=0.5))
    assert level.peak_dbfs == pytest.approx(-6.02, abs=0.05)
    assert level.rms_dbfs == pytest.approx(-9.03, abs=0.05)


def test_measure_level_of_empty_signal() -> None:
    level = measure_level(np.zeros(0, dtype=np.float32))
    assert level.peak_dbfs == level.rms_dbfs == SILENCE_FLOOR_DBFS


def test_to_mono_averages_channels() -> None:
    block = np.array([[1.0, 0.0], [0.5, 0.5]], dtype=np.float32)
    np.testing.assert_allclose(to_mono(block), [0.5, 0.5])
    assert to_mono(np.ones(3, dtype=np.float32)).shape == (3,)


@pytest.mark.parametrize("source_rate", [44100, 48000, 16000, 8000])
def test_resample_preserves_length_and_pitch(source_rate: int) -> None:
    result = resample(sine(440, source_rate, 1.0), source_rate, 16000)
    assert result.dtype == np.float32
    assert result.size == 16000
    assert dominant_frequency(result, 16000) == pytest.approx(440, abs=2)


def test_downsampling_removes_frequencies_above_new_nyquist() -> None:
    # A 10 kHz tone cannot exist at 16 kHz (Nyquist 8 kHz) and must not alias.
    result = resample(sine(10_000, 48000, 1.0), 48000, 16000)
    assert measure_level(result).peak_dbfs < -40


def test_resample_edge_cases() -> None:
    empty = np.zeros(0, dtype=np.float32)
    assert resample(empty, 48000, 16000).size == 0
    signal = sine(440, 16000, 0.1)
    assert resample(signal, 16000, 16000) is signal
    with pytest.raises(ValueError):
        resample(signal, 0, 16000)


def test_clipped_ratio() -> None:
    assert clipped_ratio(np.zeros(0, dtype=np.float32)) == 0.0
    signal = np.zeros(1000, dtype=np.float32)
    signal[0] = 1.0  # one isolated peak
    assert clipped_ratio(signal) == pytest.approx(0.001)
    assert clipped_ratio(np.full(10, -1.0, dtype=np.float32)) == 1.0
