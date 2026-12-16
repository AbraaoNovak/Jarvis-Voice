"""Environment diagnostics: verifies what the assistant can use on this computer.

Run with ``jarvis-doctor`` (or ``python -m app.diagnostics``). Later milestones
reuse these checks for the dashboard's system status.
"""

from app.diagnostics.checks import CheckResult, Status, run_all_checks

__all__ = ["CheckResult", "Status", "run_all_checks"]
