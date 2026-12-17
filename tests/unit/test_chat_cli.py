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
)


class FakeLlm:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.seen: list[list[ChatMessage]] = []

    async def list_models(self) -> list[str]:
        return ["fake:1b"]

    async def stream_chat(self, messages: Sequence[ChatMessage]) -> AsyncIterator[ChatEvent]:
        self.seen.append(list(messages))
        if self.fail:
            raise AiUnavailableError("Ollama não está respondendo.")
        yield TextDelta("Olá, ")
        yield TextDelta("Abraão!")
        yield ChatCompleted(ChatStats("fake:1b", 0.25, 1.25, 10, 20))


def test_ask_streams_answer_and_records_turn(capsys: pytest.CaptureFixture[str]) -> None:
    llm, conversation = FakeLlm(), Conversation(system_prompt=lambda: "S")
    assert asyncio.run(chat.ask(llm, conversation, "Oi"))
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
    conversation = Conversation(system_prompt=lambda: "S")
    assert not asyncio.run(chat.ask(FakeLlm(fail=True), conversation, "Oi"))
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
