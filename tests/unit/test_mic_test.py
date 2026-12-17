from __future__ import annotations

import numpy as np
import pytest

from app.diagnostics import mic_test
from app.services.audio import AudioLevel, Recording
from tests.fakes.audio import FakeBackend, as_blocks, sine


def recording(peak_dbfs: float, dropped: bool = False, clipped: float = 0.0) -> Recording:
    return Recording(
        samples=np.zeros(16000, dtype=np.float32),
        sample_rate=16000,
        level=AudioLevel(rms_dbfs=peak_dbfs - 3, peak_dbfs=peak_dbfs),
        truncated=False,
        dropped_input=dropped,
        clipped_ratio=clipped,
    )


@pytest.mark.parametrize(
    ("peak", "usable", "hint"),
    [
        (-100.0, False, "Privacidade"),
        (-40.0, True, "muito baixo"),
        (-12.0, True, "Nível bom"),
        (0.0, True, "Nível bom"),  # an isolated full-scale peak is not distortion
    ],
)
def test_diagnose(peak: float, usable: bool, hint: str) -> None:
    ok, messages = mic_test.diagnose(recording(peak))
    assert ok is usable
    assert any(hint in message for message in messages)


def test_diagnose_reports_dropped_audio() -> None:
    _, messages = mic_test.diagnose(recording(-12.0, dropped=True))
    assert any("perdeu" in message for message in messages)


def test_meter_bounds() -> None:
    assert mic_test.meter(AudioLevel(-100, -100)).startswith("[" + "-" * mic_test.METER_WIDTH)
    assert mic_test.meter(AudioLevel(0, 0)).startswith("[" + "#" * mic_test.METER_WIDTH)


def test_end_to_end_with_fake_hardware(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    backend = FakeBackend(input_blocks=as_blocks(sine(300, 48000, 1.0, 0.3), 2400))
    monkeypatch.setattr(mic_test, "load_backend", lambda: backend)
    monkeypatch.setattr(mic_test.time, "sleep", lambda _s: None)
    monkeypatch.setattr(mic_test.time, "monotonic", iter([0.0, 0.5, 99.0]).__next__)

    assert mic_test.main(["--seconds", "1", "--input", "nao existe"]) == 0
    output = capsys.readouterr().out
    assert "usando o padrão" in output
    assert "Nível bom" in output
    assert len(backend.outputs) == 1  # the recording was played back


def test_list_option(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(mic_test, "load_backend", FakeBackend)
    assert mic_test.main(["--list"]) == 0
    assert "* Microfone (Realtek(R) Audio)" in capsys.readouterr().out


def test_audio_errors_exit_with_code_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mic_test, "load_backend", lambda: FakeBackend(apis=[], raw_devices=[]))
    assert mic_test.main([]) == 2


def test_sustained_clipping_is_reported() -> None:
    _, messages = mic_test.diagnose(recording(0.0, clipped=0.01))
    assert any("saturado" in message for message in messages)
