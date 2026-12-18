"""Application factory and server entry point."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api import assistant, audio, health, system
from app.core.config import Settings, get_settings, get_settings_or_exit
from app.core.logging_config import configure_logging
from app.core.middleware import HostValidationMiddleware, RequestContextMiddleware
from app.services.assistant import Assistant, EventBus, Loader, local_loader
from app.services.audio import AudioError
from app.services.system import GpuMonitor

API_PREFIX = "/api"
# The interface built by "npm run build" in frontend/ (not versioned).
UI_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"
UI_MISSING = (
    "A interface do Jarvis ainda não foi compilada.\n\n"
    "No PowerShell, na pasta do projeto:\n"
    "  cd frontend\n  npm ci\n  npm run build\n\n"
    "Depois reinicie o Jarvis (uv run jarvis). Veja docs/INSTALLATION.md."
)
# Largest WebSocket frame uvicorn accepts; commands are far smaller (see app/api/assistant.py).
WS_MAX_BYTES = 64 * 1024
# Host names that always mean "this computer"; Settings.allowed_hosts adds more.
_ANY_ADDRESS = {"0.0.0.0", "::"}  # noqa: S104 - compared against, never bound here


def allowed_hosts(settings: Settings) -> set[str]:
    hosts = set(settings.allowed_hosts)
    if settings.host not in _ANY_ADDRESS:
        hosts.add(settings.host)
    return hosts


def create_app(
    settings: Settings | None = None,
    *,
    assistant_loader: Loader | None = None,
    gpu_monitor: GpuMonitor | None = None,
    ui_dir: Path = UI_DIR,
) -> FastAPI:
    """Build the FastAPI application. Tests replace the loader, GPU monitor and UI folder."""
    settings = settings or get_settings()
    docs = settings.api_docs_enabled
    loader = assistant_loader or local_loader(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        bus = EventBus()
        jarvis = Assistant(bus, loader, max_record_seconds=settings.max_record_seconds)
        app.state.event_bus = bus
        app.state.assistant = jarvis
        if settings.assistant_autoload:
            jarvis.start()  # in the background: the server answers while models load
        else:
            jarvis.disable("Carregamento automático desligado (JARVIS_ASSISTANT_AUTOLOAD=false).")
        try:
            yield
        finally:
            await jarvis.aclose()

    app = FastAPI(
        title="Jarvis Voice",
        version=__version__,
        docs_url=f"{API_PREFIX}/docs" if docs else None,
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json" if docs else None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.session_token = assistant.new_session_token()
    app.state.connection_gate = assistant.ConnectionGate()
    # The last middleware added runs first: requests to a foreign Host are refused
    # before anything else, and still get the request ID and security headers.
    app.add_middleware(HostValidationMiddleware, allowed_hosts=allowed_hosts(settings))
    app.add_middleware(RequestContextMiddleware)
    app.add_exception_handler(AudioError, audio.audio_error_handler)
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(audio.router, prefix=API_PREFIX)
    app.include_router(assistant.router, prefix=API_PREFIX)
    app.include_router(system.router, prefix=API_PREFIX)
    app.state.gpu_monitor = gpu_monitor or GpuMonitor()
    _mount_interface(app, ui_dir)
    return app


def _mount_interface(app: FastAPI, ui_dir: Path) -> None:
    """Serve the built interface at "/" (after the API routes, which take precedence)."""
    if (ui_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=ui_dir, html=True), name="interface")
        return

    @app.get("/", include_in_schema=False)
    async def interface_missing() -> PlainTextResponse:
        return PlainTextResponse(UI_MISSING, status_code=503)


def run() -> None:
    """Console entry point: ``jarvis``. Binds to loopback unless configured otherwise."""
    settings = get_settings_or_exit()
    configure_logging(settings.log_level, settings.log_format)
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_config=None,  # keep our logging configuration
        server_header=False,
        ws_max_size=WS_MAX_BYTES,
    )


if __name__ == "__main__":
    run()
