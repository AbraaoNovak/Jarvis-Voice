"""GPU name, memory and load through nvidia-smi (installed with the NVIDIA driver).

Results are cached for a couple of seconds: the interface polls, and any page
in the browser can make the server run this, so it must stay cheap.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass

from app.core.commands import CommandRunner, run_command

CACHE_SECONDS = 2.0
QUERY = [
    "nvidia-smi",
    "--query-gpu=name,memory.used,memory.total,utilization.gpu",
    "--format=csv,noheader,nounits",
]


@dataclass(frozen=True)
class GpuStatus:
    name: str
    memory_used_mib: int
    memory_total_mib: int
    utilization_percent: int | None  # "[N/A]" on some laptops


def _number(text: str) -> int | None:
    try:
        return round(float(text))
    except ValueError:
        return None


def parse_gpu_status(stdout: str) -> list[GpuStatus]:
    gpus: list[GpuStatus] = []
    for line in stdout.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) != 4:
            continue
        name, used, total, utilization = parts
        used_mib, total_mib = _number(used), _number(total)
        if not name or used_mib is None or total_mib is None:
            continue
        gpus.append(GpuStatus(name[:100], used_mib, total_mib, _number(utilization)))
    return gpus


def read_gpu_status(runner: CommandRunner = run_command) -> list[GpuStatus]:
    """Empty when there is no NVIDIA GPU or driver. Blocking: run it in a thread."""
    result = runner(QUERY)
    return parse_gpu_status(result.stdout) if result.succeeded else []


class GpuMonitor:
    def __init__(
        self,
        reader: Callable[[], list[GpuStatus]] = read_gpu_status,
        *,
        cache_seconds: float = CACHE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._reader = reader
        self._cache_seconds = cache_seconds
        self._clock = clock
        self._lock = asyncio.Lock()
        self._value: list[GpuStatus] = []
        self._read_at: float | None = None

    async def status(self) -> list[GpuStatus]:
        async with self._lock:  # concurrent requests share one nvidia-smi run
            now = self._clock()
            if self._read_at is None or now - self._read_at >= self._cache_seconds:
                self._value = await asyncio.to_thread(self._reader)
                self._read_at = self._clock()
            return self._value
