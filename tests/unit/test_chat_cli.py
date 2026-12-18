from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence

import pytest

from app.diagnostics import chat
from app.services.ai import (
    AiUnavailableError,
    ChatCompleted,
    ChatEvent,
    ChatMessage,
    ChatStats,
    Conversation,
    TextDelta,
    ThinkingDelta,
)
from app.services.audio import AudioStreamError
from app.services.tts import Speaker
from tests.fakes.tts import DEVICE, FakePlayer, FakeTts


class FakeLlm:
    def __init__(self, events: list[ChatEvent] | None = None, fail: bool = False) -> None:
        self.fail = fail
        self.events = events or [
            TextDelta("Olá, "),
            TextDelta("Abraão!"),
            ChatCompleted(ChatStats("fake:1b", 0.25, 1.25, 10, 20), "Olá, Abraão!"),
        ]
        self.seen: list[list[ChatMessage]] = []
        self.warmed_up = False

    async def __aenter__(self) -> FakeLlm:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    async def resolve_model(self) -> str:
        return "fake:1b"

    async def list_models(self) -> list[str]:
        return ["fake:1b"]

    async def warm_up(self) -> float:
        self.warmed_up = True
        return 2.0

    async def stream_chat(self, messages: Sequence[ChatMessage]) -> AsyncIterator[ChatEvent]:
        self.seen.append(list(messages))
        if self.fail:
            raise AiUnavailableError("Ollama não está respondendo.")
        for event in self.events:
            yield event


def test_ask_streams_answer_and_records_turn(capsys: pytest.CaptureFixture[str]) -> None:
    llm, conversation = FakeLlm(), Conversation(system_prompt=lambda: "S", context_note=None)
    assert asyncio.run(chat.ChatSession(llm, conversation).ask("Oi"))
    output = capsys.readouterr().out
    assert "Jarvis: Olá, Abraão!" in output
    assert "primeira palavra em 0.25 s" in output
    assert "20.0 tokens/s" in output
    assert [m.content for m in conversation.messages_for("de novo")] == [
        "S",
        "Oi",
        "Olá, Abraão!",
        "de novo",
    ]


def test_failed_answer_is_not_recorded(capsys: pytest.CaptureFixture[str]) -> None:
    conversation = Conversation(system_prompt=lambda: "S", context_note=None)
    assert not asyncio.run(chat.ChatSession(FakeLlm(fail=True), conversation).ask("Oi"))
    assert len(conversation) == 0
    assert "não está respondendo" in capsys.readouterr().err


def test_format_stats_without_tokens() -> None:
    assert chat.format_stats(ChatStats("m", None, 0.5, None, None)) == "[total 0.50 s]"
    assert chat.format_stats(None) == ""


@pytest.mark.parametrize("name", ["../etc", "-x", "a b", "modelo;rm"])
def test_invalid_model_argument_is_rejected(name: str) -> None:
    with pytest.raises(SystemExit) as exit_info:
        chat.main(["--model", name, "--once", "oi"])
    assert exit_info.value.code == 2


def thinking_events(thought: bool = True) -> list[ChatEvent]:
    return [
        ThinkingDelta("Okay, the user "),
        ThinkingDelta("asks..."),
        TextDelta("Sou o Jarvis."),
        ChatCompleted(ChatStats("fake:1b", 9.0, 10.0, 10, 200, thought=thought), "Sou o Jarvis."),
    ]


def test_reasoning_is_marked_not_printed(capsys: pytest.CaptureFixture[str]) -> None:
    conversation = Conversation(system_prompt=lambda: "S", context_note=None)
    assert asyncio.run(chat.ChatSession(FakeLlm(thinking_events()), conversation).ask("Oi"))
    captured = capsys.readouterr()
    assert "Jarvis: (pensando…) Sou o Jarvis." in captured.out
    assert "Okay" not in captured.out
    assert "raciocina antes de responder" in captured.err
    assert conversation.messages_for("x")[2].content == "Sou o Jarvis."


def test_no_reasoning_warning_when_thinking_was_requested(
    capsys: pytest.CaptureFixture[str],
) -> None:
    conversation = Conversation(system_prompt=lambda: "S", context_note=None)
    asyncio.run(chat.ChatSession(FakeLlm(thinking_events()), conversation, True).ask("Oi"))
    assert capsys.readouterr().err == ""


def test_empty_answer_is_reported_and_not_recorded(capsys: pytest.CaptureFixture[str]) -> None:
    conversation = Conversation(system_prompt=lambda: "S", context_note=None)
    events: list[ChatEvent] = [ChatCompleted(ChatStats("fake:1b", None, 1.0, 5, 0), "")]
    assert not asyncio.run(chat.ChatSession(FakeLlm(events), conversation).ask("Oi"))
    assert "(sem resposta)" in capsys.readouterr().out
    assert len(conversation) == 0


def test_once_warms_up_then_answers(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    llm = FakeLlm()
    monkeypatch.setattr(chat, "ollama_from_settings", lambda _settings, _model: llm)
    assert chat.main(["--once", "Quem é você?"]) == 0
    assert llm.warmed_up
    output = capsys.readouterr().out
    assert "Modelo: fake:1b. Carregando na memória… pronto em 2.0 s." in output
    assert "Jarvis: Olá, Abraão!" in output


def test_format_stats_shows_slow_model_load() -> None:
    stats = ChatStats("m", 5.0, 6.0, 420, None, load_seconds=4.5, prompt_seconds=0.25)
    assert chat.format_stats(stats) == (
        "[primeira palavra em 5.00 s · carga do modelo 4.5 s · "
        "leitura do pedido 0.25 s, 420 tokens · total 6.00 s]"
    )


def test_leaked_reasoning_stays_out_of_the_history(capsys: pytest.CaptureFixture[str]) -> None:
    events: list[ChatEvent] = [
        TextDelta("Okay, the user asks..."),
        TextDelta("Sou o Jarvis."),
        ChatCompleted(
            ChatStats("fake:1b", 0.1, 1.0, 5, 30, thought=True, reasoning_in_answer=True),
            "Sou o Jarvis.",
        ),
    ]
    conversation = Conversation(system_prompt=lambda: "S", context_note=None)
    assert asyncio.run(chat.ChatSession(FakeLlm(events), conversation).ask("Oi"))
    assert [m.content for m in conversation.messages_for("x")][2] == "Sou o Jarvis."
    assert "Resposta, sem o raciocínio: Sou o Jarvis." in capsys.readouterr().out


def test_reasoning_hint_is_shown_once_per_session(capsys: pytest.CaptureFixture[str]) -> None:
    session = chat.ChatSession(FakeLlm(thinking_events()))
    asyncio.run(session.ask("Oi"))
    asyncio.run(session.ask("Oi de novo"))
    assert capsys.readouterr().err.count("raciocina antes de responder") == 1


def test_speak_mode_prints_and_speaks_the_same_answer(
    capsys: pytest.CaptureFixture[str],
) -> None:
    tts, player = FakeTts(), FakePlayer()
    events: list[ChatEvent] = [
        ThinkingDelta("hmm"),
        TextDelta("Olá, Abraão! "),
        TextDelta("Tudo bem?"),
        ChatCompleted(ChatStats("fake:1b", 0.2, 1.0, 5, 10), "Olá, Abraão! Tudo bem?"),
    ]
    speaker = Speaker(tts, player, DEVICE)  # type: ignore[arg-type]
    session = chat.ChatSession(FakeLlm(events), speaker=speaker)
    assert asyncio.run(session.ask("Oi"))
    assert tts.texts == ["Olá, Abraão!", "Tudo bem?"]  # reasoning is never spoken
    output = capsys.readouterr().out
    assert "Jarvis: (pensando…) Olá, Abraão! Tudo bem?" in output
    assert "[voz: primeira fala em" in output


def test_voice_failure_is_reported_and_turn_not_recorded(
    capsys: pytest.CaptureFixture[str],
) -> None:
    speaker = Speaker(FakeTts(fail_on="Olá"), FakePlayer(), DEVICE)  # type: ignore[arg-type]
    session = chat.ChatSession(FakeLlm(), speaker=speaker)
    assert not asyncio.run(session.ask("Oi"))
    assert len(session.conversation) == 0
    assert "voz quebrada" in capsys.readouterr().err


def test_audio_failure_is_a_message_not_a_crash(capsys: pytest.CaptureFixture[str]) -> None:
    class BrokenPlayer(FakePlayer):
        def play(self, *args: object, **kwargs: object) -> bool:
            raise AudioStreamError("Falha no dispositivo de áudio: Unanticipated host error")

    speaker = Speaker(FakeTts(), BrokenPlayer(), DEVICE)  # type: ignore[arg-type]
    session = chat.ChatSession(FakeLlm(), speaker=speaker)
    assert not asyncio.run(session.ask("Oi"))
    assert len(session.conversation) == 0
    err = capsys.readouterr().err
    assert "Erro de áudio" in err and "jarvis-mic-test" in err
    # the session keeps working for the next question
    session.speaker = Speaker(FakeTts(), FakePlayer(), DEVICE)  # type: ignore[arg-type]
    assert asyncio.run(session.ask("Oi de novo"))
