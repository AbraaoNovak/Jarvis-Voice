"""Short-term conversation context (in memory only; persistence arrives in M2)."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable

from app.services.ai.base import ChatMessage
from app.services.ai.prompts import build_system_prompt

DEFAULT_MAX_TURNS = 8  # user + assistant pairs kept as context
DEFAULT_MAX_CHARACTERS = 12_000  # rough budget that keeps small models' context safe


class Conversation:
    """Rolling window of recent turns, always led by fresh system instructions."""

    def __init__(
        self,
        *,
        max_turns: int = DEFAULT_MAX_TURNS,
        max_characters: int = DEFAULT_MAX_CHARACTERS,
        system_prompt: Callable[[], str] = build_system_prompt,
    ) -> None:
        if max_turns < 1 or max_characters < 1:
            raise ValueError("limits must be positive")
        self._turns: deque[tuple[ChatMessage, ChatMessage]] = deque(maxlen=max_turns)
        self._max_characters = max_characters
        self._system_prompt = system_prompt

    def __len__(self) -> int:
        return len(self._turns)

    def messages_for(self, user_text: str) -> list[ChatMessage]:
        """System prompt, the most recent turns that fit the budget, and the new question."""
        question = ChatMessage("user", user_text)
        budget = self._max_characters - len(user_text)
        history: list[ChatMessage] = []
        for user, assistant in reversed(self._turns):
            cost = len(user.content) + len(assistant.content)
            if cost > budget:
                break
            budget -= cost
            history[:0] = [user, assistant]
        return [ChatMessage("system", self._system_prompt()), *history, question]

    def record(self, user_text: str, assistant_text: str) -> None:
        """Store a completed exchange. Interrupted or failed answers should not be stored."""
        self._turns.append(
            (ChatMessage("user", user_text), ChatMessage("assistant", assistant_text))
        )

    def clear(self) -> None:
        self._turns.clear()
