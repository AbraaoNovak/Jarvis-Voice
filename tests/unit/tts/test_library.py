from __future__ import annotations

from pathlib import Path

import pytest

from app.core.preferences import PreferenceStore
from app.services.tts import PiperLibrary, VoiceChoice, VoiceNotFoundError, voice_files
from app.services.tts.library import KNOWN_VOICES, describe_voice, installed_voices
from tests.fakes.tts import VOICE, Loader

CADU = "pt_BR-cadu-medium"


def install(voices_dir: Path, voice: str, card: str = "* License: CC0") -> None:
    files = voice_files(voices_dir, voice)
    files.model.parent.mkdir(parents=True, exist_ok=True)
    files.model.write_bytes(b"onnx")
    files.config.write_text("{}")
    files.card.write_text(card)


def library(tmp_path: Path, default: str = CADU, **options: object) -> PiperLibrary:
    return PiperLibrary(
        tmp_path / "piper",
        "rev",
        PreferenceStore(tmp_path / "preferences.json"),
        VoiceChoice(default, 1.0, 0.2),
        **options,  # type: ignore[arg-type]
    )


def test_describe_voice() -> None:
    option = describe_voice("pt_PT-tugão-medium", installed=False, license_text=None)
    assert (option.name, option.accent, option.quality) == (
        "Tugão",
        "Português de Portugal",
        "média",
    )
    assert option.license == "CC0" and option.download_mb == 63
    assert describe_voice(CADU, installed=True, license_text=None).download_mb is None


def test_catalog_lists_known_voices_and_installed_portuguese_ones(tmp_path: Path) -> None:
    voices = tmp_path / "piper"
    install(voices, VOICE)  # pt_BR-faber-medium, a known voice
    install(voices, "pt_BR-nova-high", card="* License: CC BY 4.0")
    install(voices, "en_US-lessac-medium")  # not Portuguese: left out
    (voices / "pt" / "pt_BR" / "solta").mkdir(parents=True)
    (voices / "pt" / "pt_BR" / "solta" / "pt_BR-solta-low.onnx").write_bytes(b"")  # wrong place
    catalog = {option.id: option for option in library(tmp_path).catalog()}
    assert list(catalog)[: len(KNOWN_VOICES)] == list(KNOWN_VOICES)
    assert catalog[VOICE].installed and not catalog[CADU].installed
    assert catalog["pt_BR-nova-high"].license == "CC BY 4.0"
    assert "en_US-lessac-medium" not in catalog and "pt_BR-solta-low" not in catalog


def test_configured_voice_is_always_in_the_catalog(tmp_path: Path) -> None:
    catalog = library(tmp_path, default="en_US-lessac-medium").catalog()
    assert "en_US-lessac-medium" in [option.id for option in catalog]


def test_installed_voices_ignores_incomplete_files(tmp_path: Path) -> None:
    install(tmp_path, VOICE)
    voice_files(tmp_path, VOICE).config.unlink()
    assert installed_voices(tmp_path) == []


def test_remembered_choice_falls_back_field_by_field(tmp_path: Path) -> None:
    lib = library(tmp_path)
    assert lib.remembered() == VoiceChoice(CADU, 1.0, 0.2)
    PreferenceStore(tmp_path / "preferences.json").update(voice="pt_BR-x-medium", speech_speed=1.3)
    assert lib.remembered() == VoiceChoice(CADU, 1.3, 0.2)  # unknown voice ignored


def test_save_and_remember(tmp_path: Path) -> None:
    lib = library(tmp_path)
    lib.save(VoiceChoice(VOICE, 0.9, 0.5))
    assert library(tmp_path).remembered() == VoiceChoice(VOICE, 0.9, 0.5)


def test_load_only_voices_from_the_catalog(tmp_path: Path) -> None:
    lib = library(tmp_path, downloader=lambda *args: pytest.fail("must not download"))
    with pytest.raises(VoiceNotFoundError, match="não está na lista"):
        lib.load("pt_BR-qualquer-medium")


def test_load_installed_voice(tmp_path: Path) -> None:
    install(tmp_path / "piper", VOICE)
    loader = Loader()
    tts = library(tmp_path, voice_loader=loader).load(VOICE)
    assert loader.loads == 1 and tts.synthesize("Oi").sample_rate == 22050
