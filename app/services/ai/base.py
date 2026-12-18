"""Chat model contract shared by local and (future, optional) cloud providers."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

Role = Literal["system", "user", "assistant"]


class AiError(Exception):
    """Base class for language model failures. Messages are user-facing."""


class AiUnavailableError(AiError):
    """The model server cannot be reached or did not answer in time."""


class ModelNotFoundError(AiError):
    """The requested model is not installed, or no model is installed at all."""


class AiResponseError(AiError):
    """The server answered with an error or a malformed response."""


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str


@dataclass(frozen=True)
class ChatStats:
    model: str
    first_token_seconds: float | None  # until the first answer word; None if nothing was said
    total_seconds: float
    prompt_tokens: int | None
    completion_tokens: int | None  # includes reasoning tokens, when the model reasoned
    load_seconds: float | None = None  # server-reported time loading the model into memory
    prompt_seconds: float | None = None  # server-reported time reading the prompt
    generation_seconds: float | None = None  # server-reported time generating tokens
    thought: bool = False  # the model reasoned before answering
    # Reasoning reached the caller as answer text before it could be recognized
    # (reasoning-only model, first answer). Later answers of the model are filtered.
    reasoning_in_answer: bool = False

    @property
    def tokens_per_second(self) -> float | None:
        if not self.completion_tokens:
            return None
        if self.generation_seconds:
            return self.completion_tokens / self.generation_seconds
        if self.first_token_seconds is None:
            return None
        generating = self.total_seconds - self.first_token_seconds
        return self.completion_tokens / generating if generating > 0 else None


@dataclass(frozen=True)
class TextDelta:
    """A piece of the answer, in order."""

    text: str


@dataclass(frozen=True)
class ThinkingDelta:
    """A piece of the model's reasoning. Not part of the answer: never spoken or stored."""

    text: str


@dataclass(frozen=True)
class ChatCompleted:
    """Always the last event of a successful stream."""

    stats: ChatStats
    # The answer without any reasoning. Differs from the joined TextDeltas only when
    # reasoning reached them before it could be recognized (``reasoning_in_answer``).
    answer: str


ChatEvent = TextDelta | ThinkingDelta | ChatCompleted


class ChatModel(Protocol):
    async def list_models(self) -> list[str]: ...

    async def warm_up(self) -> float:
        """Load the model into memory so the first answer is fast. Returns seconds taken."""
        ...

    def stream_chat(self, messages: Sequence[ChatMessage]) -> AsyncGenerator[ChatEvent]:
        """Stream the answer. Raises ``AiError`` subclasses on failure."""
        ...
