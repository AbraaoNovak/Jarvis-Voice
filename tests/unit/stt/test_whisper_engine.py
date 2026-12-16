from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from app.core.config import Settings
from app.services.stt import SttError, WhisperConfig, WhisperEngine, config_from_settings
from app.services.stt import cuda as cuda_module


@dataclass
class FakeWhisperModel:
    device: str
    segments: list[str] = field(default_factory=lambda: [" Olá, ", "Jarvis. "])
    fail: bool = False
    calls: list[dict[str, Any]] = field(default_factory=list)

    def transcribe(self, audio: np.ndarray, **kwargs: Any) -> tuple[Any, Any]:
        if self.fail:
            raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
        self.calls.append({"samples": audio.size, **kwargs})
        return (SimpleNamespace(text=t) for t in self.segments), None


@dataclass
class FakeFactory:
    fail_on: set[str] = field(default_factory=set)  # devices whose load raises
    fail_warmup_on: set[str] = field(default_factory=set)  # devices whose first run raises
    created: list[tuple[str, str, str]] = field(default_factory=list)
    models: list[FakeWhisperModel] = field(default_factory=list)

    def __call__(self, model: str, device: str, compute_type: str, root: str) -> FakeWhisperModel:
        self.created.append((model, device, compute_type))
        if device in self.fail_on:
            raise RuntimeError("CUDA failed with error out of memory")
        instance = FakeWhisperModel(device, fail=device in self.fail_warmup_on)
        self.models.append(instance)
        return instance


def make_engine(
    tmp_path: Path,
    factory: FakeFactory,
    *,
    gpus: int = 1,
    device: str = "auto",
    model: str | None = None,
    compute_type: str = "auto",
) -> WhisperEngine:
    config = WhisperConfig(
        model=model,
        device=device,  # type: ignore[arg-type]
        compute_type=compute_type,
        language="pt",
        beam_size=5,
        download_dir=tmp_path / "models" / "whisper",
    )
    return WhisperEngine(config, model_factory=factory, cuda_probe=lambda: gpus)


def speech(seconds: float = 2.0) -> np.ndarray:
    return np.full(int(16000 * seconds), 0.1, dtype=np.float32)


# --- loading and device selection ---------------------------------------------


def test_auto_uses_gpu_defaults_when_available(tmp_path: Path) -> None:
    factory = FakeFactory()
    info = make_engine(tmp_path, factory).load()
    assert factory.created == [("large-v3-turbo", "cuda", "float16")]
    assert (info.device, info.model, info.compute_type, info.fell_back_to_cpu) == (
        "cuda",
        "large-v3-turbo",
        "float16",
        False,
    )
    assert factory.models[0].calls, "warm-up transcription must run during load"
    assert (tmp_path / "models" / "whisper").is_dir()


def test_auto_uses_cpu_defaults_without_gpu(tmp_path: Path) -> None:
    factory = FakeFactory()
    info = make_engine(tmp_path, factory, gpus=0).load()
    assert factory.created == [("small", "cpu", "int8")]
    assert not info.fell_back_to_cpu


def test_gpu_load_failure_falls_back_to_cpu(tmp_path: Path) -> None:
    factory = FakeFactory(fail_on={"cuda"})
    info = make_engine(tmp_path, factory, compute_type="float16").load()
    assert factory.created == [("large-v3-turbo", "cuda", "float16"), ("small", "cpu", "int8")]
    assert info.device == "cpu" and info.fell_back_to_cpu


def test_missing_cuda_dll_detected_by_warmup_falls_back(tmp_path: Path) -> None:
    factory = FakeFactory(fail_warmup_on={"cuda"})
    info = make_engine(tmp_path, factory).load()
    assert info.device == "cpu" and info.fell_back_to_cpu


def test_explicit_model_and_compute_type_are_honored(tmp_path: Path) -> None:
    factory = FakeFactory()
    make_engine(tmp_path, factory, model="medium", compute_type="int8_float16").load()
    assert factory.created == [("medium", "cuda", "int8_float16")]


def test_explicit_cpu_never_probes_gpu(tmp_path: Path) -> None:
    factory = FakeFactory()
    info = make_engine(tmp_path, factory, gpus=1, device="cpu").load()
    assert info.device == "cpu"
    assert [created[1] for created in factory.created] == ["cpu"]


def test_cpu_failure_raises_stt_error(tmp_path: Path) -> None:
    factory = FakeFactory(fail_on={"cuda", "cpu"})
    with pytest.raises(SttError, match="carregar"):
        make_engine(tmp_path, factory).load()


def test_load_is_idempotent(tmp_path: Path) -> None:
    factory = FakeFactory()
    engine = make_engine(tmp_path, factory)
    assert engine.load() is engine.load()
    assert len(factory.created) == 1


# --- transcription ------------------------------------------------------------


def test_transcribe_joins_segments_and_uses_configuration(tmp_path: Path) -> None:
    factory = FakeFactory()
    transcript = make_engine(tmp_path, factory).transcribe(speech(2.0))
    assert transcript.text == "Olá, Jarvis."
    assert transcript.language == "pt"
    assert transcript.audio_seconds == pytest.approx(2.0)
    call = factory.models[0].calls[-1]
    assert call["samples"] == 32000
    assert call["language"] == "pt"
    assert call["beam_size"] == 5
    assert call["vad_filter"] is True


def test_very_short_audio_is_not_sent_to_the_model(tmp_path: Path) -> None:
    factory = FakeFactory()
    transcript = make_engine(tmp_path, factory).transcribe(np.zeros(800, dtype=np.float32))
    assert transcript.text == ""
    assert factory.created == []  # not even loaded


@pytest.mark.parametrize(
    "audio",
    [np.zeros((16000, 2), dtype=np.float32), np.array([0.1, np.nan] * 8000, dtype=np.float32)],
)
def test_invalid_audio_is_rejected(tmp_path: Path, audio: np.ndarray) -> None:
    with pytest.raises(ValueError):
        make_engine(tmp_path, FakeFactory()).transcribe(audio)


def test_transcription_failure_raises_stt_error(tmp_path: Path) -> None:
    factory = FakeFactory()
    engine = make_engine(tmp_path, factory)
    engine.load()
    factory.models[0].fail = True
    with pytest.raises(SttError, match="transcrever"):
        engine.transcribe(speech())


def test_real_time_factor(tmp_path: Path) -> None:
    transcript = make_engine(tmp_path, FakeFactory()).transcribe(speech(2.0))
    assert transcript.real_time_factor == pytest.approx(transcript.processing_seconds / 2.0)


# --- configuration and CUDA libraries -----------------------------------------


def test_config_from_settings(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, stt_model="medium", stt_device="cpu", stt_beam_size=3)
    config = config_from_settings(settings)
    assert (config.model, config.device, config.beam_size) == ("medium", "cpu", 3)
    assert config.download_dir == tmp_path / "models" / "whisper"


def test_find_nvidia_dll_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for library in ("cublas", "cudnn"):
        (tmp_path / "nvidia" / library / "bin").mkdir(parents=True)
    (tmp_path / "nvidia" / "no_bin_here").mkdir()
    spec = SimpleNamespace(submodule_search_locations=[str(tmp_path / "nvidia")])
    monkeypatch.setattr(cuda_module.importlib.util, "find_spec", lambda _name: spec)
    assert [p.parent.name for p in cuda_module.find_nvidia_dll_dirs()] == ["cublas", "cudnn"]


def test_find_nvidia_dll_dirs_without_packages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cuda_module.importlib.util, "find_spec", lambda _name: None)
    assert cuda_module.find_nvidia_dll_dirs() == []
