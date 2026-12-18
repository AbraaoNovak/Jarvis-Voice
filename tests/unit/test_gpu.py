from __future__ import annotations

import asyncio
from collections.abc import Sequence

from app.core.commands import CommandResult
from app.services.system import GpuMonitor, GpuStatus, parse_gpu_status, read_gpu_status

LAPTOP = "NVIDIA GeForce RTX 3060 Laptop GPU, 4321, 6144, 37"


def test_parse_nvidia_smi() -> None:
    stdout = f"{LAPTOP}\nNVIDIA GeForce RTX 5060 Ti, 100, 16311, [N/A]\nbroken line\n, 1, 2, 3"
    assert parse_gpu_status(stdout) == [
        GpuStatus("NVIDIA GeForce RTX 3060 Laptop GPU", 4321, 6144, 37),
        GpuStatus("NVIDIA GeForce RTX 5060 Ti", 100, 16311, None),
    ]


def test_without_driver_there_are_no_gpus() -> None:
    def missing(_args: Sequence[str]) -> CommandResult:
        return CommandResult(found=False, succeeded=False)

    assert read_gpu_status(missing) == []


def test_runs_only_the_fixed_query() -> None:
    seen: list[Sequence[str]] = []

    def runner(args: Sequence[str]) -> CommandResult:
        seen.append(args)
        return CommandResult(True, True, LAPTOP)

    assert read_gpu_status(runner)[0].memory_total_mib == 6144
    assert seen[0][0] == "nvidia-smi" and all(a.startswith("--") for a in seen[0][1:])


def test_monitor_caches_between_polls() -> None:
    calls = 0
    now = [100.0]

    def reader() -> list[GpuStatus]:
        nonlocal calls
        calls += 1
        return [GpuStatus("GPU", calls, 6144, 10)]

    async def main() -> list[int]:
        monitor = GpuMonitor(reader, cache_seconds=2.0, clock=lambda: now[0])
        used = [(await monitor.status())[0].memory_used_mib]
        results = await asyncio.gather(*(monitor.status() for _ in range(5)))
        used += [r[0].memory_used_mib for r in results]
        now[0] += 2.5
        used.append((await monitor.status())[0].memory_used_mib)
        return used

    assert asyncio.run(main()) == [1, 1, 1, 1, 1, 1, 2]
    assert calls == 2
