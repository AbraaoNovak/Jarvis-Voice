"""The voices Jarvis can switch between, and the user's choice of voice and pace.

The catalog is the Portuguese voices already on disk plus a short list of known
voices that can be downloaded on demand from the pinned ``rhasspy/piper-voices``
revision. Only names in the catalog can be loaded: a client can pick a voice, never
make the server fetch an arbitrary file or path.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from app.core.config import Settings
from app.core.preferences import PreferenceStore
from app.services.tts.base import (
    MAX_PAUSE,
    MAX_SPEED,
    MIN_PAUSE,
    MIN_SPEED,
    TextToSpeech,
    VoiceNotFoundError,
)
from app.services.tts.piper_engine import PiperConfig, PiperEngine, PiperVoiceAdapter, VoiceLoader
from app.services.tts.voices import (
    VOICE_NAME,
    Downloader,
    declared_license,
    hf_downloader,
    voice_files,
)

logger = logging.getLogger(__name__)

SUPPORTED_LANGUAGE = "pt"
MAX_INSTALLED_SCAN = 50

ACCENTS = {"pt_BR": "Português do Brasil", "pt_PT": "Português de Portugal"}
QUALITIES = {"x_low": "muito baixa", "low": "baixa", "medium": "média", "high": "alta"}


@dataclass(frozen=True)
class KnownVoice:
    license: str  # of the dataset, as the voice's MODEL_CARD declares it (checked by hand)
    download_mb: int


# Portuguese voices at the pinned revision (TD-05). Licenses read from each MODEL_CARD.
KNOWN_VOICES: dict[str, KnownVoice] = {
    "pt_BR-cadu-medium": KnownVoice("CC0", 63),
    "pt_BR-faber-medium": KnownVoice("CC0", 63),
    "pt_BR-jeff-medium": KnownVoice("CC0", 63),
    "pt_BR-edresson-low": KnownVoice("CC BY 4.0", 63),
    "pt_PT-tugão-medium": KnownVoice("CC0", 63),
}


@dataclass(frozen=True)
class VoiceOption:
    id: str  # the voice name, e.g. pt_BR-cadu-medium
    name: str  # "Cadu"
    accent: str  # "Português do Brasil"
    quality: str  # "média"
    installed: bool
    license: str | None
    download_mb: int | None  # size to download when not installed


@dataclass(frozen=True)
class VoiceChoice:
    voice: str
    speed: float = 1.0
    pause_seconds: float = 0.2

    def __post_init__(self) -> None:
        if not MIN_SPEED <= self.speed <= MAX_SPEED:
            raise ValueError(f"speed must be between {MIN_SPEED} and {MAX_SPEED}")
        if not MIN_PAUSE <= self.pause_seconds <= MAX_PAUSE:
            raise ValueError(f"pause must be between {MIN_PAUSE} and {MAX_PAUSE}")


def describe_voice(voice: str, installed: bool, license_text: str | None) -> VoiceOption:
    match = VOICE_NAME.fullmatch(voice)
    if match is None:
        raise ValueError(f"invalid voice name: {voice!r}")
    locale = f"{match['language']}_{match['region']}"
    known = KNOWN_VOICES.get(voice)
    return VoiceOption(
        id=voice,
        name=match["speaker"].replace("_", " ").title(),
        accent=ACCENTS.get(locale, locale),
        quality=QUALITIES[match["quality"]],
        installed=installed,
        license=license_text or (known.license if known else None),
        download_mb=None if installed or known is None else known.download_mb,
    )


def installed_voices(voices_dir: Path) -> list[str]:
    """Names of the complete voices on disk (model and config), in the expected layout."""
    found: list[str] = []
    for model in sorted(voices_dir.glob("*/*/*/*/*.onnx"))[:MAX_INSTALLED_SCAN]:
        name = model.name.removesuffix(".onnx")
        if VOICE_NAME.fullmatch(name) is None:
            continue
        files = voice_files(voices_dir, name)
        if files.model == model and files.installed:
            found.append(name)
    return found


class PiperLibrary:
    """Catalog, loading and remembered choice for Piper voices. Blocking: use threads."""

    def __init__(
        self,
        voices_dir: Path,
        revision: str,
        store: PreferenceStore,
        default: VoiceChoice,
        *,
        downloader: Downloader = hf_downloader,
        voice_loader: VoiceLoader = PiperVoiceAdapter,
        on_download: Callable[[str], None] | None = None,
    ) -> None:
        self._voices_dir = voices_dir
        self._revision = revision
        self._store = store
        self._default = default
        self._downloader = downloader
        self._voice_loader = voice_loader
        self._on_download = on_download

    @property
    def default(self) -> VoiceChoice:
        return self._default

    def remembered(self) -> VoiceChoice:
        """The saved choice, field by field; the defaults fill what is missing or invalid."""
        saved = self._store.load()
        voice = saved.voice if saved.voice in self._catalog_ids() else self._default.voice
        return replace(
            self._default,
            voice=voice,
            speed=saved.speech_speed if saved.speech_speed is not None else self._default.speed,
            pause_seconds=(
                saved.sentence_pause
                if saved.sentence_pause is not None
                else self._default.pause_seconds
            ),
        )

    def catalog(self) -> list[VoiceOption]:
        installed = set(installed_voices(self._voices_dir))
        names = [*KNOWN_VOICES]
        # Other installed voices in Portuguese, and the configured voice whatever it is.
        others = {n for n in installed if n.startswith(f"{SUPPORTED_LANGUAGE}_")}
        others.add(self._default.voice)
        names += sorted(others - KNOWN_VOICES.keys())
        options = []
        for name in names:
            is_installed = name in installed
            card = voice_files(self._voices_dir, name).card
            license_text = _license_value(declared_license(card)) if is_installed else None
            options.append(describe_voice(name, is_installed, license_text))
        return options

    def load(self, voice: str) -> TextToSpeech:
        """Prepare a voice from the catalog, downloading it if needed (seconds to minutes)."""
        if voice not in self._catalog_ids():
            raise VoiceNotFoundError(f"A voz '{voice}' não está na lista de vozes disponíveis.")
        engine = PiperEngine(
            PiperConfig(voice, self._voices_dir, self._revision),
            voice_loader=self._voice_loader,
            downloader=self._downloader,
            on_download=self._on_download,
        )
        engine.load()
        return engine

    def save(self, choice: VoiceChoice) -> None:
        self._store.update(
            voice=choice.voice,
            speech_speed=choice.speed,
            sentence_pause=choice.pause_seconds,
        )

    def _catalog_ids(self) -> set[str]:
        return {option.id for option in self.catalog()}


def _license_value(line: str | None) -> str | None:
    """'License: CC0' -> 'CC0' (the model card line, already sanitized)."""
    if line is None:
        return None
    label, separator, value = line.partition(":")
    if separator and label.strip().lower() in {"license", "licença", "licence"}:
        return value.strip() or None
    return line


def library_from_settings(
    settings: Settings, on_download: Callable[[str], None] | None = None
) -> PiperLibrary:
    return PiperLibrary(
        settings.voices_dir,
        settings.tts_voice_revision,
        PreferenceStore(settings.preferences_file),
        VoiceChoice(settings.tts_voice, settings.tts_speed, settings.tts_sentence_pause),
        on_download=on_download,
    )
