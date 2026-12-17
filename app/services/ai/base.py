"""Chat model contract shared by local and (future, optional) cloud providers."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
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
    first_token_seconds: float | None  # None when nothing was generated
    total_seconds: float
    prompt_tokens: int | None
    completion_tokens: int | None

    @property
    def tokens_per_second(self) -> float | None:
        if not self.completion_tokens or self.first_token_seconds is None:
            return None
        generating = self.total_seconds - self.first_token_seconds
        return self.completion_tokens / generating if generating > 0 else None


@dataclass(frozen=True)
class TextDelta:
    """A piece of the answer, in order."""

    text: str


@dataclass(frozen=True)
class ChatCompleted:
    """Always the last event of a successful stream."""

    stats: ChatStats


ChatEvent = TextDelta | ChatCompleted


class ChatModel(Protocol):
    async def list_models(self) -> list[str]: ...

    def stream_chat(self, messages: Sequence[ChatMessage]) -> AsyncIterator[ChatEvent]:
        """Stream the answer. Raises ``AiError`` subclasses on failure."""
        ...
