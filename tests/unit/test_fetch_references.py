from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "fetch_references", ROOT / "scripts" / "fetch_references.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve types through sys.modules
    spec.loader.exec_module(module)
    return module


script = _load_script()
VALID_SHA = "a" * 40


def _entry(
    name: str = "repo", url: str = "https://github.com/owner/repo", commit: str = VALID_SHA
) -> str:
    return f'[[repository]]\nname = "{name}"\nurl = "{url}"\ncommit = "{commit}"\n'


def test_project_manifest_is_valid() -> None:
    references = script.parse_manifest((ROOT / "references" / "manifest.toml").read_text("utf-8"))
    assert {r.name for r in references} >= {"techo5-dot", "techo5", "openWakeWord"}


def test_valid_entry_is_parsed() -> None:
    [reference] = script.parse_manifest(_entry())
    assert reference == script.Reference("repo", "https://github.com/owner/repo", VALID_SHA)


@pytest.mark.parametrize("name", ["..", "../escape", "a/b", "", "-flag"])
def test_path_traversal_names_are_rejected(name: str) -> None:
    with pytest.raises(script.ManifestError):
        script.parse_manifest(_entry(name=name))


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/owner/repo",
        "file:///etc/passwd",
        "https://evil.example/owner/repo",
        "ext::sh -c touch% /tmp/pwned",
        "https://github.com/owner/repo/../../x",
    ],
)
def test_unsafe_urls_are_rejected(url: str) -> None:
    with pytest.raises(script.ManifestError):
        script.parse_manifest(_entry(url=url))


@pytest.mark.parametrize("commit", ["main", "abc123", "--upload-pack=evil", "G" * 40])
def test_commit_must_be_full_sha(commit: str) -> None:
    with pytest.raises(script.ManifestError):
        script.parse_manifest(_entry(commit=commit))


def test_duplicate_names_are_rejected() -> None:
    with pytest.raises(script.ManifestError, match="duplicate"):
        script.parse_manifest(_entry() + _entry())
