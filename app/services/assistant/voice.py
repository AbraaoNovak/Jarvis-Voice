"""Changing the voice, pace and pause while Jarvis runs, without breaking anything.

- A new voice loads (or downloads) in a worker thread while the current one keeps
  speaking; it is used from the next answer on, never in the middle of one.
- If it fails to load, the current voice stays and the user gets the reason.
- Requests that arrive while a voice is loading are not stacked up: when the load
  ends, only the newest request still counts (the one the user saw last).
- The choice is saved, so the next start uses it; failing to save only warns.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import logging
from collections.abc import AsyncIterable, Callable
from dataclasses import dataclass, replace
from typing import Protocol

from app.services.assistant.errors import error_event
from app.services.assistant.events import (
    ErrorCode,
    ErrorEvent,
    Event,
    VoiceInfo,
    VoiceSettingsEvent,
)
from app.services.tts import SpeechResult, TextToSpeech, VoiceChoice, VoiceOption

logger = logging.getLogger(__name__)

NOT_SAVED = "A escolha já vale agora, mas não pôde ser salva para a próxima vez."
UNKNOWN_VOICE = "Essa voz não está na lista de vozes disponíveis."

Publish = Callable[[Event], None]


class VoiceOutput(Protocol):
    """Speaks streamed text (``Speaker``). ``stop`` interrupts at once."""

    def stop(self) -> None: ...

    async def speak_stream(self, pieces: AsyncIterable[str]) -> SpeechResult: ...

    def use_voice(self, tts: TextToSpeech) -> None: ...

    def set_style(self, speed: float, pause_seconds: float) -> None: ...


class VoiceLibrary(Protocol):
    """Voices that can be chosen (``PiperLibrary``). Every call blocks: use a thread."""

    @property
    def default(self) -> VoiceChoice:
        """The choice from the settings (.env)."""
        ...

    def remembered(self) -> VoiceChoice:
        """The saved choice, completed with the defaults."""
        ...

    def catalog(self) -> list[VoiceOption]: ...

    def load(self, voice: str) -> TextToSpeech: ...

    def save(self, choice: VoiceChoice) -> None: ...


@dataclass(frozen=True)
class VoiceSetup:
    """What the loader prepared: the library, the choice in use and the catalog."""

    library: VoiceLibrary
    choice: VoiceChoice
    catalog: tuple[VoiceOption, ...]


class VoiceSwitcher:
    """Lives on the event loop. ``request`` returns at once; loading runs in a task."""

    def __init__(self, setup: VoiceSetup, speaker: VoiceOutput, publish: Publish) -> None:
        self._library = setup.library
        self._choice = setup.choice
        self._catalog = setup.catalog
        self._speaker = speaker
        self._publish = publish
        self._wanted: str | None = None
        self._worker: asyncio.Task[None] | None = None
        self._save_lock = asyncio.Lock()

    @property
    def choice(self) -> VoiceChoice:
        return self._choice

    def event(self) -> VoiceSettingsEvent:
        return VoiceSettingsEvent(
            voice=self._choice.voice,
            pending=self._wanted if self._wanted != self._choice.voice else None,
            speed=self._choice.speed,
            pause_seconds=self._choice.pause_seconds,
            voices=tuple(VoiceInfo(**dataclasses.asdict(option)) for option in self._catalog),
        )

    def request(self, voice: str) -> None:
        """Switch to ``voice`` (an id from the catalog) as soon as it is loaded."""
        if voice not in {option.id for option in self._catalog}:
            self._publish(ErrorEvent(code=ErrorCode.INVALID, message=UNKNOWN_VOICE))
            return
        if self._worker is None and voice == self._choice.voice:
            self._publish(self.event())  # nothing to do; confirm the current state
            return
        self._wanted = voice
        if self._worker is None:
            self._worker = asyncio.create_task(self._switch(), name="voice-switch")
        self._publish(self.event())

    async def set_speech(self, speed: float, pause_seconds: float) -> None:
        choice = replace(self._choice, speed=speed, pause_seconds=pause_seconds)  # validates
        self._speaker.set_style(choice.speed, choice.pause_seconds)
        self._choice = choice
        self._publish(self.event())
        await self._save()

    async def aclose(self) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.cancel()
            await asyncio.wait({worker})

    async def _switch(self) -> None:
        try:
            while self._wanted is not None and self._wanted != self._choice.voice:
                target = self._wanted
                try:
                    tts = await asyncio.to_thread(self._library.load, target)
                except Exception as exc:
                    if self._wanted == target:
                        self._wanted = None
                    self._publish(error_event(exc, "Não foi possível trocar de voz: "))
                    continue
                if self._wanted != target:
                    continue  # superseded while loading: only the newest request counts
                self._speaker.use_voice(tts)
                self._choice = replace(self._choice, voice=target)
                self._wanted = None
                logger.info("voice switched", extra={"voice": target})
                await self._refresh_catalog()  # a downloaded voice is now installed
                await self._save()
        finally:
            self._wanted = None
            self._worker = None
            with contextlib.suppress(RuntimeError):  # the loop is closing
                self._publish(self.event())

    async def _refresh_catalog(self) -> None:
        try:
            self._catalog = tuple(await asyncio.to_thread(self._library.catalog))
        except OSError as exc:
            logger.warning("voice catalog not refreshed", extra={"error": type(exc).__name__})

    async def _save(self) -> None:
        async with self._save_lock:  # the last save always writes the latest choice
            try:
                await asyncio.to_thread(self._library.save, self._choice)
            except (OSError, ValueError) as exc:
                logger.warning("voice choice not saved", extra={"error": type(exc).__name__})
                self._publish(ErrorEvent(code=ErrorCode.INTERNAL, message=NOT_SAVED))
