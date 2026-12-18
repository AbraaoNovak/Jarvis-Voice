"""Run a fixed external program (nvidia-smi, git) safely: never through a shell."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class CommandResult:
    found: bool
    succeeded: bool
    stdout: str = ""


CommandRunner = Callable[[Sequence[str]], CommandResult]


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
