"""Pure ASGI middleware: Host validation, correlation IDs, timing and security headers.

Pure ASGI (instead of ``BaseHTTPMiddleware``) keeps streaming responses and
WebSockets working, which the voice pipeline will rely on.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Iterable

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging_config import correlation_id_var

REQUEST_ID_HEADER = "X-Request-ID"

# Client-supplied IDs are echoed into logs and headers, so only accept a strict
# charset: this blocks log forging (newlines) and header injection.
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

SECURITY_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    # The browser never needs the microphone: Jarvis records on the server side.
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
}

# For the interface's pages (everything outside /api): only Jarvis's own files, no
# inline scripts, no other sites. 'self' in connect-src also covers ws:// to this server.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)

logger = logging.getLogger("app.http")


def resolve_request_id(candidate: str | None) -> str:
    """Reuse a well-formed client ID, otherwise generate a new one."""
    if candidate and _VALID_REQUEST_ID.fullmatch(candidate):
        return candidate
    return uuid.uuid4().hex


class RequestContextMiddleware:
    """Assign a correlation ID, add security headers and log request latency."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        request_id = resolve_request_id(Headers(scope=scope).get(REQUEST_ID_HEADER))
        token = correlation_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500

        async def send_with_headers(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = request_id
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                if not str(scope.get("path", "")).startswith("/api/"):
                    headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        finally:
            if scope["type"] == "http":
                # Path only: query strings may carry private data.
                logger.info(
                    "request completed",
                    extra={
                        "method": scope.get("method"),
                        "path": scope.get("path"),
                        "status": status_code,
                        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                    },
                )
            correlation_id_var.reset(token)


def host_name(header: str) -> str:
    """The host part of a Host header, lowercased: "[::1]:8765" -> "::1"."""
    value = header.strip().lower()
    if value.startswith("["):
        end = value.find("]")
        return value[1:end] if end > 0 else ""
    if value.count(":") == 1:
        return value.split(":", 1)[0]
    return value


class HostValidationMiddleware:
    """Reject requests whose Host header is not one of ours (DNS rebinding protection).

    A malicious site can point its own domain at 127.0.0.1; the browser then
    sends that domain in the Host header, which this check refuses. Applies to
    HTTP and WebSocket alike.
    """

    def __init__(self, app: ASGIApp, allowed_hosts: Iterable[str]) -> None:
        self.app = app
        self.allowed_hosts = frozenset(host_name(host) for host in allowed_hosts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        host = host_name(Headers(scope=scope).get("host", ""))
        if host in self.allowed_hosts:
            await self.app(scope, receive, send)
            return
        logger.warning("request with unexpected Host header rejected")
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        response = PlainTextResponse("Invalid host header", status_code=400)
        await response(scope, receive, send)
