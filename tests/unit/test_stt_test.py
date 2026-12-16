from __future__ import annotations

import wave
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pytest

from app.diagnostics import stt_test
from app.services.stt import SttEngineInfo, SttError, Transcript


def test_save_wav_writes_16k_mono_pcm(tmp_path: Path) -> None:
    path = tmp_path / "frase.wav"
    stt_test.save_wav(path, np.array([0.0, 0.5, -1.0, 2.0], dtype=np.float32))
    with wave.open(str(path)) as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, 16000)
        frames = np.frombuffer(wav.readframes(4), dtype="<i2")
    assert frames.tolist() == [0, 16383, -32767, 32767]  # clipped, not wrapped


def test_describe_mentions_fallback() -> None:
    info = SttEngineInfo("faster-whisper", "small", "cpu", "int8", 1.0, fell_back_to_cpu=True)
    text = stt_test.describe(info, Transcript("olá", "pt", 2.0, 0.5))
    assert "a GPU falhou" in text
    assert "olá" in text
    assert "0.25" in text


class FakeEngine:
    instances: ClassVar[list[FakeEngine]] = []

    def __init__(self, config: Any) -> None:
        self.config = config
        FakeEngine.instances.append(self)

    def load(self) -> SttEngineInfo:
        if self.config.model == "broken":
            raise SttError("modelo inexistente")
        return SttEngineInfo("faster-whisper", self.config.model, "cuda", "float16", 2.0, False)

    def transcribe(self, samples: np.ndarray) -> Transcript:
        return Transcript("Olá Jarvis", "pt", samples.size / 16000, 0.2)


@pytest.fixture
def fake_engine(monkeypatch: pytest.MonkeyPatch) -> type[FakeEngine]:
    FakeEngine.instances = []
    monkeypatch.setattr(stt_test, "WhisperEngine", FakeEngine)
    monkeypatch.setattr(
        stt_test, "load_audio_file", lambda _path: np.zeros(32000, dtype=np.float32)
    )
    return FakeEngine


def test_benchmark_several_models_on_one_file(
    fake_engine: type[FakeEngine], capsys: pytest.CaptureFixture[str]
) -> None:
    code = stt_test.main(
        ["--file", "x.wav", "--models", "small, large-v3-turbo", "--device", "cuda"]
    )
    assert code == 0
    assert [e.config.model for e in fake_engine.instances] == ["small", "large-v3-turbo"]
    assert all(e.config.device == "cuda" for e in fake_engine.instances)
    assert capsys.readouterr().out.count("Olá Jarvis") == 2


def test_failed_model_returns_error_code(
    fake_engine: type[FakeEngine], capsys: pytest.CaptureFixture[str]
) -> None:
    assert stt_test.main(["--file", "x.wav", "--models", "broken,small"]) == 1
    captured = capsys.readouterr()
    assert "modelo inexistente" in captured.err
    assert "Olá Jarvis" in captured.out  # the next model still ran


def test_missing_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="não encontrado"):
        stt_test.load_audio_file(tmp_path / "nao-existe.wav")


def test_audio_file_roundtrip_with_real_decoder(tmp_path: Path) -> None:
    """Uses the real faster-whisper/PyAV decoder: guards against breaking upgrades."""
    path = tmp_path / "tom.wav"
    tone = (0.3 * np.sin(2 * np.pi * 220 * np.arange(16000) / 16000)).astype(np.float32)
    stt_test.save_wav(path, tone)
    decoded = stt_test.load_audio_file(path)
    assert decoded.dtype == np.float32
    assert decoded.shape == (16000,)
    np.testing.assert_allclose(decoded, tone, atol=1e-3)
