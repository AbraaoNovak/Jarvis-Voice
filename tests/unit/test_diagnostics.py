from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from app.core.commands import CommandResult, run_command
from app.diagnostics.__main__ import render_text
from app.diagnostics.checks import (
    Status,
    check_audio_devices,
    check_ctranslate2_cuda,
    check_git,
    check_nvidia_gpu,
    check_ollama,
    check_python,
    check_tts_voice,
)
from app.services.audio import AudioUnavailableError
from app.services.audio.backend import RawDevice
from app.services.tts import voice_files
from tests.fakes.audio import FakeBackend


def runner_returning(result: CommandResult) -> Any:
    def runner(_args: Sequence[str]) -> CommandResult:
        return result

    return runner


# --- python -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        ((3, 12), Status.OK),
        ((3, 11), Status.WARNING),
        ((3, 13), Status.ERROR),
        ((3, 10), Status.ERROR),
    ],
)
def test_check_python(version: tuple[int, int], expected: Status) -> None:
    assert check_python(version).status is expected


# --- commands -----------------------------------------------------------------


def test_run_command_reports_missing_executable() -> None:
    result = run_command(["definitely-not-an-installed-program-xyz"])
    assert result == CommandResult(found=False, succeeded=False)


def test_check_git_ok() -> None:
    result = check_git(runner_returning(CommandResult(True, True, "git version 2.47.0")))
    assert result.status is Status.OK


def test_check_git_missing() -> None:
    assert check_git(runner_returning(CommandResult(False, False))).status is Status.ERROR


# --- GPU ----------------------------------------------------------------------


def test_check_nvidia_gpu_parses_output() -> None:
    stdout = "NVIDIA GeForce RTX 5060 Ti, 581.57, 16311, 12.0"
    result = check_nvidia_gpu(runner_returning(CommandResult(True, True, stdout)))
    assert result.status is Status.OK
    assert result.details["gpus"][0] == {
        "name": "NVIDIA GeForce RTX 5060 Ti",
        "driver": "581.57",
        "memory_mib": 16311,
        "compute_capability": "12.0",
    }


def test_check_nvidia_gpu_warns_on_small_vram() -> None:
    stdout = "Tiny GPU, 500.0, 2048, 6.1"
    result = check_nvidia_gpu(runner_returning(CommandResult(True, True, stdout)))
    assert result.status is Status.WARNING


def test_check_nvidia_gpu_without_driver() -> None:
    result = check_nvidia_gpu(runner_returning(CommandResult(False, False)))
    assert result.status is Status.WARNING


def test_check_nvidia_gpu_ignores_garbage() -> None:
    result = check_nvidia_gpu(runner_returning(CommandResult(True, True, "garbage\n,,,")))
    assert result.status is Status.WARNING


# --- optional modules ---------------------------------------------------------


def test_cuda_check_errors_when_ctranslate2_missing() -> None:
    assert check_ctranslate2_cuda(lambda _name: None, list, False).status is Status.ERROR


def test_cuda_check_ok() -> None:
    fake = SimpleNamespace(
        __version__="4.6.0",
        get_cuda_device_count=lambda: 1,
        get_supported_compute_types=lambda _device: {"float16", "int8"},
    )
    result = check_ctranslate2_cuda(lambda _name: fake, list, False)  # type: ignore[arg-type,return-value]
    assert result.status is Status.OK
    assert result.details["compute_types"] == ["float16", "int8"]


def test_cuda_check_handles_driver_errors() -> None:
    def broken() -> int:
        raise RuntimeError("CUDA driver version is insufficient")

    fake = SimpleNamespace(get_cuda_device_count=broken)
    result = check_ctranslate2_cuda(lambda _name: fake, list, False)  # type: ignore[arg-type,return-value]
    assert result.status is Status.WARNING


def test_audio_devices_ok() -> None:
    result = check_audio_devices(FakeBackend)
    assert result.status is Status.OK
    assert result.details["host_api"] == "Windows WASAPI"
    assert result.details["default_input"] == "Microfone (Realtek(R) Audio)"
    assert result.details["default_output"] == "Alto-falantes (Realtek(R) Audio)"


def test_audio_devices_without_microphone() -> None:
    speakers_only = [RawDevice(4, "Alto-falantes", 1, 0, 2, 48000.0)]
    result = check_audio_devices(lambda: FakeBackend(raw_devices=speakers_only))
    assert result.status is Status.ERROR
    assert result.details["default_input"] is None


def test_audio_devices_without_portaudio() -> None:
    def unavailable() -> FakeBackend:
        raise AudioUnavailableError("PortAudio indisponível")

    result = check_audio_devices(unavailable)
    assert result.status is Status.ERROR
    assert "PortAudio" in result.summary


# --- Ollama -------------------------------------------------------------------


def _ollama_client(handler: Any) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_ollama_ok() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.13.0"})
        return httpx.Response(200, json={"models": [{"name": "qwen3:8b"}, {"name": "llama3.2:3b"}]})

    result = check_ollama("http://ollama.test", _ollama_client(handler))
    assert result.status is Status.OK
    assert result.details["models"] == ["llama3.2:3b", "qwen3:8b"]


def test_ollama_without_models() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.13.0"})
        return httpx.Response(200, json={"models": []})

    assert check_ollama("http://ollama.test", _ollama_client(handler)).status is Status.WARNING


def test_ollama_unreachable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    assert check_ollama("http://ollama.test", _ollama_client(handler)).status is Status.WARNING


def test_ollama_invalid_json() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>not json</html>")

    assert check_ollama("http://ollama.test", _ollama_client(handler)).status is Status.WARNING


# --- rendering ----------------------------------------------------------------


def test_render_text_counts_errors_and_warnings() -> None:
    from app.diagnostics.checks import CheckResult

    text = render_text(
        [
            CheckResult("a", Status.OK, "fine"),
            CheckResult("b", Status.ERROR, "bad"),
            CheckResult("c", Status.WARNING, "meh"),
        ]
    )
    assert "1 erro(s), 1 aviso(s)" in text


def test_cuda_check_warns_when_windows_lacks_cuda_libraries() -> None:
    fake = SimpleNamespace(
        get_cuda_device_count=lambda: 1,
        get_supported_compute_types=lambda _device: {"float16"},
    )
    result = check_ctranslate2_cuda(lambda _name: fake, list, True)  # type: ignore[arg-type,return-value]
    assert result.status is Status.WARNING
    assert "--extra cuda" in result.summary


def test_cuda_check_ok_on_windows_with_libraries() -> None:
    fake = SimpleNamespace(
        get_cuda_device_count=lambda: 1,
        get_supported_compute_types=lambda _device: {"float16"},
    )
    result = check_ctranslate2_cuda(  # type: ignore[arg-type]
        lambda _name: fake,  # type: ignore[arg-type,return-value]
        lambda: ["C:/venv/nvidia/cublas/bin", "C:/venv/nvidia/cudnn/bin"],
        True,
    )
    assert result.status is Status.OK


def _ollama_with(models: list[str]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.40.22"})
        return httpx.Response(200, json={"models": [{"name": m} for m in models]})

    return _ollama_client(handler)


def test_ollama_configured_model_missing_is_an_error() -> None:
    result = check_ollama("http://o.test", _ollama_with(["llama3.2:3b"]), "qwen3:4b")
    assert result.status is Status.ERROR
    assert "ollama pull qwen3:4b" in result.summary


def test_ollama_configured_model_matches_latest_tag() -> None:
    result = check_ollama("http://o.test", _ollama_with(["qwen3:latest"]), "qwen3")
    assert result.status is Status.OK
    assert "em uso: qwen3" in result.summary


def test_ollama_without_configuration_reports_automatic_choice() -> None:
    result = check_ollama("http://o.test", _ollama_with(["qwen3:4b"]))
    assert "qwen3:4b (automático)" in result.summary


def test_tts_voice_missing_piper(tmp_path: Path) -> None:
    result = check_tts_voice(tmp_path, "pt_BR-faber-medium", loader=lambda _name: None)
    assert result.status is Status.ERROR and "uv sync" in result.summary


def test_tts_voice_not_downloaded_yet(tmp_path: Path) -> None:
    result = check_tts_voice(tmp_path, "pt_BR-faber-medium", loader=lambda _name: sys)
    assert result.status is Status.WARNING and "jarvis-tts-test" in result.summary


def test_tts_voice_installed_reports_license(tmp_path: Path) -> None:
    files = voice_files(tmp_path, "pt_BR-faber-medium")
    files.model.parent.mkdir(parents=True)
    files.model.write_bytes(b"x")
    files.config.write_text("{}")
    files.card.write_text("* License: CC-BY-4.0")
    result = check_tts_voice(tmp_path, "pt_BR-faber-medium", loader=lambda _name: sys)
    assert result.status is Status.OK
    assert result.details["license"] == "License: CC-BY-4.0"
