"""Ollama chat provider (local). Uses the native streaming API over HTTP.

Docs: https://github.com/ollama/ollama/blob/main/docs/api.md (``/api/chat``,
``/api/tags``). Message contents are never logged.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import AsyncGenerator, Iterator, Sequence
from contextlib import contextmanager
from types import TracebackType
from typing import Any

import httpx

from app.services.ai.base import (
    AiResponseError,
    AiUnavailableError,
    ChatCompleted,
    ChatEvent,
    ChatMessage,
    ChatStats,
    ModelNotFoundError,
    TextDelta,
    ThinkingDelta,
)
from app.services.ai.reasoning import ReasoningFilter

logger = logging.getLogger(__name__)

_UNAVAILABLE = "Ollama não está respondendo. Abra o aplicativo Ollama ou rode 'ollama serve'."
_NANOSECONDS = 1e9


@contextmanager
def _network_errors() -> Iterator[None]:
    """Translate httpx network failures into user-facing ``AiUnavailableError``."""
    try:
        yield
    except httpx.TimeoutException as exc:
        raise AiUnavailableError(
            "O Ollama demorou demais para responder. Veja se a memória da GPU está cheia "
            "(ollama ps) ou tente um modelo menor."
        ) from exc
    except httpx.TransportError as exc:
        raise AiUnavailableError(_UNAVAILABLE) from exc


def same_model(requested: str, installed: str) -> bool:
    """Ollama treats ``qwen3`` and ``qwen3:latest`` as the same model."""

    def normalize(name: str) -> str:
        return name if ":" in name else f"{name}:latest"

    return normalize(requested) == normalize(installed)


def _error_message(body: bytes) -> str:
    try:
        data = json.loads(body)
    except ValueError:
        return body.decode("utf-8", "replace")[:200]
    return str(data.get("error", data))[:200] if isinstance(data, dict) else str(data)[:200]


class OllamaChat:
    """``ChatModel`` backed by a local Ollama server. Use as an async context manager."""

    def __init__(
        self,
        base_url: str,
        model: str | None = None,
        *,
        temperature: float = 0.6,
        keep_alive: str = "10m",
        think: bool = False,
        timeout_seconds: float = 120.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._configured_model = model
        self._resolved_model: str | None = None
        self._temperature = temperature
        self._keep_alive = keep_alive
        self._think = think
        # Models seen writing reasoning before a lone "</think>": their next
        # answers start in reasoning mode, so the reasoning is never taken as answer.
        self._reasons_unprompted: set[str] = set()
        self._owns_client = client is None
        # The read timeout is the longest wait between two chunks: loading a model
        # into VRAM before the first token can take a while.
        self._client = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout_seconds, connect=5.0),
        )

    async def __aenter__(self) -> OllamaChat:
        return self

    async def __aexit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc: BaseException | None,
        _tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def list_models(self) -> list[str]:
        try:
            with _network_errors():
                response = await self._client.get("/api/tags")
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPStatusError, ValueError) as exc:
            raise AiResponseError(f"Resposta inválida do Ollama: {exc}") from exc
        models = data.get("models", []) if isinstance(data, dict) else []
        return sorted(str(m["name"]) for m in models if isinstance(m, dict) and "name" in m)

    async def resolve_model(self) -> str:
        """The configured model if installed, otherwise the first installed model."""
        if self._resolved_model is not None:
            return self._resolved_model
        installed = await self.list_models()
        if not installed:
            raise ModelNotFoundError(
                "Nenhum modelo instalado no Ollama. Baixe um, por exemplo: ollama pull gemma3:4b"
            )
        if self._configured_model is None:
            chosen = installed[0]
            logger.info(
                "no LLM model configured; using the first installed", extra={"model": chosen}
            )
        else:
            match = next((m for m in installed if same_model(self._configured_model, m)), None)
            if match is None:
                raise ModelNotFoundError(
                    f"O modelo '{self._configured_model}' não está instalado. "
                    f"Instalados: {', '.join(installed)}. "
                    f"Instale com: ollama pull {self._configured_model}"
                )
            chosen = match
        self._resolved_model = chosen
        return chosen

    async def warm_up(self) -> float:
        """Load the model into (V)RAM. Ollama loads it when ``messages`` is empty."""
        model = await self.resolve_model()
        started = time.perf_counter()
        with _network_errors():
            response = await self._client.post(
                "/api/chat",
                json={"model": model, "messages": [], "keep_alive": self._keep_alive},
            )
        if response.status_code == httpx.codes.NOT_FOUND:
            raise ModelNotFoundError(f"Modelo '{model}' não encontrado.")
        if response.status_code != httpx.codes.OK:
            raise AiResponseError(
                f"O Ollama não conseguiu carregar '{model}': {_error_message(response.content)}"
            )
        elapsed = time.perf_counter() - started
        logger.info("chat model loaded", extra={"model": model, "load_s": round(elapsed, 3)})
        return elapsed

    async def stream_chat(self, messages: Sequence[ChatMessage]) -> AsyncGenerator[ChatEvent]:
        if not messages:
            raise ValueError("at least one message is required")
        model = await self.resolve_model()
        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
            "keep_alive": self._keep_alive,
            "options": {"temperature": self._temperature},
            "think": self._think,
        }
        try:
            async for event in self._stream(payload, model):
                yield event
        except _ThinkingUnsupportedError:
            # Older Ollama versions or models without a thinking mode reject the field.
            payload.pop("think")
            async for event in self._stream(payload, model):
                yield event

    async def _stream(self, payload: dict[str, Any], model: str) -> AsyncGenerator[ChatEvent]:
        started = time.perf_counter()
        first_token: float | None = None
        thought = False
        reasoning = ReasoningFilter(starts_in_reasoning=model in self._reasons_unprompted)
        with _network_errors():
            async with self._client.stream("POST", "/api/chat", json=payload) as response:
                if response.status_code != httpx.codes.OK:
                    message = _error_message(await response.aread())
                    if response.status_code == httpx.codes.NOT_FOUND:
                        raise ModelNotFoundError(f"Modelo '{model}' não encontrado: {message}")
                    if "think" in payload and "think" in message.lower():
                        raise _ThinkingUnsupportedError(message)
                    raise AiResponseError(f"Ollama recusou o pedido: {message}")

                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        data = json.loads(line)
                    except ValueError as exc:
                        raise AiResponseError("Resposta malformada do Ollama.") from exc
                    if not isinstance(data, dict):
                        raise AiResponseError("Resposta malformada do Ollama.")
                    if "error" in data:
                        raise AiResponseError(f"Erro do Ollama: {str(data['error'])[:200]}")

                    message_part = data.get("message")
                    if not isinstance(message_part, dict):
                        message_part = {}
                    # Reasoning arrives in its own field; without this the console
                    # would sit silent while a reasoning model thinks.
                    deltas: list[TextDelta | ThinkingDelta] = []
                    thinking = message_part.get("thinking")
                    if thinking:
                        deltas.append(ThinkingDelta(str(thinking)))
                    content = message_part.get("content")
                    if content:
                        deltas.extend(reasoning.feed(str(content)))
                    if data.get("done"):
                        deltas.extend(reasoning.finish())

                    for delta in deltas:
                        if isinstance(delta, ThinkingDelta):
                            thought = True
                        elif first_token is None:
                            first_token = time.perf_counter() - started
                        yield delta

                    if data.get("done"):
                        if reasoning.found_unopened_block:
                            self._reasons_unprompted.add(model)
                            # Reported to the caller in the stats; info only, to avoid
                            # a second message on the console.
                            logger.info(
                                "model wrote reasoning in its answer", extra={"model": model}
                            )
                        stats = ChatStats(
                            model=model,
                            first_token_seconds=first_token,
                            total_seconds=time.perf_counter() - started,
                            prompt_tokens=_optional_int(data.get("prompt_eval_count")),
                            completion_tokens=_optional_int(data.get("eval_count")),
                            load_seconds=_seconds(data.get("load_duration")),
                            prompt_seconds=_seconds(data.get("prompt_eval_duration")),
                            generation_seconds=_seconds(data.get("eval_duration")),
                            thought=thought,
                            reasoning_in_answer=reasoning.found_unopened_block,
                        )
                        logger.info(
                            "chat completed",
                            extra={
                                "model": model,
                                "first_token_s": _rounded(stats.first_token_seconds),
                                "total_s": round(stats.total_seconds, 3),
                                "completion_tokens": stats.completion_tokens,
                                "load_s": _rounded(stats.load_seconds),
                                "prompt_s": _rounded(stats.prompt_seconds),
                                "prompt_tokens": stats.prompt_tokens,
                                "thought": thought,
                            },
                        )
                        yield ChatCompleted(stats, reasoning.answer)
                        return
        raise AiResponseError("A resposta do Ollama terminou incompleta.")


class _ThinkingUnsupportedError(Exception):
    """Internal: retry the request without the ``think`` field."""


def _optional_int(value: object) -> int | None:
    return value if isinstance(value, int) else None


def _seconds(nanoseconds: object) -> float | None:
    if isinstance(nanoseconds, int) and nanoseconds > 0:
        return nanoseconds / _NANOSECONDS
    return None


def _rounded(value: float | None) -> float | None:
    return round(value, 3) if value is not None else None
