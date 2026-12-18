from __future__ import annotations

import json
import logging
import os

import pytest

from app.core.logging_config import (
    ConsoleFormatter,
    CorrelationIdFilter,
    JsonFormatter,
    configure_logging,
    correlation_id_var,
)


def _record(message: str = "hello", **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("test", logging.INFO, __file__, 1, message, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    CorrelationIdFilter().filter(record)
    return record


def test_json_formatter_emits_one_valid_object_with_extras() -> None:
    token = correlation_id_var.set("abc12345")
    try:
        line = JsonFormatter().format(_record("done", duration_ms=12.5))
    finally:
        correlation_id_var.reset(token)
    payload = json.loads(line)
    assert payload["message"] == "done"
    assert payload["level"] == "INFO"
    assert payload["correlation_id"] == "abc12345"
    assert payload["duration_ms"] == 12.5
    assert "\n" not in line


def test_json_formatter_escapes_newlines_in_messages() -> None:
    line = JsonFormatter().format(_record("first\nforged line"))
    assert "\n" not in line
    assert json.loads(line)["message"] == "first\nforged line"


def test_correlation_id_defaults_to_dash_outside_requests() -> None:
    assert _record().correlation_id == "-"  # type: ignore[attr-defined]


def test_console_formatter_includes_extras() -> None:
    line = ConsoleFormatter().format(_record("done", status=200))
    assert "done" in line
    assert "status=200" in line


def test_hugging_face_notices_are_quiet_unless_the_user_chose(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("HF_HUB_VERBOSITY", raising=False)
    configure_logging("INFO", "console")
    assert os.environ["HF_HUB_VERBOSITY"] == "error"

    monkeypatch.setenv("HF_HUB_VERBOSITY", "info")
    configure_logging("INFO", "console")
    assert os.environ["HF_HUB_VERBOSITY"] == "info"
