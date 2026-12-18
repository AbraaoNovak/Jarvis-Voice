"""Piper voices: where they live on disk and how they are downloaded.

Voices come from the official repository on Hugging Face (``rhasspy/piper-voices``)
at a configurable revision. The voice name is validated before it becomes part of
a path or URL. Each voice has its own license, declared in its ``MODEL_CARD``.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.services.tts.base import VoiceNotFoundError

REPOSITORY = "rhasspy/piper-voices"
VOICE_NAME = re.compile(
    # Speaker names may carry accents (pt_PT-tugão-medium); never "/", "\\" or ".".
    r"^(?P<language>[a-z]{2,3})_(?P<region>[A-Z]{2})-(?P<speaker>[a-z0-9_à-öø-ÿ]{1,40})"
    r"-(?P<quality>x_low|low|medium|high)$"
)
MAX_LICENSE_CHARS = 200

# (repo_id, filename, revision, local_dir) -> local path; huggingface_hub's in production.
Downloader = Callable[[str, str, str, Path], str]


@dataclass(frozen=True)
class VoiceFiles:
    voice: str
    model: Path  # ONNX network
    config: Path  # sample rate, phonemes, speakers
    card: Path  # MODEL_CARD: dataset and license

    @property
    def installed(self) -> bool:
        return self.model.is_file() and self.config.is_file()


def repository_dir(voice: str) -> str:
    """Folder of the voice in the repository, e.g. ``pt/pt_BR/faber/medium``."""
    match = VOICE_NAME.fullmatch(voice)
    if match is None:
        raise ValueError(f"invalid voice name: {voice!r}")
    language, region = match["language"], match["region"]
    return f"{language}/{language}_{region}/{match['speaker']}/{match['quality']}"


def voice_files(voices_dir: Path, voice: str) -> VoiceFiles:
    folder = voices_dir / repository_dir(voice)
    return VoiceFiles(
        voice=voice,
        model=folder / f"{voice}.onnx",
        config=folder / f"{voice}.onnx.json",
        card=folder / "MODEL_CARD",
    )


def hf_downloader(repo_id: str, filename: str, revision: str, local_dir: Path) -> str:
    from huggingface_hub import hf_hub_download  # installed with faster-whisper

    return str(
        hf_hub_download(repo_id=repo_id, filename=filename, revision=revision, local_dir=local_dir)
    )


def download_voice(
    voices_dir: Path, voice: str, revision: str, downloader: Downloader = hf_downloader
) -> VoiceFiles:
    """Download the voice files that are missing. Partial files never look installed."""
    files = voice_files(voices_dir, voice)
    folder = repository_dir(voice)
    for path in (files.card, files.config, files.model):  # small files first
        if path.is_file():
            continue
        try:
            downloader(REPOSITORY, f"{folder}/{path.name}", revision, voices_dir)
        except Exception as exc:  # network, HTTP 404, disk: all mean "not available"
            raise VoiceNotFoundError(
                f"Não foi possível baixar a voz '{voice}' ({type(exc).__name__}). Confira a "
                "internet e o nome da voz (lista em https://huggingface.co/rhasspy/piper-voices)."
            ) from exc
    return files


def declared_license(card: Path) -> str | None:
    """The license line of a model card, sanitized for display (the card is untrusted text)."""
    try:
        text = card.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        if "license" in line.lower() or "licença" in line.lower():
            visible = "".join(char for char in line if unicodedata.category(char)[0] not in {"C"})
            cleaned = visible.strip(" *-#>`").strip()
            if cleaned:
                return cleaned[:MAX_LICENSE_CHARS]
    return None
