"""The assistant's real-time channel: ``GET /api/session`` and the ``/api/ws`` WebSocket.

Who may talk to Jarvis (the server only listens on this computer, but any web
page open in the browser can try to reach it):

1. Host header: checked by ``HostValidationMiddleware`` (DNS rebinding).
2. Origin header: a browser always sends it with a WebSocket; only Jarvis's own
   interface is accepted. Programs on this computer send none and go on to step 3.
3. Session token: random for each server start, returned by ``GET /api/session``
   (which other sites cannot read: there is no CORS) and required in the first
   message, compared in constant time.

Then every message is size-limited and validated, and the number of
connections is capped.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
from dataclasses import dataclass

from fastapi import APIRouter, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ValidationError
from starlette.websockets import WebSocketState

from app.core.config import Settings
from app.services.assistant import (
    CLIENT_MESSAGE,
    Assistant,
    ErrorCode,
    ErrorEvent,
    EventBus,
    HelloCommand,
    Subscription,
)

router = APIRouter(tags=["assistant"])
logger = logging.getLogger(__name__)

MAX_CONNECTIONS = 4
MAX_MESSAGE_CHARACTERS = 8_192  # the longest valid command is a 2000-character question
MAX_INVALID_MESSAGES = 10
HELLO_TIMEOUT_SECONDS = 5.0

# WebSocket close codes (RFC 6455 / IANA registry).
POLICY_VIOLATION = 1008
MESSAGE_TOO_BIG = 1009
TRY_AGAIN_LATER = 1013


@dataclass
class ConnectionGate:
    """Counts open WebSockets. Only touched from the event loop, so no lock is needed."""

    limit: int = MAX_CONNECTIONS
    open: int = 0

    def enter(self) -> bool:
        if self.open >= self.limit:
            return False
        self.open += 1
        return True

    def leave(self) -> None:
        self.open = max(0, self.open - 1)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def origin_allowed(origin: str | None, settings: Settings) -> bool:
    """No Origin: a program on this computer (it still needs the token)."""
    return origin is None or origin.rstrip("/") in settings.websocket_origins


class SessionResponse(BaseModel):
    token: str


@router.get("/session", response_model=SessionResponse)
def session(request: Request, response: Response) -> SessionResponse:
    """The token for the WebSocket. Other sites cannot read it (no CORS), and requests
    that announce themselves as cross-site or come from an unknown origin are refused."""
    settings: Settings = request.app.state.settings
    cross_site = request.headers.get("sec-fetch-site") == "cross-site"
    if cross_site or not origin_allowed(request.headers.get("origin"), settings):
        raise HTTPException(status_code=403, detail="Origem não permitida.")
    response.headers["Cache-Control"] = "no-store"
    return SessionResponse(token=request.app.state.session_token)


class _ClientClosedError(Exception):
    pass


async def _receive_text(websocket: WebSocket) -> str | None:
    """Next text message; None for a binary one (not part of the protocol)."""
    message = await websocket.receive()
    if message["type"] == "websocket.disconnect":
        raise _ClientClosedError
    text = message.get("text")
    return text if isinstance(text, str) else None


async def _close(websocket: WebSocket, code: int, reason: str = "") -> None:
    if websocket.application_state is WebSocketState.CONNECTED:
        with contextlib.suppress(Exception):  # the client may already be gone
            await websocket.close(code=code, reason=reason)


async def _authenticate(websocket: WebSocket, token: str) -> bool:
    try:
        text = await asyncio.wait_for(_receive_text(websocket), HELLO_TIMEOUT_SECONDS)
    except TimeoutError:
        await _close(websocket, POLICY_VIOLATION, "hello expected")
        return False
    if text is not None and len(text) <= MAX_MESSAGE_CHARACTERS:
        try:
            hello = CLIENT_MESSAGE.validate_json(text)
        except ValidationError:
            hello = None
        if isinstance(hello, HelloCommand) and secrets.compare_digest(
            hello.token.encode(), token.encode()
        ):
            return True
    logger.warning("WebSocket rejected: missing or wrong session token")
    await _close(websocket, POLICY_VIOLATION, "authentication failed")
    return False


async def _send_events(websocket: WebSocket, subscription: Subscription) -> None:
    while True:
        event = await subscription.get()
        await websocket.send_text(event.model_dump_json())
        if subscription.lagging:
            await _close(websocket, TRY_AGAIN_LATER, "client too slow; reconnect")
            return


async def _receive_commands(
    websocket: WebSocket, assistant: Assistant, subscription: Subscription
) -> None:
    invalid = 0
    while True:
        text = await _receive_text(websocket)
        if text is not None and len(text) > MAX_MESSAGE_CHARACTERS:
            await _close(websocket, MESSAGE_TOO_BIG, "message too big")
            return
        try:
            command = CLIENT_MESSAGE.validate_json(text) if text is not None else None
        except ValidationError:
            command = None
        if command is None or isinstance(command, HelloCommand):
            invalid += 1
            if invalid > MAX_INVALID_MESSAGES:
                await _close(websocket, POLICY_VIOLATION, "too many invalid messages")
                return
            # Answer only to this client and never echo the input back.
            subscription.offer(ErrorEvent(code=ErrorCode.INVALID, message="Comando inválido."))
            continue
        await assistant.handle(command)


async def _serve(websocket: WebSocket, assistant: Assistant, bus: EventBus) -> None:
    with bus.subscribe() as subscription:
        for event in assistant.snapshot():  # no await in between: nothing is missed
            subscription.offer(event)
        tasks = {
            asyncio.create_task(_send_events(websocket, subscription)),
            asyncio.create_task(_receive_commands(websocket, assistant, subscription)),
        }
        try:
            done, _pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        for task in done:
            error = task.exception()
            if error is not None and not isinstance(
                error, _ClientClosedError | WebSocketDisconnect
            ):
                logger.error("WebSocket connection failed", exc_info=error)


@router.websocket("/ws")
async def assistant_socket(websocket: WebSocket) -> None:
    state = websocket.app.state
    if not origin_allowed(websocket.headers.get("origin"), state.settings):
        logger.warning("WebSocket rejected: origin not allowed")
        await websocket.close(code=POLICY_VIOLATION)  # before accept: HTTP 403
        return
    gate: ConnectionGate = state.connection_gate
    await websocket.accept()
    if not gate.enter():
        await _close(websocket, TRY_AGAIN_LATER, "too many connections")
        return
    try:
        if await _authenticate(websocket, state.session_token):
            await _serve(websocket, state.assistant, state.event_bus)
    except _ClientClosedError:
        pass
    finally:
        gate.leave()
        await _close(websocket, 1000)
