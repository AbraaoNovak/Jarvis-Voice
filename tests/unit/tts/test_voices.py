from __future__ import annotations

from pathlib import Path

import pytest

from app.services.tts import VoiceNotFoundError, declared_license, voice_files
from app.services.tts.voices import REPOSITORY, download_voice, repository_dir


def test_repository_layout() -> None:
    assert repository_dir("pt_BR-faber-medium") == "pt/pt_BR/faber/medium"
    files = voice_files(Path("vozes"), "pt_BR-faber-medium")
    folder = Path("vozes/pt/pt_BR/faber/medium")
    assert files.model == folder / "pt_BR-faber-medium.onnx"
    assert files.config == folder / "pt_BR-faber-medium.onnx.json"
    assert files.card == folder / "MODEL_CARD"


@pytest.mark.parametrize(
    "name",
    [
        "../../etc",
        "pt_BR-faber-medium/../x",
        "pt_BR-faber-ultra",
        "PT_br-faber-low",
        "pt_BR--low",
        "",
    ],
)
def test_unsafe_or_unknown_names_are_rejected(name: str) -> None:
    with pytest.raises(ValueError):
        repository_dir(name)


class FakeHub:
    def __init__(self, fail_on: str | None = None) -> None:
        self.fail_on = fail_on
        self.requested: list[tuple[str, str, str]] = []

    def __call__(self, repo_id: str, filename: str, revision: str, local_dir: Path) -> str:
        self.requested.append((repo_id, filename, revision))
        if self.fail_on and filename.endswith(self.fail_on):
            raise ConnectionError("offline")
        path = local_dir / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("* License: CC-BY-4.0\n" if filename.endswith("MODEL_CARD") else "x")
        return str(path)


def test_downloads_only_missing_files_at_the_given_revision(tmp_path: Path) -> None:
    hub = FakeHub()
    files = download_voice(tmp_path, "pt_BR-faber-medium", "abc123", hub)
    assert files.installed
    assert hub.requested == [
        (REPOSITORY, "pt/pt_BR/faber/medium/MODEL_CARD", "abc123"),
        (REPOSITORY, "pt/pt_BR/faber/medium/pt_BR-faber-medium.onnx.json", "abc123"),
        (REPOSITORY, "pt/pt_BR/faber/medium/pt_BR-faber-medium.onnx", "abc123"),
    ]
    again = FakeHub()
    download_voice(tmp_path, "pt_BR-faber-medium", "abc123", again)
    assert again.requested == []


def test_download_failure_is_a_friendly_error(tmp_path: Path) -> None:
    with pytest.raises(VoiceNotFoundError, match="Não foi possível baixar a voz"):
        download_voice(tmp_path, "pt_BR-faber-medium", "main", FakeHub(fail_on=".onnx"))
    assert not voice_files(tmp_path, "pt_BR-faber-medium").installed


@pytest.mark.parametrize(
    ("card", "expected"),
    [
        ("# Model card\n\n* License: CC0\n", "License: CC0"),
        ("Dataset: X\nLicença: CC BY 4.0\n", "Licença: CC BY 4.0"),
        ("License: MIT\x1b[31m vermelho", "License: MIT[31m vermelho"),
        ("Sem informação\n", None),
    ],
)
def test_declared_license(tmp_path: Path, card: str, expected: str | None) -> None:
    path = tmp_path / "MODEL_CARD"
    path.write_text(card, encoding="utf-8")
    assert declared_license(path) == expected


def test_declared_license_is_capped_and_missing_card_is_none(tmp_path: Path) -> None:
    path = tmp_path / "MODEL_CARD"
    path.write_text("License: " + "x" * 500, encoding="utf-8")
    assert len(declared_license(path) or "") == 200
    assert declared_license(tmp_path / "nada") is None
