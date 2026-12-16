"""Download the reference repositories listed in references/manifest.toml.

Each repository is checked out, detached, at the exact audited commit, so the
research in docs/ stays reproducible. Existing clones are moved to the pinned
commit only when they have no local changes. Upstream repositories are never
modified or pushed to.

Usage:  uv run python scripts/fetch_references.py [--only NAME ...]
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REFERENCES_DIR = ROOT / "references"
MANIFEST = REFERENCES_DIR / "manifest.toml"

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_URL = re.compile(r"^https://(github\.com|gitlab\.com)/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")


class ManifestError(ValueError):
    """The manifest contains an entry that is unsafe or malformed."""


@dataclass(frozen=True)
class Reference:
    name: str
    url: str
    commit: str


def parse_manifest(text: str) -> list[Reference]:
    """Validate every entry: names become paths and URLs reach the network."""
    data = tomllib.loads(text)
    references: list[Reference] = []
    seen: set[str] = set()
    for entry in data.get("repository", []):
        name, url, commit = entry.get("name", ""), entry.get("url", ""), entry.get("commit", "")
        if not _NAME.fullmatch(name) or name in {".", ".."}:
            raise ManifestError(f"invalid repository name: {name!r}")
        if not _URL.fullmatch(url):
            raise ManifestError(f"{name}: only https GitHub/GitLab URLs are allowed: {url!r}")
        if not _COMMIT.fullmatch(commit):
            raise ManifestError(f"{name}: commit must be a full 40-character SHA-1")
        if name in seen:
            raise ManifestError(f"duplicate repository name: {name}")
        seen.add(name)
        references.append(Reference(name, url, commit))
    return references


def _git(*args: str, cwd: Path | None = None) -> str:
    git = shutil.which("git")
    if git is None:
        raise SystemExit("Git não encontrado no PATH.")
    completed = subprocess.run(  # noqa: S603 - fixed executable, validated arguments
        [git, *args], cwd=cwd, capture_output=True, text=True, check=False
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or f"git {args[0]} failed")
    return completed.stdout.strip()


def fetch(reference: Reference) -> str:
    target = REFERENCES_DIR / reference.name
    if not target.exists():
        target.mkdir(parents=True)
        _git("init", "--quiet", cwd=target)
        _git("remote", "add", "origin", reference.url, cwd=target)
    elif _git("status", "--porcelain", cwd=target):
        return "ignorado: há alterações locais"
    elif _git("rev-parse", "HEAD", cwd=target) == reference.commit:
        return "já atualizado"
    _git("fetch", "--quiet", "--depth", "1", "origin", reference.commit, cwd=target)
    _git("checkout", "--quiet", "--detach", "FETCH_HEAD", cwd=target)
    return "baixado"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", nargs="+", metavar="NAME", help="baixa apenas estes")
    args = parser.parse_args(argv)

    references = parse_manifest(MANIFEST.read_text(encoding="utf-8"))
    if args.only:
        unknown = set(args.only) - {r.name for r in references}
        if unknown:
            parser.error(f"desconhecido(s): {', '.join(sorted(unknown))}")
        references = [r for r in references if r.name in args.only]

    failures = 0
    for reference in references:
        try:
            outcome = fetch(reference)
        except RuntimeError as exc:
            failures += 1
            outcome = f"FALHOU: {exc}"
        print(f"{reference.name:<16} {reference.commit[:12]}  {outcome}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
