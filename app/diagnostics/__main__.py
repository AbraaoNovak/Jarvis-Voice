"""Command line entry point: ``jarvis-doctor [--json]``."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from app.core.config import get_settings_or_exit
from app.diagnostics.checks import CheckResult, Status, run_all_checks

_ICONS = {
    Status.OK: "[ OK ]",
    Status.WARNING: "[AVISO]",
    Status.ERROR: "[ERRO]",
    Status.SKIPPED: "[ -- ]",
}


def render_text(results: list[CheckResult]) -> str:
    lines = ["Diagnóstico do ambiente Jarvis", ""]
    lines += [f"{_ICONS[r.status]:<8} {r.name:<14} {r.summary}" for r in results]
    errors = sum(r.status is Status.ERROR for r in results)
    warnings = sum(r.status is Status.WARNING for r in results)
    lines += ["", f"{errors} erro(s), {warnings} aviso(s). Use --json para detalhes."]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verifica o ambiente do Jarvis.")
    parser.add_argument("--json", action="store_true", help="saída detalhada em JSON")
    args = parser.parse_args(argv)

    results = run_all_checks(get_settings_or_exit())
    if args.json:
        print(json.dumps([asdict(r) for r in results], indent=2, ensure_ascii=False))
    else:
        print(render_text(results))
    return 1 if any(r.status is Status.ERROR for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
