from __future__ import annotations

import io
import time
from collections.abc import Iterator

import pytest

from app.core.config import Settings
from app.diagnostics import talk
from app.services.assistant import (
    AnswerDeltaEvent,
    AnswerEvent,
    AskCommand,
    AssistantState,
    CancelCommand,
    ClearCommand,
    ErrorCode,
    ErrorEvent,
    LevelEvent,
    QuestionEvent,
    ReadyEvent,
    StartListeningCommand,
    StateEvent,
    StopListeningCommand,
    VoiceSettingsEvent,
)
from tests.fakes.assistant import ANSWER, CADU, FABER, Kit


def view() -> tuple[talk.TalkView, io.StringIO, io.StringIO]:
    out, err = io.StringIO(), io.StringIO()
    return talk.TalkView(out, err), out, err


@pytest.mark.parametrize(
    ("line", "state", "expected"),
    [
        ("", AssistantState.IDLE, StartListeningCommand),
        ("", AssistantState.SPEAKING, StartListeningCommand),  # talking over Jarvis
        ("  ", AssistantState.LISTENING, StopListeningCommand),
        ("/limpar", AssistantState.IDLE, ClearCommand),
        ("/CANCELAR", AssistantState.THINKING, CancelCommand),
        ("Que horas são?", AssistantState.IDLE, AskCommand),
    ],
)
def test_command_for(line: str, state: AssistantState, expected: type) -> None:
    assert isinstance(talk.command_for(line, state), expected)


def test_exit_and_long_text() -> None:
    assert talk.command_for("/sair", AssistantState.IDLE) is None
    command = talk.command_for("a" * 5000, AssistantState.IDLE)
    assert isinstance(command, AskCommand) and len(command.text) == 2000


def test_meter_scale() -> None:
    assert talk.meter(0.0) == "█" * talk.METER_WIDTH
    assert talk.meter(-100.0) == "·" * talk.METER_WIDTH
    assert talk.meter(-30.0).count("█") == talk.METER_WIDTH // 2


def test_voice_turn_is_shown() -> None:
    shown, out, _err = view()
    for event in [
        StateEvent(state=AssistantState.LISTENING),
        LevelEvent(rms_dbfs=-30.0, peak_dbfs=-20.0),
        StateEvent(state=AssistantState.TRANSCRIBING),
        QuestionEvent(text="Que horas são?", source="voice"),
        AnswerDeltaEvent(text="São dez "),
        AnswerDeltaEvent(text="horas."),
        AnswerEvent(text=ANSWER, first_word_seconds=0.2, first_audio_seconds=0.45),
    ]:
        shown.show(event)
    text = out.getvalue()
    assert "Ouvindo…" in text and "-30.0 dBFS\n" in text
    assert "Você disse: Que horas são?\nJarvis: São dez horas.\n" in text
    assert "[primeira palavra em 0.20 s · primeira fala em 0.45 s]" in text


def test_typed_question_is_not_repeated_and_reasoning_is_replaced() -> None:
    shown, out, _err = view()
    shown.show(QuestionEvent(text="Oi", source="text"))
    shown.show(AnswerDeltaEvent(text="<pensando> Olá!"))
    shown.show(AnswerEvent(text="Olá!"))
    text = out.getvalue()
    assert "Oi" not in text
    assert "Resposta, sem o raciocínio: Olá!" in text


def test_interrupted_answer_and_errors() -> None:
    shown, out, err = view()
    shown.show(AnswerDeltaEvent(text="São dez"))
    shown.show(AnswerEvent(text="São dez", interrupted=True))
    shown.show(StateEvent(state=AssistantState.LISTENING))
    shown.show(ErrorEvent(code=ErrorCode.NO_SPEECH, message="Não entendi."))
    shown.show(ErrorEvent(code=ErrorCode.AI, message="Ollama parado."))
    assert "São dez (interrompida)\nOuvindo…" in out.getvalue()
    assert err.getvalue() == "Não entendi.\nErro: Ollama parado.\n"


def test_voice_changes_are_shown_once() -> None:
    shown, out, _err = view()
    base = VoiceSettingsEvent(voice=CADU, speed=1.0, pause_seconds=0.2, voices=())
    for event in (
        base,
        base.model_copy(update={"speed": 1.2}),  # only the pace: nothing new to say
        base.model_copy(update={"pending": FABER}),
        base.model_copy(update={"voice": FABER}),
    ):
        shown.show(event)
    assert out.getvalue().splitlines() == [
        f"Voz: {CADU}",
        f"Carregando a voz {FABER}…",
        f"Voz: {FABER}",
    ]


def test_ready_without_microphone_explains_typing() -> None:
    shown, out, err = view()
    shown.show(
        ReadyEvent(voice_input=False, voice_output=False, model=None, warnings=("sem áudio",))
    )
    assert "Sem microfone: escreva" in out.getvalue()
    assert "Modelo: ainda indisponível" in out.getvalue()
    assert err.getvalue() == "Aviso: sem áudio\n"


def lines(*typed: str) -> Iterator[str]:
    for line in typed:
        time.sleep(0.2)  # let the assistant work between lines
        yield line


def test_run_full_cycle(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    kit = Kit()
    monkeypatch.setattr(talk, "local_loader", lambda _settings: kit.load)
    typed = lines("", "", "Que horas são?", "/sair")
    monkeypatch.setattr("builtins.input", lambda *_: next(typed))
    shown, out, _err = view()
    assert talk.asyncio.run(talk.run(settings, shown)) == 0
    text = out.getvalue()
    assert "Microfone: Microfone · Reconhecimento: small (cpu)" in text
    assert "Você disse: Que horas são?" in text
    assert text.count(f"Jarvis: {ANSWER}") == 2  # spoken and typed questions
    assert kit.closed


def test_run_fails_when_assistant_cannot_start(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    kit = Kit(load_error=RuntimeError("boom"))
    monkeypatch.setattr(talk, "local_loader", lambda _settings: kit.load)
    shown, _out, err = view()
    assert talk.asyncio.run(talk.run(settings, shown)) == 1
    assert "Não foi possível iniciar o Jarvis" in err.getvalue()
