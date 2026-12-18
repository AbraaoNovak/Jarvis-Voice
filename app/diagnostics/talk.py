"""Talk to Jarvis by voice in the terminal: ``jarvis-talk``.

The complete cycle, with the same assistant the server runs: press Enter to
start listening and Enter again to stop; Jarvis transcribes, answers in text
and speaks. Pressing Enter while Jarvis is talking interrupts it and starts
listening. Typed text is answered too. Nothing is saved.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from typing import TextIO

from app.core.config import Settings, get_settings_or_exit
from app.core.logging_config import configure_logging
from app.diagnostics.chat import CLEAR_COMMAND, EXIT_COMMANDS
from app.services.assistant import (
    AnswerDeltaEvent,
    AnswerEvent,
    AskCommand,
    Assistant,
    AssistantCommand,
    AssistantState,
    CancelCommand,
    ClearCommand,
    ClearedEvent,
    ErrorCode,
    ErrorEvent,
    Event,
    EventBus,
    LevelEvent,
    QuestionEvent,
    ReadyEvent,
    StartListeningCommand,
    StateEvent,
    StopListeningCommand,
    Subscription,
    VoiceSettingsEvent,
    local_loader,
)
from app.services.assistant.events import MAX_QUESTION_CHARACTERS

CANCEL_COMMAND = "/cancelar"
METER_WIDTH = 30
METER_FLOOR_DBFS = -60.0
METER_INTERVAL_SECONDS = 0.1


def meter(rms_dbfs: float) -> str:
    filled = round(METER_WIDTH * min(1.0, max(0.0, 1 - rms_dbfs / METER_FLOOR_DBFS)))
    return "█" * filled + "·" * (METER_WIDTH - filled)


def format_answer_stats(answer: AnswerEvent) -> str:
    parts = []
    if answer.first_word_seconds is not None:
        parts.append(f"primeira palavra em {answer.first_word_seconds:.2f} s")
    if answer.tokens_per_second is not None:
        parts.append(f"{answer.tokens_per_second:.1f} tokens/s")
    if answer.first_audio_seconds is not None:
        parts.append(f"primeira fala em {answer.first_audio_seconds:.2f} s")
    if answer.total_seconds is not None:
        parts.append(f"total {answer.total_seconds:.2f} s")
    return "[" + " · ".join(parts) + "]" if parts else ""


class TalkView:
    """Shows assistant events in the terminal."""

    def __init__(self, out: TextIO | None = None, err: TextIO | None = None) -> None:
        self._out = out or sys.stdout
        self._err = err or sys.stderr
        self._streamed = ""  # answer text shown so far
        self._meter_visible = False
        self._last_meter = 0.0
        self._voice: tuple[str, str | None] | None = None  # (voice, pending) last shown

    def show(self, event: Event) -> None:
        if isinstance(event, LevelEvent):
            self._show_level(event)
            return
        self._end_meter()
        if isinstance(event, StateEvent):
            self._show_state(event.state)
        elif isinstance(event, ReadyEvent):
            self._show_ready(event)
        elif isinstance(event, QuestionEvent):
            if event.source == "voice":
                self._print(f"Você disse: {event.text}")
        elif isinstance(event, AnswerDeltaEvent):
            if not self._streamed:
                self._write("Jarvis: ")
            self._streamed += event.text
            self._write(event.text)
        elif isinstance(event, AnswerEvent):
            self._show_answer(event)
        elif isinstance(event, ErrorEvent):
            self._end_answer()
            prefix = "" if event.code is ErrorCode.NO_SPEECH else "Erro: "
            print(f"{prefix}{event.message}", file=self._err, flush=True)
        elif isinstance(event, ClearedEvent):
            self._print("Conversa esquecida.")
        elif isinstance(event, VoiceSettingsEvent):
            self._show_voice(event)

    def _show_state(self, state: AssistantState) -> None:
        if state is AssistantState.LISTENING:
            self._print("Ouvindo… fale e aperte Enter para parar.")
        elif state is AssistantState.TRANSCRIBING:
            self._print("Transcrevendo…")

    def _show_ready(self, ready: ReadyEvent) -> None:
        if ready.voice_input:
            self._print(f"Microfone: {ready.input_device} · Reconhecimento: {ready.stt_model}")
        if ready.voice_output:
            self._print(f"Saída: {ready.output_device}")
        self._print(f"Modelo: {ready.model or 'ainda indisponível'}")
        for warning in ready.warnings:
            print(f"Aviso: {warning}", file=self._err, flush=True)
        if ready.voice_input:
            how = "Aperte Enter para falar (Enter de novo para parar) ou escreva a pergunta."
        else:
            how = "Sem microfone: escreva a pergunta e aperte Enter."
        self._print(f"\n{how} {CLEAR_COMMAND} esquece a conversa, /sair encerra.")

    def _show_voice(self, settings: VoiceSettingsEvent) -> None:
        shown = (settings.voice, settings.pending)
        if shown == self._voice:
            return  # only pace or pause changed
        self._voice = shown
        if settings.pending is not None:
            self._print(f"Carregando a voz {settings.pending}…")
        else:
            self._print(f"Voz: {settings.voice}")

    def _show_answer(self, answer: AnswerEvent) -> None:
        if answer.interrupted:
            self._streamed = ""
            self._print(" (interrompida)")
            return
        if not self._streamed:
            self._write(f"Jarvis: {answer.text or '(sem resposta)'}")
        elif answer.text and answer.text != self._streamed.strip():
            # Reasoning was shown before it could be recognized: show the real answer.
            self._write(f"\nResposta, sem o raciocínio: {answer.text}")
        self._streamed = ""
        self._print("")
        stats = format_answer_stats(answer)
        if stats:
            self._print(stats)

    def _show_level(self, level: LevelEvent) -> None:
        now = time.monotonic()
        if now - self._last_meter < METER_INTERVAL_SECONDS:
            return
        self._last_meter = now
        self._meter_visible = True
        self._write(f"\r  {meter(level.rms_dbfs)} {level.rms_dbfs:6.1f} dBFS")

    def _end_meter(self) -> None:
        if self._meter_visible:
            self._meter_visible = False
            self._print("")

    def _end_answer(self) -> None:
        if self._streamed:
            self._streamed = ""
            self._print("")

    def _write(self, text: str) -> None:
        self._out.write(text)
        self._out.flush()

    def _print(self, text: str) -> None:
        self._write(text + "\n")


def command_for(line: str, state: AssistantState) -> AssistantCommand | None:
    """The command for a line typed by the user; None to leave."""
    text = line.strip()
    lowered = text.lower()
    if lowered in EXIT_COMMANDS:
        return None
    if lowered == CLEAR_COMMAND:
        return ClearCommand(type="clear")
    if lowered == CANCEL_COMMAND:
        return CancelCommand(type="cancel")
    if not text:
        if state is AssistantState.LISTENING:
            return StopListeningCommand(type="stop_listening")
        return StartListeningCommand(type="start_listening")
    return AskCommand(type="ask", text=text[:MAX_QUESTION_CHARACTERS])


async def _show_events(subscription: Subscription, view: TalkView) -> None:
    while True:
        view.show(await subscription.get())


async def _read_commands(assistant: Assistant) -> int:
    while True:
        try:
            line = await asyncio.to_thread(input)
        except (EOFError, KeyboardInterrupt):
            return 0
        command = command_for(line, assistant.state)
        if command is None:
            return 0
        await assistant.handle(command)


async def run(settings: Settings, view: TalkView | None = None) -> int:
    view = view or TalkView()
    bus = EventBus()
    assistant = Assistant(
        bus, local_loader(settings), max_record_seconds=settings.max_record_seconds
    )
    print(
        "Carregando microfone, reconhecimento de fala, voz e modelo… "
        "(na primeira vez os modelos são baixados e pode demorar)",
        flush=True,
    )
    with bus.subscribe() as subscription:
        printer = asyncio.create_task(_show_events(subscription, view))
        assistant.start()
        try:
            await assistant.wait_loaded()
            await asyncio.sleep(0)  # let the printer show what was loaded
            if assistant.state is AssistantState.UNAVAILABLE:
                return 1
            return await _read_commands(assistant)
        finally:
            await assistant.aclose()
            printer.cancel()
            while (event := subscription.get_nowait()) is not None:
                view.show(event)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(
        description="Conversa com o Jarvis por voz: Enter para falar, Enter para parar."
    ).parse_args(argv)
    settings = get_settings_or_exit()
    configure_logging("ERROR", "console")  # problems are shown as messages instead
    try:
        return asyncio.run(run(settings))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
