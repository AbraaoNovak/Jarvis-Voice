"""Turns failures into error events for the clients."""

from __future__ import annotations

import logging

from app.services.ai import AiError
from app.services.assistant.events import ErrorCode, ErrorEvent
from app.services.audio import AudioError
from app.services.stt import SttError
from app.services.tts import TtsError

logger = logging.getLogger(__name__)

GENERIC_FAILURE = "Algo deu errado ao responder. Os detalhes estão no log do servidor."
_ERROR_CODES: tuple[tuple[type[Exception], ErrorCode], ...] = (
    (AudioError, ErrorCode.AUDIO),
    (SttError, ErrorCode.STT),
    (AiError, ErrorCode.AI),
    (TtsError, ErrorCode.TTS),
)


def error_event(exc: BaseException, prefix: str = "") -> ErrorEvent:
    """Known failures carry a user-facing message; anything else stays in the log."""
    for error_type, code in _ERROR_CODES:
        if isinstance(exc, error_type):
            logger.warning("assistant step failed", extra={"error": type(exc).__name__})
            return ErrorEvent(code=code, message=f"{prefix}{exc}")
    logger.error("assistant step failed unexpectedly", exc_info=exc)
    return ErrorEvent(code=ErrorCode.INTERNAL, message=GENERIC_FAILURE)
