from __future__ import annotations

from pathlib import Path

import pytest

from app.core.preferences import MAX_FILE_BYTES, Preferences, PreferenceStore


def test_missing_file_means_no_preferences(tmp_path: Path) -> None:
    assert PreferenceStore(tmp_path / "preferences.json").load() == Preferences()


def test_update_saves_and_keeps_other_fields(tmp_path: Path) -> None:
    store = PreferenceStore(tmp_path / "sub" / "preferences.json")
    store.update(voice="pt_BR-faber-medium")
    store.update(speech_speed=1.2)
    reloaded = PreferenceStore(store.path).load()
    assert reloaded == Preferences(voice="pt_BR-faber-medium", speech_speed=1.2)
    assert list(store.path.parent.iterdir()) == [store.path]  # no temporary file left


@pytest.mark.parametrize(
    "content",
    [b"not json", b'{"speech_speed": 9}', b'["a"]', b"\xff\xfe", b'{"voice": ""}'],
)
def test_invalid_file_is_ignored(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "preferences.json"
    path.write_bytes(content)
    assert PreferenceStore(path).load() == Preferences()


def test_oversized_file_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "preferences.json"
    path.write_text('{"voice": "pt_BR-faber-medium"}' + " " * MAX_FILE_BYTES)
    assert PreferenceStore(path).load() == Preferences()


def test_unknown_fields_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "preferences.json"
    path.write_text('{"voice": "pt_BR-jeff-medium", "future": true}')
    assert PreferenceStore(path).load().voice == "pt_BR-jeff-medium"


def test_invalid_update_writes_nothing(tmp_path: Path) -> None:
    store = PreferenceStore(tmp_path / "preferences.json")
    with pytest.raises(ValueError):
        store.update(sentence_pause=5.0)
    assert not store.path.exists()
