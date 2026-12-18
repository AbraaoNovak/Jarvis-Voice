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
    VoiceSetup,
)
from app.services.audio import AudioLevel, AudioStreamError, Recording
from app.services.stt import Transcript
from app.services.tts import (
    SpeechResult,
    TextToSpeech,
    TtsError,
    VoiceChoice,
    VoiceOption,
    describe_voice,
)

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


CADU = "pt_BR-cadu-medium"
FABER = "pt_BR-faber-medium"


class FakeVoice:
    """A loaded voice; only its name matters to the fakes."""

    def __init__(self, name: str) -> None:
        self.name = name

    def load(self) -> None:
        return None

    def synthesize(self, text: str, speed: float = 1.0) -> object:
        raise AssertionError("FakeSpeaker never synthesizes")


class FakeSpeaker:
    def __init__(self) -> None:
        self.spoken: list[str] = []
        self.stops = 0
        self.voice = CADU
        self.style = (1.0, 0.2)
        self.voices_used: list[str] = []  # voice of each answer, when it started

    def stop(self) -> None:
        self.stops += 1

    def use_voice(self, tts: TextToSpeech) -> None:
        assert isinstance(tts, FakeVoice)
        self.voice = tts.name

    def set_style(self, speed: float, pause_seconds: float) -> None:
        self.style = (speed, pause_seconds)

    async def speak_stream(self, pieces: AsyncIterable[str]) -> SpeechResult:
        self.voices_used.append(self.voice)
        async for piece in pieces:
            self.spoken.append(piece)
        return SpeechResult(1, 0.3, 0.05, 1.0, interrupted=False)


class FakeLibrary:
    """Cadu installed, Faber to download. ``gate`` holds loads until set."""

    def __init__(self, remembered: VoiceChoice | None = None) -> None:
        self.default = VoiceChoice(CADU, 1.0, 0.2)
        self._remembered = remembered or self.default
        self.installed = {CADU}
        self.broken: set[str] = set()
        self.gate = threading.Event()
        self.gate.set()
        self.loads: list[str] = []
        self.saved: list[VoiceChoice] = []
        self.fail_save = False

    def remembered(self) -> VoiceChoice:
        return self._remembered

    def catalog(self) -> list[VoiceOption]:
        return [describe_voice(name, name in self.installed, "CC0") for name in (CADU, FABER)]

    def load(self, voice: str) -> TextToSpeech:
        self.loads.append(voice)
        assert self.gate.wait(timeout=5)
        if voice in self.broken:
            raise TtsError(f"A voz '{voice}' não pôde ser carregada.")
        self.installed.add(voice)
        return FakeVoice(voice)  # type: ignore[return-value]

    def save(self, choice: VoiceChoice) -> None:
        if self.fail_save:
            raise OSError("disco cheio")
        self.saved.append(choice)

    def setup(self) -> VoiceSetup:
        choice = self.remembered()
        return VoiceSetup(self, choice, tuple(self.catalog()))


@dataclass
class Kit:
    """Components plus handles on the fakes, for assertions."""

    llm: FakeLlm = field(default_factory=FakeLlm)
    recorder: FakeRecorder | None = field(default_factory=FakeRecorder)
    stt: FakeStt | None = field(default_factory=FakeStt)
    speaker: FakeSpeaker | None = field(default_factory=FakeSpeaker)
    library: FakeLibrary = field(default_factory=FakeLibrary)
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
            voices=self.library.setup() if self.speaker else None,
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
