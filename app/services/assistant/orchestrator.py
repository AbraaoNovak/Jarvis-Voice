"""The assistant's state machine: listen, transcribe, think, speak.

    loading ──> idle ──start_listening──> listening ──stop_listening──> transcribing
                 ^                                                         │
                 └──── speaking <──first word── thinking <──── question ───┘
                                                    ^
                                     ask (typed) ───┘

Commands are handled one at a time (a lock), so two clients can never start
two recordings. The slow part of an answer (transcribing, generating and
speaking) runs in a separate "turn" task, which keeps the assistant responsive:
``start_listening`` during an answer interrupts it at once (barge-in), and so do
``ask``, ``cancel`` and ``clear``.

The voice can be changed at any time (``set_voice``, ``set_speech``): see
``voice.py``. ``preview_voice`` says a short sample, like a tiny answer.

Privacy: neither the questions nor the answers are logged, and the recording
exists only in memory until it is transcribed.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Coroutine
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from app.services.ai import (
    ChatMessage,
    ChatModel,
    ChatStats,
    Conversation,
    TextDelta,
    ThinkingDelta,
)
from app.services.assistant.bus import EventBus
from app.services.assistant.errors import error_event
from app.services.assistant.events import (
    AnswerDeltaEvent,
    AnswerEvent,
    AskCommand,
    AssistantCommand,
    AssistantState,
    CancelCommand,
    ClearCommand,
    ClearedEvent,
    ErrorCode,
    ErrorEvent,
    Event,
    LevelEvent,
    PreviewVoiceCommand,
    QuestionEvent,
    ReadyEvent,
    SetSpeechCommand,
    SetVoiceCommand,
    StartListeningCommand,
    StateEvent,
    StopListeningCommand,
)
from app.services.assistant.voice import VoiceOutput, VoiceSetup, VoiceSwitcher
from app.services.audio import AudioError, AudioLevel, Recording
from app.services.audio.dsp import SILENCE_PEAK_DBFS
from app.services.stt import SpeechToText
from app.services.tts import SpeechResult

logger = logging.getLogger(__name__)

DEFAULT_MAX_RECORD_SECONDS = 30.0
MIN_SPEECH_SECONDS = 0.3  # shorter recordings are accidental key presses
LevelListener = Callable[[AudioLevel], None]
PREVIEW_TEXT = "Olá! Eu sou o Jarvis. É assim que eu vou falar com você."
NO_VOICE = "A voz não está disponível: as respostas são só escritas."


class VoiceRecorder(Protocol):
    """Push-to-talk recording (``Recorder``). Both calls block: run them in a thread."""

    def start(self) -> None: ...

    def stop(self) -> Recording: ...


@dataclass
class Components:
    """Everything the assistant needs. Voice input and output are optional:
    without them it still answers typed questions in text."""

    llm: ChatModel
    recorder: VoiceRecorder | None = None
    stt: SpeechToText | None = None
    speaker: VoiceOutput | None = None
    model: str | None = None
    input_device: str | None = None
    output_device: str | None = None
    stt_model: str | None = None
    voices: VoiceSetup | None = None  # voice choice and catalog, with the speaker
    warnings: tuple[str, ...] = ()
    close: Callable[[], Awaitable[None]] | None = None

    @property
    def voice_input(self) -> bool:
        return self.recorder is not None and self.stt is not None

    def ready_event(self) -> ReadyEvent:
        return ReadyEvent(
            voice_input=self.voice_input,
            voice_output=self.speaker is not None,
            model=self.model,
            input_device=self.input_device if self.voice_input else None,
            output_device=self.output_device if self.speaker is not None else None,
            stt_model=self.stt_model if self.voice_input else None,
            warnings=self.warnings,
        )


# Builds the components; receives the callback for microphone levels.
Loader = Callable[[LevelListener], Awaitable[Components]]


@dataclass
class _Outcome:
    answer: str = ""  # the complete, clean answer (from ChatCompleted)
    shown: str = ""  # what clients received so far as deltas
    stats: ChatStats | None = None


class Assistant:
    def __init__(
        self,
        bus: EventBus,
        loader: Loader,
        *,
        max_record_seconds: float = DEFAULT_MAX_RECORD_SECONDS,
        conversation: Conversation | None = None,
    ) -> None:
        if max_record_seconds <= 0:
            raise ValueError("max_record_seconds must be positive")
        self._bus = bus
        self._loader = loader
        self._max_record_seconds = max_record_seconds
        self._conversation = conversation or Conversation()
        self._lock = asyncio.Lock()
        self._state = AssistantState.LOADING
        self._components: Components | None = None
        self._voices: VoiceSwitcher | None = None
        self._unavailable: ErrorEvent | None = None
        self._load_task: asyncio.Task[None] | None = None
        self._turn: asyncio.Task[None] | None = None
        self._auto_stop: asyncio.Task[None] | None = None
        self._listening = False
        self._loop: asyncio.AbstractEventLoop | None = None

    # ----------------------------------------------------------------- lifecycle

    @property
    def state(self) -> AssistantState:
        return self._state

    def start(self) -> None:
        """Start loading in the background. Call from the event loop."""
        if self._load_task is not None:
            raise RuntimeError("already started")
        self._loop = asyncio.get_running_loop()
        self._load_task = asyncio.create_task(self._load(), name="assistant-load")

    async def wait_loaded(self) -> None:
        if self._load_task is not None:
            await asyncio.wait({self._load_task})

    def disable(self, message: str) -> None:
        """Mark the assistant as unavailable without loading anything."""
        self._unavailable = ErrorEvent(code=ErrorCode.NOT_READY, message=message)
        self._set_state(AssistantState.UNAVAILABLE)
        self._bus.publish(self._unavailable)

    async def aclose(self) -> None:
        """Stop everything and release the components (server shutdown)."""
        if self._load_task is not None and not self._load_task.done():
            self._load_task.cancel()
            await asyncio.wait({self._load_task})
        async with self._lock:
            await self._discard_recording()
            await self._interrupt_turn()
        voices, self._voices = self._voices, None
        if voices is not None:
            await voices.aclose()
        components, self._components = self._components, None
        if components is not None and components.close is not None:
            try:
                await components.close()
            except Exception:
                logger.exception("closing the assistant components failed")

    def snapshot(self) -> list[Event]:
        """What a newly connected client needs to show the current situation."""
        events: list[Event] = [StateEvent(state=self._state)]
        if self._components is not None:
            events.append(self._components.ready_event())
        if self._voices is not None:
            events.append(self._voices.event())
        if self._unavailable is not None:
            events.append(self._unavailable)
        return events

    async def _load(self) -> None:
        try:
            components = await self._loader(self._publish_level)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            event = error_event(exc)
            message = f"Não foi possível iniciar o Jarvis: {event.message}"
            self._unavailable = ErrorEvent(code=event.code, message=message)
            self._set_state(AssistantState.UNAVAILABLE)
            self._bus.publish(self._unavailable)
            return
        self._components = components
        self._bus.publish(components.ready_event())
        if components.voices is not None and components.speaker is not None:
            self._voices = VoiceSwitcher(components.voices, components.speaker, self._bus.publish)
            self._bus.publish(self._voices.event())
        self._set_state(AssistantState.IDLE)
        logger.info(
            "assistant ready",
            extra={
                "voice_input": components.voice_input,
                "voice_output": components.speaker is not None,
                "warnings": len(components.warnings),
            },
        )

    # ------------------------------------------------------------------ commands

    async def handle(self, command: AssistantCommand) -> None:
        """Apply one command. Failures become error events; this never raises."""
        async with self._lock:
            try:
                await self._dispatch(command)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._bus.publish(error_event(exc))

    async def _dispatch(self, command: AssistantCommand) -> None:
        if isinstance(command, ClearCommand):
            await self._discard_recording()
            await self._interrupt_turn()
            self._conversation.clear()
            self._bus.publish(ClearedEvent())
            self._settle()
            return
        if isinstance(command, CancelCommand):
            await self._discard_recording()
            await self._interrupt_turn()
            self._settle()
            return

        components = self._ready_components()
        if components is None:
            return
        if isinstance(command, StartListeningCommand):
            await self._start_listening(components)
        elif isinstance(command, StopListeningCommand):
            await self._stop_listening(components)
        elif isinstance(command, AskCommand):
            await self._ask(components, command.text)
        elif isinstance(command, SetVoiceCommand):
            if (voices := self._voice_switcher()) is not None:
                voices.request(command.voice)
        elif isinstance(command, SetSpeechCommand):
            if (voices := self._voice_switcher()) is not None:
                await voices.set_speech(command.speed, command.pause_seconds)
        elif isinstance(command, PreviewVoiceCommand):
            await self._preview(components)

    def _voice_switcher(self) -> VoiceSwitcher | None:
        if self._voices is None:
            self._bus.publish(ErrorEvent(code=ErrorCode.NOT_READY, message=NO_VOICE))
        return self._voices

    def _ready_components(self) -> Components | None:
        if self._components is not None:
            return self._components
        if self._state is AssistantState.LOADING:
            message = "O Jarvis ainda está carregando. Aguarde alguns segundos."
        else:
            message = "O Jarvis não está disponível. Veja a mensagem de erro anterior."
        self._bus.publish(ErrorEvent(code=ErrorCode.NOT_READY, message=message))
        return None

    async def _start_listening(self, components: Components) -> None:
        if self._listening:
            return
        recorder = components.recorder
        if recorder is None or components.stt is None:
            self._bus.publish(
                ErrorEvent(
                    code=ErrorCode.NOT_READY,
                    message="O microfone ou o reconhecimento de fala não está disponível.",
                )
            )
            return
        await self._interrupt_turn()  # barge-in: talking over Jarvis stops the answer
        self._listening = True  # before starting: the first levels arrive during start()
        try:
            await asyncio.to_thread(recorder.start)
        except BaseException as exc:
            self._listening = False
            if not isinstance(exc, AudioError):
                raise
            self._bus.publish(error_event(exc))
            self._set_state(AssistantState.IDLE)
            return
        self._set_state(AssistantState.LISTENING)
        self._auto_stop = asyncio.create_task(self._stop_after_limit(), name="assistant-autostop")

    async def _stop_after_limit(self) -> None:
        await asyncio.sleep(self._max_record_seconds)
        await self.handle(StopListeningCommand(type="stop_listening"))

    async def _stop_listening(self, components: Components) -> None:
        recording = await self._finish_recording(components)
        if recording is not None and components.stt is not None:
            self._begin_turn(self._voice_turn(components, components.stt, recording))

    async def _ask(self, components: Components, text: str) -> None:
        question = text.strip()
        if not question:
            self._bus.publish(ErrorEvent(code=ErrorCode.INVALID, message="Pergunta vazia."))
            return
        await self._discard_recording()
        await self._interrupt_turn()
        self._begin_turn(self._answer(components, question, "text"))

    async def _preview(self, components: Components) -> None:
        speaker = components.speaker
        if speaker is None:
            self._bus.publish(ErrorEvent(code=ErrorCode.NOT_READY, message=NO_VOICE))
            return
        await self._discard_recording()
        await self._interrupt_turn()
        self._begin_turn(self._speak_sample(speaker))

    # ------------------------------------------------------------ recording/turns

    async def _finish_recording(self, components: Components) -> Recording | None:
        """Stop the microphone. None if it was not recording or failed."""
        if not self._listening or components.recorder is None:
            return None
        self._listening = False
        auto_stop, self._auto_stop = self._auto_stop, None
        if auto_stop is not None and auto_stop is not asyncio.current_task():
            auto_stop.cancel()
        try:
            return await asyncio.to_thread(components.recorder.stop)
        except AudioError as exc:
            self._bus.publish(error_event(exc))
            self._set_state(AssistantState.IDLE)
            return None

    async def _discard_recording(self) -> None:
        if self._components is not None:
            await self._finish_recording(self._components)

    async def _interrupt_turn(self) -> None:
        turn, self._turn = self._turn, None
        if turn is None or turn.done():
            return
        if self._components is not None and self._components.speaker is not None:
            self._components.speaker.stop()  # silence at once, before the task unwinds
        turn.cancel()
        await asyncio.wait({turn})

    def _begin_turn(self, work: Coroutine[Any, Any, None]) -> None:
        self._turn = asyncio.create_task(self._run_turn(work), name="assistant-turn")

    async def _run_turn(self, work: Coroutine[Any, Any, None]) -> None:
        try:
            await work
        except asyncio.CancelledError:
            raise  # whoever interrupted the turn decides the next state
        except Exception as exc:
            self._bus.publish(error_event(exc))
        self._set_state(AssistantState.IDLE)

    async def _voice_turn(
        self, components: Components, stt: SpeechToText, recording: Recording
    ) -> None:
        self._set_state(AssistantState.TRANSCRIBING)
        if recording.level.peak_dbfs <= SILENCE_PEAK_DBFS:
            self._no_speech(
                "Não captei nenhum som. Verifique se o microfone está ligado e sem mudo."
            )
            return
        if recording.duration_seconds < MIN_SPEECH_SECONDS:
            self._no_speech("A gravação foi curta demais. Fale e depois pare a gravação.")
            return
        transcript = await asyncio.to_thread(stt.transcribe, recording.samples)
        question = transcript.text.strip()
        if not question:
            self._no_speech("Não entendi o que foi dito. Pode repetir?")
            return
        await self._answer(components, question, "voice")

    async def _speak_sample(self, speaker: VoiceOutput) -> None:
        """Not part of the conversation: nothing is asked, answered or remembered."""
        self._set_state(AssistantState.SPEAKING)

        async def sample() -> AsyncIterator[str]:
            yield PREVIEW_TEXT

        await speaker.speak_stream(sample())

    def _no_speech(self, message: str) -> None:
        self._bus.publish(ErrorEvent(code=ErrorCode.NO_SPEECH, message=message))

    async def _answer(
        self, components: Components, question: str, source: Literal["voice", "text"]
    ) -> None:
        self._bus.publish(QuestionEvent(text=question, source=source))
        self._set_state(AssistantState.THINKING)
        started = time.perf_counter()
        outcome = _Outcome()
        messages = self._conversation.messages_for(question)
        speech: SpeechResult | None = None
        try:
            async with contextlib.aclosing(
                self._answer_pieces(components.llm, messages, outcome)
            ) as pieces:
                if components.speaker is None:
                    async for _piece in pieces:
                        pass
                else:
                    speech = await components.speaker.speak_stream(pieces)
        except asyncio.CancelledError:
            self._publish_interrupted(outcome)
            raise
        if speech is not None and speech.interrupted:
            self._publish_interrupted(outcome)
            return
        if outcome.answer:
            self._conversation.record(question, outcome.answer)
        stats = outcome.stats
        self._bus.publish(
            AnswerEvent(
                text=outcome.answer,
                first_word_seconds=_round(stats.first_token_seconds if stats else None),
                tokens_per_second=_round(stats.tokens_per_second if stats else None, 1),
                first_audio_seconds=_round(speech.first_audio_seconds if speech else None),
                total_seconds=_round(time.perf_counter() - started),
            )
        )

    async def _answer_pieces(
        self, llm: ChatModel, messages: list[ChatMessage], outcome: _Outcome
    ) -> AsyncGenerator[str]:
        """Publish the answer as it streams and hand the same text on to the voice."""
        async with contextlib.aclosing(llm.stream_chat(messages)) as stream:
            async for event in stream:
                if isinstance(event, TextDelta):
                    if not outcome.shown:
                        self._set_state(AssistantState.SPEAKING)
                    outcome.shown += event.text
                    self._bus.publish(AnswerDeltaEvent(text=event.text))
                    yield event.text
                elif isinstance(event, ThinkingDelta):
                    continue  # reasoning is neither shown nor spoken
                else:
                    outcome.answer, outcome.stats = event.answer, event.stats

    def _publish_interrupted(self, outcome: _Outcome) -> None:
        """Close an answer that was cut short. It is not part of the conversation."""
        if outcome.shown:
            self._bus.publish(AnswerEvent(text=outcome.shown, interrupted=True))

    # ------------------------------------------------------------------- helpers

    def _settle(self) -> None:
        """After cancel/clear: idle if loaded, otherwise keep loading/unavailable."""
        if self._components is not None:
            self._set_state(AssistantState.IDLE)

    def _set_state(self, state: AssistantState) -> None:
        if state is self._state:
            return
        self._state = state
        logger.debug("assistant state", extra={"state": state.value})
        self._bus.publish(StateEvent(state=state))

    def _publish_level(self, level: AudioLevel) -> None:
        # Audio thread: hand the level to the event loop, never block here.
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        event = LevelEvent(rms_dbfs=round(level.rms_dbfs, 1), peak_dbfs=round(level.peak_dbfs, 1))
        with contextlib.suppress(RuntimeError):  # the loop closed in between
            loop.call_soon_threadsafe(self._publish_level_on_loop, event)

    def _publish_level_on_loop(self, event: LevelEvent) -> None:
        if self._listening:  # levels still queued after stopping are stale
            self._bus.publish(event)


def _round(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)
