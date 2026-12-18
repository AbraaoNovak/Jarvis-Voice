from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from app.api import assistant as assistant_api
from app.core.config import Settings
from app.main import create_app
from tests.fakes.assistant import ANSWER, Kit

APP_ORIGIN = "http://127.0.0.1:8765"


@pytest.fixture
def kit() -> Kit:
    return Kit()


@pytest.fixture
def live(kit: Kit) -> Iterator[TestClient]:
    """An app whose assistant loads the fake components at startup."""
    settings = Settings(environment="test", assistant_autoload=True)
    with TestClient(create_app(settings, assistant_loader=kit.load)) as client:
        yield client


def token(client: TestClient) -> str:
    response = client.get("/api/session")
    assert response.status_code == 200
    return str(response.json()["token"])


def receive_until(ws: WebSocketTestSession, kind: str, limit: int = 50) -> list[dict[str, Any]]:
    seen: list[dict[str, Any]] = []
    for _ in range(limit):
        message = ws.receive_json()
        seen.append(message)
        if message["type"] == kind:
            return seen
    raise AssertionError(f"no {kind!r} event in {seen}")


def connect(client: TestClient, **headers: str) -> WebSocketTestSession:
    return client.websocket_connect("/api/ws", headers=dict(headers))


def close_code(ws: WebSocketTestSession) -> int:
    with pytest.raises(WebSocketDisconnect) as closed:
        for _ in range(50):
            ws.receive_json()
    return closed.value.code


# ---------------------------------------------------------------- session token


def test_session_token_is_random_and_not_cached(client: TestClient) -> None:
    response = client.get("/api/session")
    assert response.headers["cache-control"] == "no-store"
    assert len(response.json()["token"]) >= 40
    other = TestClient(create_app(Settings(environment="test")))
    assert token(other) != token(client)


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example"},
        {"Origin": "http://localhost:9999"},
        {"Sec-Fetch-Site": "cross-site"},
    ],
)
def test_session_token_is_refused_to_other_sites(
    client: TestClient, headers: dict[str, str]
) -> None:
    response = client.get("/api/session", headers=headers)
    assert response.status_code == 403
    assert "token" not in response.text


def test_session_token_for_own_interface(client: TestClient) -> None:
    response = client.get("/api/session", headers={"Origin": APP_ORIGIN})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers  # no CORS at all


def test_development_server_of_the_interface_is_allowed() -> None:
    with TestClient(create_app(Settings(environment="development"))) as client:
        response = client.get("/api/session", headers={"Origin": "http://localhost:5173"})
        assert response.status_code == 200


# ---------------------------------------------------------------- host header


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8765", "127.0.0.1.evil.example"])
def test_foreign_host_is_rejected(client: TestClient, host: str) -> None:
    response = client.get("/api/health", headers={"Host": host})
    assert response.status_code == 400
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost", "[::1]:8765"])
def test_own_hosts_are_accepted(host: str) -> None:
    settings = Settings(environment="test", allowed_hosts=["127.0.0.1", "localhost", "::1"])
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/health", headers={"Host": host}).status_code == 200


def test_websocket_with_foreign_host_is_rejected(live: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect), connect(live, Host="evil.example"):
        pass


# ---------------------------------------------------------------- websocket access


def test_websocket_from_another_site_is_rejected(live: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect), connect(live, Origin="https://evil.example"):
        pass


@pytest.mark.parametrize(
    "first_message",
    [
        {"type": "hello", "token": "wrong"},
        {"type": "ask", "text": "Oi"},
        {"type": "hello"},
    ],
)
def test_websocket_requires_the_session_token(
    live: TestClient, first_message: dict[str, str]
) -> None:
    with connect(live, Origin=APP_ORIGIN) as ws:
        ws.send_json(first_message)
        assert close_code(ws) == assistant_api.POLICY_VIOLATION


def test_websocket_without_hello_is_closed(
    live: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(assistant_api, "HELLO_TIMEOUT_SECONDS", 0.05)
    with connect(live) as ws:
        assert close_code(ws) == assistant_api.POLICY_VIOLATION


def test_websocket_rejects_binary_hello(live: TestClient) -> None:
    with connect(live) as ws:
        ws.send_bytes(json.dumps({"type": "hello", "token": token(live)}).encode())
        assert close_code(ws) == assistant_api.POLICY_VIOLATION


def test_websocket_connection_limit(live: TestClient) -> None:
    live.app.state.connection_gate.limit = 1  # type: ignore[attr-defined]
    with connect(live) as first:
        first.send_json({"type": "hello", "token": token(live)})
        first.receive_json()
        with connect(live) as second:
            assert close_code(second) == assistant_api.TRY_AGAIN_LATER
    with connect(live) as again:  # the slot was released
        again.send_json({"type": "hello", "token": token(live)})
        assert again.receive_json()["type"] == "state"


# ---------------------------------------------------------------- conversation


def hello(client: TestClient, ws: WebSocketTestSession) -> None:
    ws.send_json({"type": "hello", "token": token(client)})
    receive_until(ws, "voice_settings")  # the end of the snapshot (state, ready, voice)


def test_question_and_answer_over_the_websocket(live: TestClient, kit: Kit) -> None:
    with connect(live, Origin=APP_ORIGIN) as ws:
        hello(live, ws)
        ws.send_json({"type": "ask", "text": "Que horas são?"})
        events = receive_until(ws, "answer")
    kinds = [event["type"] for event in events]
    assert kinds[0] == "question" and "answer_delta" in kinds
    assert {"type": "state", "state": "thinking"} in events
    assert events[-1]["text"] == ANSWER
    assert kit.speaker is not None and kit.speaker.spoken


def test_voice_switch_over_the_websocket(live: TestClient, kit: Kit) -> None:
    with connect(live) as ws:
        hello(live, ws)
        ws.send_json({"type": "set_voice", "voice": "pt_BR-faber-medium"})
        seen = receive_until(ws, "voice_settings")
        while seen[-1]["pending"] is not None:
            seen = receive_until(ws, "voice_settings")
    assert seen[-1]["voice"] == "pt_BR-faber-medium"
    assert kit.library.saved[-1].voice == "pt_BR-faber-medium"


def test_voice_commands_over_the_websocket(live: TestClient) -> None:
    with connect(live) as ws:
        hello(live, ws)
        ws.send_json({"type": "start_listening"})
        receive_until(ws, "level")
        ws.send_json({"type": "stop_listening"})
        events = receive_until(ws, "answer")
    assert {"type": "question", "text": "Que horas são?", "source": "voice"} in events


@pytest.mark.parametrize(
    "message",
    [
        "not json",
        '{"type": "format_disk"}',
        '{"type": "ask", "text": ""}',
        '{"type": "ask", "text": 42}',
        '{"type": "cancel", "extra": true}',
        '{"type": "hello", "token": "again"}',
        '{"type": "set_voice", "voice": ""}',
        '{"type": "set_speech", "speed": 5, "pause_seconds": 0.2}',
        '{"type": "set_speech", "speed": 1.0, "pause_seconds": "0.2"}',
        '{"type": "set_speech", "speed": true, "pause_seconds": 0.2}',
    ],
)
def test_invalid_commands_get_an_error_without_echo(live: TestClient, message: str) -> None:
    with connect(live) as ws:
        hello(live, ws)
        ws.send_text(message)
        error = receive_until(ws, "error")[-1]
    assert error == {"type": "error", "code": "invalid", "message": "Comando inválido."}


def test_too_many_invalid_commands_close_the_connection(live: TestClient) -> None:
    with connect(live) as ws:
        hello(live, ws)
        for _ in range(assistant_api.MAX_INVALID_MESSAGES + 1):
            ws.send_text("{}")
        assert close_code(ws) == assistant_api.POLICY_VIOLATION


def test_oversized_message_closes_the_connection(live: TestClient) -> None:
    with connect(live) as ws:
        hello(live, ws)
        ws.send_text(json.dumps({"type": "ask", "text": "a" * 10_000}))
        assert close_code(ws) == assistant_api.MESSAGE_TOO_BIG


def test_question_too_long_is_invalid(live: TestClient) -> None:
    with connect(live) as ws:
        hello(live, ws)
        ws.send_json({"type": "ask", "text": "a" * 2001})
        assert receive_until(ws, "error")[-1]["code"] == "invalid"


def test_new_client_sees_the_current_state(live: TestClient) -> None:
    with connect(live) as ws:
        ws.send_json({"type": "hello", "token": token(live)})
        first = ws.receive_json()
        ready = ws.receive_json()
    assert first == {"type": "state", "state": "idle"}
    assert ready["type"] == "ready" and ready["voice_input"] and ready["model"] == "fake:1b"


def test_without_autoload_the_client_is_told_why(client: TestClient) -> None:
    with connect(client) as ws:
        ws.send_json({"type": "hello", "token": token(client)})
        assert ws.receive_json() == {"type": "state", "state": "unavailable"}
        error = ws.receive_json()
    assert error["code"] == "not_ready" and "JARVIS_ASSISTANT_AUTOLOAD" in error["message"]


def test_shutdown_releases_the_components(kit: Kit) -> None:
    settings = Settings(environment="test", assistant_autoload=True)
    client = TestClient(create_app(settings, assistant_loader=kit.load))
    with client, connect(client) as ws:
        hello(client, ws)
    assert kit.closed
