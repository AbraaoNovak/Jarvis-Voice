"""Language models: provider contract, Ollama provider, prompts and conversation context."""

from app.core.config import Settings
from app.services.ai.base import (
    AiError,
    AiResponseError,
    AiUnavailableError,
    ChatCompleted,
    ChatEvent,
    ChatMessage,
    ChatModel,
    ChatStats,
    ModelNotFoundError,
    TextDelta,
    ThinkingDelta,
)
from app.services.ai.conversation import Conversation
from app.services.ai.ollama import OllamaChat
from app.services.ai.prompts import build_context_note, build_system_prompt


def ollama_from_settings(settings: Settings, model: str | None = None) -> OllamaChat:
    """Create the Ollama provider from application settings (``model`` overrides)."""
    return OllamaChat(
        str(settings.ollama_base_url),
        model or settings.llm_model,
        temperature=settings.llm_temperature,
        keep_alive=settings.llm_keep_alive,
        think=settings.llm_think,
        timeout_seconds=settings.llm_timeout_seconds,
    )


__all__ = [
    "AiError",
    "AiResponseError",
    "AiUnavailableError",
    "ChatCompleted",
    "ChatEvent",
    "ChatMessage",
    "ChatModel",
    "ChatStats",
    "Conversation",
    "ModelNotFoundError",
    "OllamaChat",
    "TextDelta",
    "ThinkingDelta",
    "build_context_note",
    "build_system_prompt",
    "ollama_from_settings",
]
