from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

import pytest

from app.services.ai import AiUnavailableError
from app.services.assistant import (
    AnswerDeltaEvent,
    AnswerEvent,
    AskCommand,
    Assistant,
    AssistantState,
    CancelCommand,
    ClearCommand,
    ClearedEvent,
    ErrorCode,
    ErrorEvent,
    Event,
    EventBus,
    LevelEvent,
    QuestionEvent,
    ReadyEvent,
    StartListeningCommand,
    StateEvent,
    StopListeningCommand,
)
from app.services.audio import AudioLevel
from app.services.stt import SttError
from app.services.tts import Speaker
from tests.fakes.assistant import (
    ANSWER,
    FakeLlm,
    FakeRecorder,
    FakeStt,
    Kit,
    drain,
    recording,
    wait_for,
)
from tests.fakes.tts import DEVICE, FakePlayer, FakeTts

START = StartListeningCommand(type="start_listening")
STOP = StopListeningCommand(type="stop_listening")
CANCEL = CancelCommand(type="cancel")
CLEAR = ClearCommand(type="clear")


def ask(text: str = "Que horas são?") -> AskCommand:
    return AskCommand(type="ask", text=text)


Scenario = Callable[[Assistant, Callable[[], list[Event]]], Awaitable[None]]


def run(kit: Kit, scenario: Scenario, **options: float) -> list[Event]:
    """Start an assistant on ``kit``, run ``scenario`` and return every event published."""
    collected: list[Event] = []

    async def main() -> None:
        bus = EventBus()
        assistant = Assistant(bus, kit.load, **options)
        with bus.subscribe() as subscription:

            def events() -> list[Event]:
                collected.extend(drain(subscription))
                return collected

            assistant.start()
            await assistant.wait_loaded()
            try:
                await scenario(assistant, events)
            finally:
                await assistant.aclose()
            events()

    asyncio.run(main())
    return collected


def states(events: list[Event]) -> list[AssistantState]:
    return [event.state for event in events if isinstance(event, StateEvent)]


def errors(events: list[Event]) -> list[ErrorEvent]:
    return [event for event in events if isinstance(event, ErrorEvent)]


T = TypeVar("T")


def of_type(events: list[Event], kind: type[T]) -> list[T]:
    return [event for event in events if isinstance(event, kind)]


async def idle(assistant: Assistant) -> None:
    await wait_for(lambda: assistant.state is AssistantState.IDLE)


# ---------------------------------------------------------------- loading


def test_loading_publishes_ready_then_idle() -> None:
    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        snapshot = assistant.snapshot()
        assert snapshot[0] == StateEvent(state=AssistantState.IDLE)
        assert isinstance(snapshot[1], ReadyEvent)

    events = run(Kit(), scenario)
    ready = of_type(events, ReadyEvent)[0]
    assert ready.voice_input and ready.voice_output and ready.model == "fake:1b"
    assert states(events)[0] is AssistantState.IDLE


def test_failed_loading_makes_the_assistant_unavailable() -> None:
    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        assert assistant.state is AssistantState.UNAVAILABLE
        await assistant.handle(ask())
        assert errors(events())[-1].code is ErrorCode.NOT_READY
        assert any(isinstance(e, ErrorEvent) for e in assistant.snapshot())

    events = run(Kit(load_error=RuntimeError("C:\\Users\\segredo\\x")), scenario)
    first = errors(events)[0]
    assert first.code is ErrorCode.INTERNAL
    assert "segredo" not in first.message  # unexpected details stay in the log


def test_commands_while_loading_are_refused() -> None:
    async def main() -> list[Event]:
        release = asyncio.Event()
        kit = Kit()

        async def slow_load(on_level: object) -> object:
            await release.wait()
            return await kit.load(on_level)  # type: ignore[arg-type]

        bus = EventBus()
        assistant = Assistant(bus, slow_load)  # type: ignore[arg-type]
        with bus.subscribe() as subscription:
            assistant.start()
            await assistant.handle(START)
            assert assistant.state is AssistantState.LOADING
            release.set()
            await assistant.wait_loaded()
            await assistant.aclose()
            return drain(subscription)

    events = asyncio.run(main())
    assert errors(events)[0].code is ErrorCode.NOT_READY


# ---------------------------------------------------------------- answering


def test_typed_question_is_answered_spoken_and_remembered() -> None:
    kit = Kit()

    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(ask("  Que horas são?  "))
        await wait_for(lambda: bool(of_type(events(), AnswerEvent)))
        await idle(assistant)
        await assistant.handle(ask("E amanhã?"))
        await wait_for(lambda: len(of_type(events(), AnswerEvent)) == 2)

    events = run(kit, scenario)
    assert of_type(events, QuestionEvent)[0] == QuestionEvent(text="Que horas são?", source="text")
    assert [e.text for e in of_type(events, AnswerDeltaEvent)][:2] == ["São dez ", "horas."]
    answer = of_type(events, AnswerEvent)[0]
    assert answer.text == ANSWER
    assert answer.first_word_seconds == 0.2 and answer.first_audio_seconds == 0.3
    assert states(events)[1:4] == [
        AssistantState.THINKING,
        AssistantState.SPEAKING,
        AssistantState.IDLE,
    ]
    assert kit.speaker is not None and kit.speaker.spoken[:2] == ["São dez ", "horas."]
    # the second question carries the first exchange as context
    second = kit.llm.calls[1]
    assert [m.role for m in second] == ["system", "user", "assistant", "user"]
    assert second[2].content == ANSWER


def test_without_voice_output_answers_are_text_only() -> None:
    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(ask())
        await wait_for(lambda: bool(of_type(events(), AnswerEvent)))

    events = run(Kit(speaker=None), scenario)
    assert of_type(events, AnswerEvent)[0].first_audio_seconds is None
    assert of_type(events, ReadyEvent)[0].voice_output is False


def test_blank_question_is_invalid() -> None:
    kit = Kit()

    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(ask("   "))

    events = run(kit, scenario)
    assert errors(events)[0].code is ErrorCode.INVALID
    assert kit.llm.calls == []


def test_model_failure_is_reported_and_not_remembered() -> None:
    kit = Kit(llm=FakeLlm(error=AiUnavailableError("O Ollama não está rodando.")))

    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(ask())
        await wait_for(lambda: bool(errors(events())))
        await idle(assistant)

    events = run(kit, scenario)
    assert errors(events)[0] == ErrorEvent(code=ErrorCode.AI, message="O Ollama não está rodando.")
    assert not of_type(events, AnswerEvent)


# ---------------------------------------------------------------- voice


def test_voice_turn_listens_transcribes_and_answers() -> None:
    kit = Kit()

    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(START)
        assert assistant.state is AssistantState.LISTENING
        await assistant.handle(START)  # already listening: ignored
        await wait_for(lambda: bool(of_type(events(), LevelEvent)))
        await assistant.handle(STOP)
        await wait_for(lambda: bool(of_type(events(), AnswerEvent)))
        await idle(assistant)

    events = run(kit, scenario)
    assert kit.recorder is not None and kit.recorder.started == 1
    assert of_type(events, LevelEvent)[0] == LevelEvent(rms_dbfs=-30.0, peak_dbfs=-18.0)
    assert of_type(events, QuestionEvent)[0].source == "voice"
    assert states(events)[1:6] == [
        AssistantState.LISTENING,
        AssistantState.TRANSCRIBING,
        AssistantState.THINKING,
        AssistantState.SPEAKING,
        AssistantState.IDLE,
    ]


@pytest.mark.parametrize(
    ("kit", "message"),
    [
        (Kit(recorder=FakeRecorder(recording(peak_dbfs=-70.0))), "nenhum som"),
        (Kit(recorder=FakeRecorder(recording(seconds=0.1))), "curta demais"),
        (Kit(stt=FakeStt(text="  ")), "Não entendi"),
    ],
)
def test_unusable_recordings_do_not_reach_the_model(kit: Kit, message: str) -> None:
    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(START)
        await assistant.handle(STOP)
        await wait_for(lambda: bool(errors(events())))
        await idle(assistant)

    events = run(kit, scenario)
    error = errors(events)[0]
    assert error.code is ErrorCode.NO_SPEECH and message in error.message
    assert kit.llm.calls == []


def test_recording_stops_by_itself_at_the_limit() -> None:
    kit = Kit()

    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(START)
        await wait_for(lambda: bool(of_type(events(), AnswerEvent)))

    run(kit, scenario, max_record_seconds=0.05)
    assert kit.recorder is not None and kit.recorder.stopped == 1


def test_stop_without_listening_is_ignored() -> None:
    kit = Kit()

    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(STOP)

    events = run(kit, scenario)
    assert errors(events) == [] and kit.recorder is not None and kit.recorder.stopped == 0


def test_listening_needs_microphone_and_recognition() -> None:
    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(START)

    events = run(Kit(stt=None), scenario)
    assert errors(events)[0].code is ErrorCode.NOT_READY
    assert of_type(events, ReadyEvent)[0].voice_input is False


def test_busy_microphone_is_an_audio_error() -> None:
    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(START)

    events = run(Kit(recorder=FakeRecorder(fail_start=True)), scenario)
    assert errors(events)[0].code is ErrorCode.AUDIO
    assert AssistantState.LISTENING not in states(events)


def test_unexpected_failure_in_a_turn_is_generic_and_recovers() -> None:
    kit = Kit(stt=FakeStt(error=ValueError("private detail")))

    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(START)
        await assistant.handle(STOP)
        await wait_for(lambda: bool(errors(events())))
        await idle(assistant)
        await assistant.handle(ask())  # still works
        await wait_for(lambda: bool(of_type(events(), AnswerEvent)))

    events = run(kit, scenario)
    assert errors(events)[0].code is ErrorCode.INTERNAL
    assert "private detail" not in errors(events)[0].message


def test_recognition_failure_is_reported() -> None:
    kit = Kit(stt=FakeStt(error=SttError("Falha ao transcrever")))

    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(START)
        await assistant.handle(STOP)
        await wait_for(lambda: bool(errors(events())))

    assert errors(run(kit, scenario))[0].code is ErrorCode.STT


# ---------------------------------------------------------------- interruptions


def test_talking_over_jarvis_interrupts_the_answer() -> None:
    kit = Kit(llm=FakeLlm(hold=True))

    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(ask())
        await wait_for(lambda: assistant.state is AssistantState.SPEAKING)
        await assistant.handle(START)  # barge-in
        assert assistant.state is AssistantState.LISTENING
        await assistant.handle(CANCEL)

    events = run(kit, scenario)
    assert kit.speaker is not None and kit.speaker.stops == 1
    assert kit.llm.closed_streams == 1  # the model stopped generating
    assert of_type(events, AnswerEvent) == [AnswerEvent(text="São dez ", interrupted=True)]
    assert states(events)[-2:] == [AssistantState.LISTENING, AssistantState.IDLE]


def test_barge_in_silences_the_real_speaker() -> None:
    player = FakePlayer()
    player.hold = True  # each sentence "plays" until stopped
    speaker = Speaker(FakeTts(), player, DEVICE)  # type: ignore[arg-type]
    kit = Kit(speaker=None)

    async def load(on_level: object) -> object:
        components = await kit.load(on_level)  # type: ignore[arg-type]
        components.speaker = speaker
        return components

    async def main() -> list[Event]:
        bus = EventBus()
        assistant = Assistant(bus, load)  # type: ignore[arg-type]
        with bus.subscribe() as subscription:
            assistant.start()
            await assistant.wait_loaded()
            await assistant.handle(ask())
            await wait_for(lambda: player.played == 1)
            await assistant.handle(START)
            await assistant.aclose()
            return drain(subscription)

    events = asyncio.run(main())
    assert player.played == 1  # the rest of the answer was never spoken
    assert [a.interrupted for a in of_type(events, AnswerEvent)] == [True]


def test_new_question_replaces_the_current_answer() -> None:
    kit = Kit(llm=FakeLlm(hold=True))

    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(ask("Primeira"))
        await wait_for(lambda: assistant.state is AssistantState.SPEAKING)
        kit.llm.hold = False
        await assistant.handle(ask("Segunda"))
        await wait_for(lambda: len(of_type(events(), AnswerEvent)) == 2)

    events = run(kit, scenario)
    assert [q.text for q in of_type(events, QuestionEvent)] == ["Primeira", "Segunda"]
    assert [a.interrupted for a in of_type(events, AnswerEvent)] == [True, False]
    # the interrupted exchange was not remembered
    assert [m.role for m in kit.llm.calls[1]] == ["system", "user"]


def test_cancel_while_listening_discards_the_recording() -> None:
    kit = Kit()

    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(START)
        await assistant.handle(CANCEL)

    events = run(kit, scenario)
    assert kit.recorder is not None and kit.recorder.stopped == 1
    assert kit.stt is not None and kit.stt.calls == 0
    assert states(events)[-1] is AssistantState.IDLE


def test_clear_forgets_the_conversation() -> None:
    kit = Kit()

    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(ask())
        await wait_for(lambda: bool(of_type(events(), AnswerEvent)))
        await idle(assistant)
        await assistant.handle(CLEAR)
        await assistant.handle(ask())
        await wait_for(lambda: len(of_type(events(), AnswerEvent)) == 2)

    events = run(kit, scenario)
    assert of_type(events, ClearedEvent)
    assert [m.role for m in kit.llm.calls[1]] == ["system", "user"]


def test_close_stops_recording_and_releases_components() -> None:
    kit = Kit()

    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(START)

    run(kit, scenario)
    assert kit.closed
    assert kit.recorder is not None and kit.recorder.stopped == 1


def test_disabled_assistant_explains_why() -> None:
    bus = EventBus()
    assistant = Assistant(bus, Kit().load)
    assistant.disable("Carregamento automático desligado.")
    snapshot = assistant.snapshot()
    assert snapshot[0] == StateEvent(state=AssistantState.UNAVAILABLE)
    assert snapshot[-1] == ErrorEvent(
        code=ErrorCode.NOT_READY, message="Carregamento automático desligado."
    )


def test_levels_after_listening_stopped_are_dropped() -> None:
    kit = Kit()

    async def scenario(assistant: Assistant, events: Callable[[], list[Event]]) -> None:
        await assistant.handle(START)
        await assistant.handle(STOP)
        assert kit.recorder is not None and kit.recorder.on_level is not None
        kit.recorder.on_level(AudioLevel(-20.0, -10.0))  # late callback from the driver
        await wait_for(lambda: bool(of_type(events(), AnswerEvent)))

    events = run(kit, scenario)
    assert [e.rms_dbfs for e in of_type(events, LevelEvent)] == [-30.0]
