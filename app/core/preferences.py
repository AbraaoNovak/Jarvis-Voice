"""Choices the user makes in the interface, remembered between runs.

A small JSON file in the data folder (``data/preferences.json``). It holds no
secrets and no conversation content. The file is treated as untrusted input: a
missing, oversized or invalid file means "no preferences", never a crash, and
each value is still checked again by whoever uses it. Writes are atomic (a
temporary file renamed over the old one), so a crash never leaves half a file.
"""

from __future__ import annotations

import contextlib
import logging
import os
import tempfile
import threading
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

logger = logging.getLogger(__name__)

MAX_FILE_BYTES = 64 * 1024


class Preferences(BaseModel):
    """Empty fields mean "use the setting from .env"."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    voice: str | None = Field(default=None, min_length=1, max_length=80)
    speech_speed: float | None = Field(default=None, ge=0.5, le=2.0)
    sentence_pause: float | None = Field(default=None, ge=0.0, le=1.0)


class PreferenceStore:
    """Reads and updates the preferences file. Thread-safe."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> Preferences:
        with self._lock:
            return self._read()

    def update(self, **changes: object) -> Preferences:
        """Change some fields and save. Invalid values raise ``ValueError``; nothing is written."""
        with self._lock:
            current = self._read()
            try:
                updated = Preferences.model_validate({**current.model_dump(), **changes})
            except ValidationError as exc:
                raise ValueError("invalid preference") from exc
            self._write(updated)
            return updated

    def _read(self) -> Preferences:
        try:
            if self._path.stat().st_size > MAX_FILE_BYTES:
                logger.warning("preferences file too large; ignored")
                return Preferences()
            return Preferences.model_validate_json(self._path.read_bytes())
        except FileNotFoundError:
            return Preferences()
        except (OSError, ValidationError) as exc:
            logger.warning(
                "preferences file unreadable; ignored", extra={"error": type(exc).__name__}
            )
            return Preferences()

    def _write(self, preferences: Preferences) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        data = preferences.model_dump_json(indent=2, exclude_none=True) + "\n"
        handle, name = tempfile.mkstemp(
            prefix=".preferences-", suffix=".tmp", dir=self._path.parent
        )
        temporary = Path(name)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                file.write(data)
            temporary.replace(self._path)
        except BaseException:
            with contextlib.suppress(OSError):
                temporary.unlink()
            raise
