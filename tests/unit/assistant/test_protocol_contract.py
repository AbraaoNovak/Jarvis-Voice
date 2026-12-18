"""The interface's copy of the protocol (frontend/src/api/protocol.ts) must match the server's."""

from __future__ import annotations

import re
import typing
from pathlib import Path

import pytest
from pydantic import BaseModel

from app.services import tts
from app.services.assistant import events

PROTOCOL = Path(__file__).resolve().parents[3] / "frontend" / "src" / "api" / "protocol.ts"
SOURCE = PROTOCOL.read_text("utf-8")


def ts_type(name: str) -> str:
    """The body of ``export type <name> = ...;`` (ends at the blank line after it)."""
    match = re.search(rf"export type {name} =(.*?);\n\n", SOURCE, re.DOTALL)
    assert match, f"type {name} not found in protocol.ts"
    return match.group(1)


def ts_union(name: str) -> set[str]:
    return set(re.findall(r'"([a-z_]+)"', ts_type(name)))


def ts_fields(interface: str) -> set[str]:
    match = re.search(rf"export interface {interface} \{{([^}}]*)\}}", SOURCE)
    assert match, f"interface {interface} not found in protocol.ts"
    return set(re.findall(r"^\s*(\w+):", match.group(1), re.MULTILINE))


EVENT_MODELS: list[type[BaseModel]] = list(typing.get_args(events.Event))


def test_states_and_error_codes_match() -> None:
    assert ts_union("AssistantState") == {state.value for state in events.AssistantState}
    assert ts_union("ErrorCode") == {code.value for code in events.ErrorCode}


@pytest.mark.parametrize("model", EVENT_MODELS, ids=lambda model: model.__name__)
def test_every_event_has_the_same_fields(model: type[BaseModel]) -> None:
    assert ts_fields(model.__name__) == set(model.model_fields)


def test_voice_info_has_the_same_fields() -> None:
    assert ts_fields("VoiceInfo") == set(events.VoiceInfo.model_fields)


def test_event_list_and_parser_match() -> None:
    names = {model.__name__ for model in EVENT_MODELS}
    assert set(re.findall(r"\w+", ts_type("JarvisEvent"))) == names
    types = {model.model_fields["type"].default for model in EVENT_MODELS}
    parser = re.search(r"EVENT_TYPES[^\[]*\[([^\]]*)\]", SOURCE)
    assert parser and set(re.findall(r'"([a-z_]+)"', parser.group(1))) == types


def test_commands_match() -> None:
    commands = typing.get_args(events.AssistantCommand)
    expected = {typing.get_args(model.model_fields["type"].annotation)[0] for model in commands}
    assert ts_union("Command") == expected
    match = re.search(r"MAX_QUESTION_CHARACTERS = (\d+);", SOURCE)
    assert match and int(match.group(1)) == events.MAX_QUESTION_CHARACTERS


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MIN_SPEED", tts.MIN_SPEED),
        ("MAX_SPEED", tts.MAX_SPEED),
        ("MIN_PAUSE", tts.MIN_PAUSE),
        ("MAX_PAUSE", tts.MAX_PAUSE),
    ],
)
def test_voice_limits_match(name: str, value: float) -> None:
    match = re.search(rf"export const {name} = ([\d.]+);", SOURCE)
    assert match and float(match.group(1)) == value
