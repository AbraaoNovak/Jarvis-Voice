"""In-memory assistant components: microphone, speech recognition, model and voice."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncGenerator, AsyncIterable, Callable, Sequence
from dataclasses import dataclass, field

import numpy as np

from app.services.ai import AiError, ChatCompleted, ChatEvent, ChatMessage, ChatStats, TextDelta
from app.services.assistant import (
    Assistant,
    Components,
    Event,
    EventBus,
    Subscription,
)
from app.services.audio import AudioLevel, AudioStreamError, Recording
from app.services.stt import Transcript
from app.services.tts import SpeechResult

LevelListener = Callable[[AudioLevel], None]


def recording(seconds: float = 1.0, peak_dbfs: float = -12.0) -> Recording:
    return Recording(
        samples=np.full(int(16_000 * seconds), 0.1, np.float32),
        sample_rate=16_000,
        level=AudioLevel(rms_dbfs=peak_dbfs - 10, peak_dbfs=peak_dbfs),
        truncated=False,
        dropped_input=False,
    )


class FakeRecorder:
    def __init__(self, result: Recording | None = None, fail_start: bool = False) -> None:
        self.result = result or recording()
        self.fail_start = fail_start
        self.on_level: LevelListener | None = None
        self.started = 0
        self.stopped = 0
        self.recording = False

    def start(self) -> None:
        if self.fail_start:
            raise AudioStreamError("Microfone ocupado por outro programa.")
        self.started += 1
        self.recording = True
        if self.on_level is not None:  # like PortAudio: called from another thread
            listener = self.on_level
            thread = threading.Thread(target=listener, args=(AudioLevel(-30.0, -18.0),))
            thread.start()
            thread.join()

    def stop(self) -> Recording:
        self.stopped += 1
        self.recording = False
        return self.result


class FakeStt:
    def __init__(self, text: str = "Que horas são?", error: Exception | None = None) -> None:
        self.text = text
        self.error = error
        self.calls = 0

    def load(self) -> None:
        return None

    def transcribe(self, samples: object) -> Transcript:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return Transcript(self.text, "pt", 1.0, 0.1)


ANSWER = "São dez horas."


class FakeLlm:
    """Streams two pieces. With ``hold`` set, waits before the second until released."""

    def __init__(self, error: AiError | None = None, hold: bool = False) -> None:
        self.error = error
        self.hold = hold
        self.release = asyncio.Event()
        self.calls: list[list[ChatMessage]] = []
        self.closed_streams = 0
        self.model = "fake:1b"

    async def list_models(self) -> list[str]:
        return [self.model]

    async def warm_up(self) -> float:
        return 0.0

    async def stream_chat(self, messages: Sequence[ChatMessage]) -> AsyncGenerator[ChatEvent]:
        self.calls.append(list(messages))
        try:
            if self.error is not None:
                raise self.error
            yield TextDelta("São dez ")
            if self.hold:
                await self.release.wait()
            yield TextDelta("horas.")
            yield ChatCompleted(ChatStats(self.model, 0.2, 0.5, 10, 4), ANSWER)
        finally:
            self.closed_streams += 1


class FakeSpeaker:
    def __init__(self) -> None:
        self.spoken: list[str] = []
        self.stops = 0

    def stop(self) -> None:
        self.stops += 1

    async def speak_stream(self, pieces: AsyncIterable[str]) -> SpeechResult:
        async for piece in pieces:
            self.spoken.append(piece)
        return SpeechResult(1, 0.3, 0.05, 1.0, interrupted=False)


@dataclass
class Kit:
    """Components plus handles on the fakes, for assertions."""

    llm: FakeLlm = field(default_factory=FakeLlm)
    recorder: FakeRecorder | None = field(default_factory=FakeRecorder)
    stt: FakeStt | None = field(default_factory=FakeStt)
    speaker: FakeSpeaker | None = field(default_factory=FakeSpeaker)
    closed: bool = False
    load_error: Exception | None = None

    async def load(self, on_level: LevelListener) -> Components:
        if self.load_error is not None:
            raise self.load_error
        if self.recorder is not None:
            self.recorder.on_level = on_level

        async def close() -> None:
            self.closed = True

        return Components(
            llm=self.llm,
            recorder=self.recorder,
            stt=self.stt,
            speaker=self.speaker,
            model=self.llm.model,
            input_device="Microfone" if self.recorder else None,
            output_device="Alto-falantes" if self.speaker else None,
            stt_model="small (cpu)",
            voice="pt_BR-cadu-medium",
            close=close,
        )


def drain(subscription: Subscription) -> list[Event]:
    events: list[Event] = []
    while (event := subscription.get_nowait()) is not None:
        events.append(event)
    return events


async def wait_for(condition: Callable[[], bool], timeout: float = 2.0) -> None:
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.005)


async def started(kit: Kit, **options: float) -> tuple[Assistant, EventBus]:
    bus = EventBus()
    assistant = Assistant(bus, kit.load, **options)
    assistant.start()
    await assistant.wait_loaded()
    return assistant, bus
