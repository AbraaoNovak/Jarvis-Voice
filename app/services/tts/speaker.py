"""Speaks streamed text: the next sentence is synthesized while the current one plays.

Two tasks share a small queue. The producer splits the text into sentences and
synthesizes them in a worker thread; the consumer plays them in order. ``stop``
interrupts at once: playback stops within one audio block, pending sentences are
dropped and the producer is cancelled.
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
import time
from collections.abc import AsyncIterable, AsyncIterator
from dataclasses import dataclass

from app.services.audio import AudioDevice, Player
from app.services.tts.base import SpeechAudio, TextToSpeech
from app.services.tts.sentences import SentenceSplitter, clean_for_speech

DEFAULT_QUEUE_SIZE = 4  # sentences synthesized ahead of playback


@dataclass(frozen=True)
class SpeechResult:
    sentences: int  # sentences played (completely or until interrupted)
    first_audio_seconds: float | None  # from the start until the first sentence began
    synthesis_seconds: float
    audio_seconds: float
    interrupted: bool

    @property
    def real_time_factor(self) -> float | None:
        """Synthesis time per second of speech: below 1 is faster than real time."""
        return self.synthesis_seconds / self.audio_seconds if self.audio_seconds else None


@dataclass(frozen=True)
class _Failed:
    error: Exception


class _End:
    pass


_END = _End()


class Speaker:
    """One answer at a time. ``stop`` may be called from the event loop at any moment."""

    def __init__(
        self,
        tts: TextToSpeech,
        player: Player,
        device: AudioDevice,
        *,
        volume: float = 1.0,
        queue_size: int = DEFAULT_QUEUE_SIZE,
    ) -> None:
        if queue_size < 1:
            raise ValueError("queue_size must be positive")
        self._tts = tts
        self._player = player
        self._device = device
        self._volume = volume
        self._queue_size = queue_size
        self._stop_requested = threading.Event()
        self._synthesis_seconds = 0.0

    def stop(self) -> None:
        self._stop_requested.set()
        self._player.stop()

    async def speak(self, text: str) -> SpeechResult:
        async def single() -> AsyncIterator[str]:
            yield text

        return await self.speak_stream(single())

    async def speak_stream(self, pieces: AsyncIterable[str]) -> SpeechResult:
        """Speak text as it arrives. Errors from ``pieces`` or the voice propagate."""
        self._stop_requested.clear()
        self._synthesis_seconds = 0.0
        started = time.perf_counter()
        queue: asyncio.Queue[SpeechAudio | _Failed | _End] = asyncio.Queue(self._queue_size)
        producer = asyncio.create_task(self._produce(pieces, queue))
        sentences, audio_seconds = 0, 0.0
        first_audio: float | None = None
        interrupted = False
        try:
            while True:
                item = await queue.get()
                if isinstance(item, _End):
                    break
                if isinstance(item, _Failed):
                    raise item.error
                if self._stop_requested.is_set():
                    interrupted = True
                    break
                if first_audio is None:
                    first_audio = time.perf_counter() - started
                sentences += 1
                audio_seconds += item.seconds
                # A stop() between the check above and the start of play() is caught
                # by the check after it: at most the current sentence is heard.
                finished = await asyncio.to_thread(
                    self._player.play,
                    item.samples,
                    item.sample_rate,
                    self._device,
                    volume=self._volume,
                )
                if not finished or self._stop_requested.is_set():
                    interrupted = True
                    break
        except asyncio.CancelledError:
            self._player.stop()  # the playing thread notices within one block
            raise
        finally:
            producer.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await producer
        return SpeechResult(
            sentences=sentences,
            first_audio_seconds=first_audio,
            synthesis_seconds=self._synthesis_seconds,
            audio_seconds=audio_seconds,
            interrupted=interrupted,
        )

    async def _produce(
        self,
        pieces: AsyncIterable[str],
        queue: asyncio.Queue[SpeechAudio | _Failed | _End],
    ) -> None:
        splitter = SentenceSplitter()
        try:
            async for piece in pieces:
                for sentence in splitter.feed(piece):
                    await self._synthesize_into(sentence, queue)
            for sentence in splitter.flush():
                await self._synthesize_into(sentence, queue)
            await queue.put(_END)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # handed to the consumer, which raises it to the caller
            await queue.put(_Failed(exc))

    async def _synthesize_into(
        self, sentence: str, queue: asyncio.Queue[SpeechAudio | _Failed | _End]
    ) -> None:
        if self._stop_requested.is_set():
            return
        speakable = clean_for_speech(sentence)
        if not speakable:
            return
        started = time.perf_counter()
        audio = await asyncio.to_thread(self._tts.synthesize, speakable)
        self._synthesis_seconds += time.perf_counter() - started
        if audio.samples.size:
            await queue.put(audio)
