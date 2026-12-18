"""Individual environment checks.

Every check is side-effect free, never raises, and receives its external
dependencies (command runner, module loader, HTTP client) as parameters so it
can be tested without the real hardware. User-facing text is Portuguese.
"""

from __future__ import annotations

import importlib
import platform
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx

from app.core.config import Settings
from app.services.ai.ollama import same_model
from app.services.audio import (
    AudioBackend,
    AudioUnavailableError,
    DeviceKind,
    list_devices,
    load_backend,
)
from app.services.stt.cuda import prepare_cuda_libraries
from app.services.tts.voices import declared_license, voice_files

SUPPORTED_PYTHON = ((3, 11), (3, 12))
RECOMMENDED_PYTHON = (3, 12)
MIN_RECOMMENDED_VRAM_MIB = 6 * 1024


class Status(StrEnum):
    OK = "ok"
    WARNING = "warning"
    ERROR = "error"
    SKIPPED = "skipped"


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: Status
    summary: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CommandResult:
    found: bool
    succeeded: bool
    stdout: str = ""


CommandRunner = Callable[[Sequence[str]], CommandResult]
ModuleLoader = Callable[[str], ModuleType | None]


def run_command(args: Sequence[str], timeout: float = 10.0) -> CommandResult:
    """Run a fixed executable with fixed arguments. Never uses a shell."""
    executable = shutil.which(args[0])
    if executable is None:
        return CommandResult(found=False, succeeded=False)
    try:
        completed = subprocess.run(  # noqa: S603 - executable resolved, args are constants
            [executable, *args[1:]],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return CommandResult(found=True, succeeded=False)
    return CommandResult(
        found=True, succeeded=completed.returncode == 0, stdout=completed.stdout.strip()
    )


def optional_import(module_name: str) -> ModuleType | None:
    """Import a module that belongs to a later milestone, if it is installed."""
    try:
        return importlib.import_module(module_name)
    except Exception:  # broken native libraries raise more than ImportError
        return None


def check_python(version: tuple[int, int] | None = None) -> CheckResult:
    major_minor = version or (sys.version_info.major, sys.version_info.minor)
    shown = f"{major_minor[0]}.{major_minor[1]}"
    details = {"version": shown, "executable": sys.executable}
    if major_minor not in SUPPORTED_PYTHON:
        return CheckResult(
            "python",
            Status.ERROR,
            f"Python {shown} não suportado. Use Python 3.12.",
            details,
        )
    if major_minor != RECOMMENDED_PYTHON:
        return CheckResult("python", Status.WARNING, f"Python {shown}; recomendado 3.12.", details)
    return CheckResult("python", Status.OK, f"Python {shown}.", details)


def check_platform() -> CheckResult:
    details = {
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
    }
    summary = f"{details['system']} {details['release']} ({details['machine']})."
    return CheckResult("platform", Status.OK, summary, details)


def check_git(runner: CommandRunner = run_command) -> CheckResult:
    result = runner(["git", "--version"])
    if not result.found:
        return CheckResult("git", Status.ERROR, "Git não encontrado no PATH.")
    if not result.succeeded:
        return CheckResult("git", Status.ERROR, "Git encontrado, mas não respondeu.")
    return CheckResult("git", Status.OK, result.stdout, {"version": result.stdout})


def _parse_nvidia_smi(stdout: str) -> list[dict[str, Any]]:
    gpus: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) != 4:
            continue
        name, driver, memory, compute_capability = parts
        try:
            memory_mib = int(float(memory))
        except ValueError:
            continue
        gpus.append(
            {
                "name": name,
                "driver": driver,
                "memory_mib": memory_mib,
                "compute_capability": compute_capability,
            }
        )
    return gpus


def check_nvidia_gpu(runner: CommandRunner = run_command) -> CheckResult:
    result = runner(
        [
            "nvidia-smi",
            "--query-gpu=name,driver_version,memory.total,compute_cap",
            "--format=csv,noheader,nounits",
        ]
    )
    if not result.found:
        return CheckResult(
            "nvidia_gpu",
            Status.WARNING,
            "nvidia-smi não encontrado: sem GPU NVIDIA, IA e voz rodarão na CPU.",
        )
    gpus = _parse_nvidia_smi(result.stdout) if result.succeeded else []
    if not gpus:
        return CheckResult(
            "nvidia_gpu",
            Status.WARNING,
            "nvidia-smi não retornou dados de GPU. Verifique o driver NVIDIA.",
        )
    best = max(gpus, key=lambda gpu: gpu["memory_mib"])
    status = Status.OK if best["memory_mib"] >= MIN_RECOMMENDED_VRAM_MIB else Status.WARNING
    summary = (
        f"{best['name']}, {best['memory_mib']} MiB, driver {best['driver']}, "
        f"compute capability {best['compute_capability']}."
    )
    return CheckResult("nvidia_gpu", status, summary, {"gpus": gpus})


def check_ctranslate2_cuda(
    loader: ModuleLoader = optional_import,
    prepare_libraries: Callable[[], list[str]] = prepare_cuda_libraries,
    is_windows: bool = sys.platform == "win32",
) -> CheckResult:
    """CTranslate2 is faster-whisper's engine; this tests whether it can use CUDA.

    A visible GPU is not enough on Windows: cuBLAS and cuDNN must also be
    installed (``uv sync --extra cuda``). The definitive test is
    ``jarvis-stt-test``, which really transcribes on the GPU.
    """
    library_dirs = prepare_libraries()
    ctranslate2 = loader("ctranslate2")
    if ctranslate2 is None:
        return CheckResult("stt_cuda", Status.ERROR, "ctranslate2 não instalado; rode 'uv sync'.")
    try:
        device_count = int(ctranslate2.get_cuda_device_count())
        compute_types = (
            sorted(ctranslate2.get_supported_compute_types("cuda")) if device_count else []
        )
    except Exception as exc:
        return CheckResult(
            "stt_cuda",
            Status.WARNING,
            "ctranslate2 não conseguiu consultar a CUDA; STT usará a CPU.",
            {"error": type(exc).__name__},
        )
    details: dict[str, Any] = {
        "version": getattr(ctranslate2, "__version__", "?"),
        "devices": device_count,
        "cuda_library_dirs": len(library_dirs),
    }
    if device_count == 0:
        return CheckResult(
            "stt_cuda", Status.WARNING, "CUDA indisponível para o STT; usará a CPU.", details
        )
    details["compute_types"] = compute_types
    if is_windows and not library_dirs:
        return CheckResult(
            "stt_cuda",
            Status.WARNING,
            "GPU visível, mas faltam cuBLAS/cuDNN: rode 'uv sync --extra cuda'.",
            details,
        )
    return CheckResult(
        "stt_cuda",
        Status.OK,
        f"CUDA disponível para o STT ({device_count} GPU). Teste com 'jarvis-stt-test'.",
        details,
    )


def check_audio_devices(loader: Callable[[], AudioBackend] = load_backend) -> CheckResult:
    try:
        devices = list_devices(loader())
    except AudioUnavailableError as exc:
        return CheckResult("audio_devices", Status.ERROR, str(exc))
    except Exception as exc:
        return CheckResult(
            "audio_devices",
            Status.ERROR,
            "Falha ao consultar dispositivos de áudio.",
            {"error": type(exc).__name__},
        )

    def names(kind: DeviceKind) -> list[str]:
        return [d.name for d in devices if d.supports(kind)]

    def default_name(kind: DeviceKind) -> str | None:
        return next((d.name for d in devices if d.supports(kind) and d.is_default(kind)), None)

    inputs, outputs = names(DeviceKind.INPUT), names(DeviceKind.OUTPUT)
    details = {
        "host_api": devices[0].host_api if devices else None,
        "inputs": inputs,
        "outputs": outputs,
        "default_input": default_name(DeviceKind.INPUT),
        "default_output": default_name(DeviceKind.OUTPUT),
    }
    if not inputs or not outputs:
        missing = "entrada (microfone)" if not inputs else "saída (alto-falante)"
        return CheckResult(
            "audio_devices", Status.ERROR, f"Nenhum dispositivo de {missing}.", details
        )
    return CheckResult(
        "audio_devices",
        Status.OK,
        f"{len(inputs)} entrada(s), {len(outputs)} saída(s). Teste com 'jarvis-mic-test'.",
        details,
    )


def check_tts_voice(
    voices_dir: Path, voice: str, loader: ModuleLoader = optional_import
) -> CheckResult:
    """Piper installed and the configured voice downloaded (without loading it)."""
    if loader("piper_tts") is None:
        return CheckResult(
            "tts_voice", Status.ERROR, "Piper não instalado. Rode 'uv sync' na pasta do projeto."
        )
    files = voice_files(voices_dir, voice)
    if not files.installed:
        return CheckResult(
            "tts_voice",
            Status.WARNING,
            f"Voz {voice} ainda não baixada. O 'jarvis-tts-test' baixa e testa a voz.",
            {"voice": voice},
        )
    license_text = declared_license(files.card)
    return CheckResult(
        "tts_voice",
        Status.OK,
        f"Voz {voice} instalada. Teste com 'jarvis-tts-test'.",
        {"voice": voice, "license": license_text},
    )


def check_ollama(
    base_url: str, client: httpx.Client | None = None, configured_model: str | None = None
) -> CheckResult:
    owns_client = client is None
    http = client or httpx.Client(timeout=3.0)
    try:
        version = http.get(f"{base_url}/api/version").raise_for_status().json().get("version")
        tags = http.get(f"{base_url}/api/tags").raise_for_status().json()
    except (httpx.HTTPError, ValueError):
        return CheckResult(
            "ollama",
            Status.WARNING,
            f"Ollama não respondeu em {base_url}. Abra o aplicativo Ollama ou rode 'ollama serve'.",
        )
    finally:
        if owns_client:
            http.close()
    models = sorted(m.get("name", "?") for m in tags.get("models", []) if isinstance(m, dict))
    details = {"version": version, "models": models, "configured_model": configured_model}
    if not models:
        return CheckResult(
            "ollama",
            Status.WARNING,
            f"Ollama {version} ativo, mas sem modelos. Baixe um com 'ollama pull'.",
            details,
        )
    if configured_model and not any(same_model(configured_model, m) for m in models):
        return CheckResult(
            "ollama",
            Status.ERROR,
            f"Modelo configurado '{configured_model}' não instalado: "
            f"ollama pull {configured_model}",
            details,
        )
    in_use = configured_model or f"{models[0]} (automático)"
    return CheckResult(
        "ollama",
        Status.OK,
        f"Ollama {version}, {len(models)} modelo(s); em uso: {in_use}. Teste com 'jarvis-chat'.",
        details,
    )


def run_all_checks(settings: Settings) -> list[CheckResult]:
    return [
        check_python(),
        check_platform(),
        check_git(),
        check_nvidia_gpu(),
        check_ctranslate2_cuda(),
        check_audio_devices(),
        check_tts_voice(settings.voices_dir, settings.tts_voice),
        check_ollama(
            str(settings.ollama_base_url).rstrip("/"), configured_model=settings.llm_model
        ),
    ]
