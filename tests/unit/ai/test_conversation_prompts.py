from __future__ import annotations

from datetime import datetime

import pytest

from app.services.ai import Conversation, build_system_prompt
from app.services.ai.base import ChatStats
from app.services.ai.prompts import format_now


def fixed_prompt() -> str:
    return "INSTRUÇÕES"


def test_new_conversation_has_system_prompt_and_question() -> None:
    messages = Conversation(system_prompt=fixed_prompt).messages_for("Oi")
    assert [(m.role, m.content) for m in messages] == [("system", "INSTRUÇÕES"), ("user", "Oi")]


def test_history_is_kept_in_order() -> None:
    conversation = Conversation(system_prompt=fixed_prompt)
    conversation.record("Meu nome é Ana", "Prazer, Ana!")
    conversation.record("Qual meu nome?", "Ana.")
    roles = [m.role for m in conversation.messages_for("E agora?")]
    assert roles == ["system", "user", "assistant", "user", "assistant", "user"]
    assert conversation.messages_for("x")[1].content == "Meu nome é Ana"


def test_only_the_most_recent_turns_are_kept() -> None:
    conversation = Conversation(max_turns=2, system_prompt=fixed_prompt)
    for index in range(5):
        conversation.record(f"pergunta {index}", f"resposta {index}")
    contents = [m.content for m in conversation.messages_for("nova")]
    assert contents == [
        "INSTRUÇÕES",
        "pergunta 3",
        "resposta 3",
        "pergunta 4",
        "resposta 4",
        "nova",
    ]


def test_character_budget_drops_oldest_turns_first() -> None:
    conversation = Conversation(max_characters=60, system_prompt=fixed_prompt)
    conversation.record("a" * 30, "b" * 10)  # 40 characters: too old to fit
    conversation.record("c" * 10, "d" * 10)  # 20 characters: fits
    contents = [m.content for m in conversation.messages_for("e" * 20)]
    assert contents == ["INSTRUÇÕES", "c" * 10, "d" * 10, "e" * 20]


def test_clear() -> None:
    conversation = Conversation(system_prompt=fixed_prompt)
    conversation.record("a", "b")
    conversation.clear()
    assert len(conversation) == 0


def test_invalid_limits() -> None:
    with pytest.raises(ValueError):
        Conversation(max_turns=0)


def test_format_now_in_portuguese() -> None:
    assert format_now(datetime(2026, 12, 17, 9, 5)) == "quinta-feira, 17 de dezembro de 2026, 09:05"


def test_system_prompt_includes_rules_and_date() -> None:
    prompt = build_system_prompt(datetime(2026, 3, 1, 20, 0))
    assert "português do Brasil" in prompt
    assert "Nunca invente" in prompt
    assert "domingo, 1 de março de 2026, 20:00" in prompt


def test_tokens_per_second() -> None:
    stats = ChatStats(
        "m", first_token_seconds=0.5, total_seconds=2.5, prompt_tokens=10, completion_tokens=40
    )
    assert stats.tokens_per_second == pytest.approx(20.0)
    assert ChatStats("m", None, 1.0, None, None).tokens_per_second is None
