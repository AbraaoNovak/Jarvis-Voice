from __future__ import annotations

from collections.abc import Sequence
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from app.diagnostics.__main__ import render_text
from app.diagnostics.checks import (
    CommandResult,
    Status,
    check_audio_devices,
    check_ctranslate2_cuda,
    check_git,
    check_nvidia_gpu,
    check_ollama,
    check_python,
    run_command,
)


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


def test_cuda_check_skipped_when_ctranslate2_missing() -> None:
    assert check_ctranslate2_cuda(lambda _name: None).status is Status.SKIPPED


def test_cuda_check_ok() -> None:
    fake = SimpleNamespace(
        __version__="4.6.0",
        get_cuda_device_count=lambda: 1,
        get_supported_compute_types=lambda _device: {"float16", "int8"},
    )
    result = check_ctranslate2_cuda(lambda _name: fake)  # type: ignore[arg-type,return-value]
    assert result.status is Status.OK
    assert result.details["compute_types"] == ["float16", "int8"]


def test_cuda_check_handles_driver_errors() -> None:
    def broken() -> int:
        raise RuntimeError("CUDA driver version is insufficient")

    fake = SimpleNamespace(get_cuda_device_count=broken)
    result = check_ctranslate2_cuda(lambda _name: fake)  # type: ignore[arg-type,return-value]
    assert result.status is Status.WARNING


def _fake_sounddevice(devices: list[dict[str, Any]], default: tuple[int, int]) -> Any:
    return SimpleNamespace(query_devices=lambda: devices, default=SimpleNamespace(device=default))


def test_audio_devices_ok() -> None:
    devices = [
        {"name": "Microfone", "max_input_channels": 2, "max_output_channels": 0},
        {"name": "Alto-falantes", "max_input_channels": 0, "max_output_channels": 2},
    ]
    result = check_audio_devices(lambda _name: _fake_sounddevice(devices, (0, 1)))
    assert result.status is Status.OK
    assert result.details["default_input"] == "Microfone"
    assert result.details["default_output"] == "Alto-falantes"


def test_audio_devices_without_microphone() -> None:
    devices = [{"name": "Alto-falantes", "max_input_channels": 0, "max_output_channels": 2}]
    result = check_audio_devices(lambda _name: _fake_sounddevice(devices, (-1, 0)))
    assert result.status is Status.ERROR
    assert result.details["default_input"] is None


def test_audio_devices_skipped_when_not_installed() -> None:
    assert check_audio_devices(lambda _name: None).status is Status.SKIPPED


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
