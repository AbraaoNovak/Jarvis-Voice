"""Application factory and server entry point."""

from __future__ import annotations

import uvicorn
from fastapi import FastAPI

from app import __version__
from app.api import audio, health
from app.core.config import Settings, get_settings, get_settings_or_exit
from app.core.logging_config import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.services.audio import AudioError

API_PREFIX = "/api"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI application. Pass ``settings`` to override (tests)."""
    settings = settings or get_settings()
    docs = settings.api_docs_enabled

    app = FastAPI(
        title="Jarvis Voice",
        version=__version__,
        docs_url=f"{API_PREFIX}/docs" if docs else None,
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json" if docs else None,
    )
    app.state.settings = settings
    app.add_middleware(RequestContextMiddleware)
    app.add_exception_handler(AudioError, audio.audio_error_handler)
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(audio.router, prefix=API_PREFIX)
    return app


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
    )


if __name__ == "__main__":
    run()
