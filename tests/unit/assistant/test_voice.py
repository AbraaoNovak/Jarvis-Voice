"""Changing voice, pace and pause through the assistant's commands."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from app.services.assistant import (
    AskCommand,
    Assistant,
    AssistantState,
    ErrorCode,
    ErrorEvent,
    Event,
    EventBus,
    PreviewVoiceCommand,
    SetSpeechCommand,
    SetVoiceCommand,
    StateEvent,
    VoiceSettingsEvent,
)
from app.services.assistant.orchestrator import PREVIEW_TEXT
from app.services.assistant.voice import NOT_SAVED, UNKNOWN_VOICE
from app.services.tts import VoiceChoice
from tests.fakes.assistant import CADU, FABER, FakeLibrary, Kit, drain, wait_for

Scenario = Callable[[Assistant, Kit], Awaitable[None]]


def run(kit: Kit, scenario: Scenario) -> list[Event]:
    collected: list[Event] = []

    async def main() -> None:
        bus = EventBus()
        assistant = Assistant(bus, kit.load)
        with bus.subscribe() as subscription:
            assistant.start()
            await assistant.wait_loaded()
            try:
                await scenario(assistant, kit)
            finally:
                await assistant.aclose()
            collected.extend(drain(subscription))

    asyncio.run(main())
    return collected


def set_voice(voice: str) -> SetVoiceCommand:
    return SetVoiceCommand(type="set_voice", voice=voice)


def settings(events: list[Event]) -> list[VoiceSettingsEvent]:
    return [event for event in events if isinstance(event, VoiceSettingsEvent)]


def errors(events: list[Event]) -> list[ErrorEvent]:
    return [event for event in events if isinstance(event, ErrorEvent)]


async def switched(assistant: Assistant, voice: str) -> None:
    def done() -> bool:
        current = assistant.snapshot()[-1]
        return isinstance(current, VoiceSettingsEvent) and (current.voice, current.pending) == (
            voice,
            None,
        )

    await wait_for(done)


def test_ready_assistant_publishes_and_snapshots_the_voice_settings() -> None:
    async def scenario(assistant: Assistant, kit: Kit) -> None:
        last = assistant.snapshot()[-1]
        assert isinstance(last, VoiceSettingsEvent)
        assert (last.voice, last.pending, last.speed, last.pause_seconds) == (CADU, None, 1.0, 0.2)
        assert [(v.id, v.installed) for v in last.voices] == [(CADU, True), (FABER, False)]

    events = run(Kit(), scenario)
    assert len(settings(events)) == 1


def test_switch_downloads_saves_and_applies_from_the_next_answer() -> None:
    async def scenario(assistant: Assistant, kit: Kit) -> None:
        await assistant.handle(set_voice(FABER))
        await switched(assistant, FABER)
        await assistant.handle(AskCommand(type="ask", text="Oi"))
        await wait_for(lambda: assistant.state is AssistantState.IDLE and bool(kit.speaker.spoken))  # type: ignore[union-attr]

    kit = Kit()
    events = run(kit, scenario)
    assert kit.library.loads == [FABER]
    assert kit.speaker is not None and kit.speaker.voices_used == [FABER]
    assert kit.library.saved == [VoiceChoice(FABER, 1.0, 0.2)]
    published = settings(events)
    assert published[1].pending == FABER  # loading is visible
    final = published[-1]
    assert final.voice == FABER and final.pending is None
    assert {v.id: v.installed for v in final.voices}[FABER]  # the catalog was refreshed


def test_answers_keep_the_old_voice_while_the_new_one_loads() -> None:
    kit = Kit()
    kit.library.gate.clear()

    async def scenario(assistant: Assistant, kit: Kit) -> None:
        await assistant.handle(set_voice(FABER))
        await assistant.handle(AskCommand(type="ask", text="Oi"))
        await wait_for(lambda: assistant.state is AssistantState.IDLE and bool(kit.speaker.spoken))  # type: ignore[union-attr]
        kit.library.gate.set()
        await switched(assistant, FABER)

    run(kit, scenario)
    assert kit.speaker is not None and kit.speaker.voices_used == [CADU]
    assert kit.speaker.voice == FABER


def test_failed_switch_keeps_the_current_voice() -> None:
    async def scenario(assistant: Assistant, kit: Kit) -> None:
        await assistant.handle(set_voice(FABER))
        await wait_for(lambda: kit.library.loads == [FABER])
        await switched(assistant, CADU)

    kit = Kit()
    kit.library.broken.add(FABER)
    events = run(kit, scenario)
    assert [e.code for e in errors(events)] == [ErrorCode.TTS]
    assert errors(events)[0].message.startswith("Não foi possível trocar de voz: ")
    assert kit.speaker is not None and kit.speaker.voice == CADU
    assert kit.library.saved == [] and settings(events)[-1].voice == CADU


def test_only_the_newest_request_counts() -> None:
    kit = Kit()
    kit.library.gate.clear()

    async def scenario(assistant: Assistant, kit: Kit) -> None:
        await assistant.handle(set_voice(FABER))
        await wait_for(lambda: kit.library.loads == [FABER])
        await assistant.handle(set_voice(CADU))  # changed their mind while it loads
        kit.library.gate.set()
        await switched(assistant, CADU)

    events = run(kit, scenario)
    assert kit.speaker is not None and kit.speaker.voice == CADU
    assert kit.library.loads == [FABER] and kit.library.saved == []
    assert settings(events)[-1].pending is None


def test_unknown_voice_is_refused_without_loading() -> None:
    async def scenario(assistant: Assistant, kit: Kit) -> None:
        await assistant.handle(set_voice("pt_BR-qualquer-medium"))

    kit = Kit()
    events = run(kit, scenario)
    assert [(e.code, e.message) for e in errors(events)] == [(ErrorCode.INVALID, UNKNOWN_VOICE)]
    assert kit.library.loads == []


def test_choosing_the_current_voice_only_confirms_it() -> None:
    async def scenario(assistant: Assistant, kit: Kit) -> None:
        await assistant.handle(set_voice(CADU))

    kit = Kit()
    events = run(kit, scenario)
    assert kit.library.loads == [] and len(settings(events)) == 2 and not errors(events)


def test_pace_and_pause_apply_at_once_and_are_saved() -> None:
    async def scenario(assistant: Assistant, kit: Kit) -> None:
        await assistant.handle(SetSpeechCommand(type="set_speech", speed=1.25, pause_seconds=0.5))

    kit = Kit()
    events = run(kit, scenario)
    assert kit.speaker is not None and kit.speaker.style == (1.25, 0.5)
    assert kit.library.saved == [VoiceChoice(CADU, 1.25, 0.5)]
    assert (settings(events)[-1].speed, settings(events)[-1].pause_seconds) == (1.25, 0.5)


def test_failing_to_save_only_warns() -> None:
    async def scenario(assistant: Assistant, kit: Kit) -> None:
        await assistant.handle(SetSpeechCommand(type="set_speech", speed=0.9, pause_seconds=0.0))

    kit = Kit()
    kit.library.fail_save = True
    events = run(kit, scenario)
    assert kit.speaker is not None and kit.speaker.style == (0.9, 0.0)
    assert [(e.code, e.message) for e in errors(events)] == [(ErrorCode.INTERNAL, NOT_SAVED)]


def test_preview_speaks_a_sample_outside_the_conversation() -> None:
    async def scenario(assistant: Assistant, kit: Kit) -> None:
        await assistant.handle(PreviewVoiceCommand(type="preview_voice"))
        await wait_for(lambda: assistant.state is AssistantState.IDLE and bool(kit.speaker.spoken))  # type: ignore[union-attr]

    kit = Kit()
    events = run(kit, scenario)
    assert kit.speaker is not None and kit.speaker.spoken == [PREVIEW_TEXT]
    assert kit.llm.calls == []  # the model is not asked anything
    assert [e.state for e in events if isinstance(e, StateEvent)][-2:] == [
        AssistantState.SPEAKING,
        AssistantState.IDLE,
    ]
    assert not [e for e in events if e.type in {"question", "answer"}]


def test_without_voice_output_voice_commands_are_refused() -> None:
    async def scenario(assistant: Assistant, kit: Kit) -> None:
        assert not isinstance(assistant.snapshot()[-1], VoiceSettingsEvent)
        await assistant.handle(set_voice(FABER))
        await assistant.handle(SetSpeechCommand(type="set_speech", speed=1.0, pause_seconds=0.2))
        await assistant.handle(PreviewVoiceCommand(type="preview_voice"))

    events = run(Kit(speaker=None), scenario)
    assert [e.code for e in errors(events)] == [ErrorCode.NOT_READY] * 3


def test_closing_during_a_load_does_not_hang() -> None:
    kit = Kit(library=FakeLibrary())
    kit.library.gate.clear()

    async def scenario(assistant: Assistant, kit: Kit) -> None:
        await assistant.handle(set_voice(FABER))
        await wait_for(lambda: kit.library.loads == [FABER])
        asyncio.get_running_loop().call_later(0.05, kit.library.gate.set)  # thread finishes

    run(kit, scenario)
    assert kit.speaker is not None and kit.speaker.voice == CADU  # never applied
