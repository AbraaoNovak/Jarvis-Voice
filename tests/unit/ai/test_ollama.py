"""OllamaChat against a mocked HTTP server that speaks Ollama's streaming protocol."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.services.ai import (
    AiResponseError,
    AiUnavailableError,
    ChatCompleted,
    ChatEvent,
    ChatMessage,
    ModelNotFoundError,
    OllamaChat,
    TextDelta,
)
from app.services.ai.ollama import same_model

Handler = Callable[[httpx.Request], httpx.Response]
QUESTION = [ChatMessage("system", "seja breve"), ChatMessage("user", "Olá?")]


def ndjson(*objects: dict[str, Any]) -> bytes:
    return b"".join(json.dumps(o).encode() + b"\n" for o in objects)


def stream_lines(*pieces: str, final: dict[str, Any] | None = None) -> bytes:
    chunks = [{"message": {"role": "assistant", "content": p}, "done": False} for p in pieces]
    done = {
        "message": {"role": "assistant", "content": ""},
        "done": True,
        "eval_count": 12,
        "prompt_eval_count": 40,
    }
    return ndjson(*chunks, final if final is not None else done)


class FakeOllama:
    """Routes /api/tags and /api/chat; records chat request bodies."""

    def __init__(self, models: list[str], chat: Handler | None = None) -> None:
        self.models = models
        self.chat = chat or (
            lambda _r: httpx.Response(200, content=stream_lines("Olá", ", tudo bem?"))
        )
        self.requests: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": m} for m in self.models]})
        self.requests.append(json.loads(request.content))
        return self.chat(request)


def make(server: Handler, model: str | None = None, **kwargs: Any) -> OllamaChat:
    client = httpx.AsyncClient(base_url="http://ollama.test", transport=httpx.MockTransport(server))
    return OllamaChat("http://ollama.test", model, client=client, **kwargs)


def collect(llm: OllamaChat, messages: list[ChatMessage] = QUESTION) -> list[ChatEvent]:
    async def run() -> list[ChatEvent]:
        return [event async for event in llm.stream_chat(messages)]

    return asyncio.run(run())


# --- model resolution ---------------------------------------------------------


def test_uses_first_installed_model_when_not_configured() -> None:
    llm = make(FakeOllama(["qwen3:4b", "llama3.2:3b"]))
    assert asyncio.run(llm.resolve_model()) == "llama3.2:3b"


def test_configured_model_matches_latest_tag() -> None:
    llm = make(FakeOllama(["qwen3:latest"]), model="qwen3")
    assert asyncio.run(llm.resolve_model()) == "qwen3:latest"


def test_missing_configured_model_explains_how_to_install() -> None:
    llm = make(FakeOllama(["llama3.2:3b"]), model="qwen3:4b")
    with pytest.raises(ModelNotFoundError, match="ollama pull qwen3:4b"):
        asyncio.run(llm.resolve_model())


def test_no_models_installed() -> None:
    with pytest.raises(ModelNotFoundError, match="Nenhum modelo"):
        asyncio.run(make(FakeOllama([])).resolve_model())


@pytest.mark.parametrize(
    ("requested", "installed", "expected"),
    [("qwen3", "qwen3:latest", True), ("qwen3:4b", "qwen3:4b", True), ("qwen3", "qwen3:4b", False)],
)
def test_same_model(requested: str, installed: str, expected: bool) -> None:
    assert same_model(requested, installed) is expected


# --- streaming ----------------------------------------------------------------


def test_streams_text_then_completion_stats() -> None:
    server = FakeOllama(["qwen3:4b"])
    events = collect(make(server, temperature=0.3, keep_alive="1h"))

    assert [e.text for e in events if isinstance(e, TextDelta)] == ["Olá", ", tudo bem?"]
    assert isinstance(events[-1], ChatCompleted)
    stats = events[-1].stats
    assert (stats.model, stats.completion_tokens, stats.prompt_tokens) == ("qwen3:4b", 12, 40)
    assert stats.first_token_seconds is not None

    body = server.requests[0]
    assert body["model"] == "qwen3:4b"
    assert body["stream"] is True
    assert body["think"] is False
    assert body["keep_alive"] == "1h"
    assert body["options"] == {"temperature": 0.3}
    assert body["messages"] == [
        {"role": "system", "content": "seja breve"},
        {"role": "user", "content": "Olá?"},
    ]


def test_retries_without_think_when_unsupported() -> None:
    def chat(request: httpx.Request) -> httpx.Response:
        if "think" in json.loads(request.content):
            return httpx.Response(400, json={"error": '"llama2" does not support thinking'})
        return httpx.Response(200, content=stream_lines("Oi"))

    server = FakeOllama(["llama2:latest"], chat)
    events = collect(make(server, think=True))
    assert [e.text for e in events if isinstance(e, TextDelta)] == ["Oi"]
    assert len(server.requests) == 2 and "think" not in server.requests[1]


def test_http_404_is_model_not_found() -> None:
    server = FakeOllama(["qwen3:4b"], lambda _r: httpx.Response(404, json={"error": "not found"}))
    with pytest.raises(ModelNotFoundError):
        collect(make(server))


def test_other_http_errors_are_response_errors() -> None:
    server = FakeOllama(
        ["qwen3:4b"], lambda _r: httpx.Response(500, json={"error": "out of memory"})
    )
    with pytest.raises(AiResponseError, match="out of memory"):
        collect(make(server))


def test_error_inside_stream() -> None:
    body = stream_lines("Olá", final={"error": "model runner crashed"})
    with pytest.raises(AiResponseError, match="crashed"):
        collect(make(FakeOllama(["qwen3:4b"], lambda _r: httpx.Response(200, content=body))))


@pytest.mark.parametrize(
    "body",
    [
        b'{"message": {"content": "Ol',
        ndjson({"message": {"content": "Olá"}, "done": False}),
        b"[1, 2]\n",
    ],
)
def test_truncated_or_malformed_stream(body: bytes) -> None:
    with pytest.raises(AiResponseError):
        collect(make(FakeOllama(["qwen3:4b"], lambda _r: httpx.Response(200, content=body))))


def test_blank_lines_are_ignored() -> None:
    body = b"\n" + stream_lines("Oi") + b"\n\n"
    events = collect(make(FakeOllama(["qwen3:4b"], lambda _r: httpx.Response(200, content=body))))
    assert isinstance(events[-1], ChatCompleted)


def test_server_down_is_unavailable() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(AiUnavailableError, match="ollama serve"):
        collect(make(refuse))


def test_timeout_is_unavailable() -> None:
    def slow(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b"}]})
        raise httpx.ReadTimeout("no data", request=request)

    with pytest.raises(AiUnavailableError, match="demorou"):
        collect(make(slow))


def test_empty_conversation_is_rejected() -> None:
    with pytest.raises(ValueError):
        collect(make(FakeOllama(["qwen3:4b"])), [])


def test_context_manager_closes_owned_client() -> None:
    async def run() -> bool:
        async with OllamaChat("http://127.0.0.1:1") as llm:
            client = llm._client
        return client.is_closed

    assert asyncio.run(run())
