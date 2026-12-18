"""Chat with the local model: ``jarvis-chat``.

Tests the language model, its latency and the assistant instructions without
speech recognition. With --speak, answers are also spoken, sentence by sentence,
while they are generated. Nothing is saved; the context lives only while it runs.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from app.core.config import Settings, get_settings_or_exit, validate_model_name
from app.core.logging_config import configure_logging
from app.services.ai import (
    AiError,
    ChatModel,
    ChatStats,
    Conversation,
    TextDelta,
    ThinkingDelta,
    ollama_from_settings,
)
from app.services.audio import (
    AudioError,
    DeviceKind,
    Player,
    list_devices,
    load_backend,
    select_device,
)
from app.services.tts import PiperEngine, Speaker, SpeechResult, TtsError, config_from_settings

EXIT_COMMANDS = {"/sair", "/exit", "/quit"}
CLEAR_COMMAND = "/limpar"


REASONING_HINT = (
    "Aviso: este modelo raciocina antes de responder, mesmo com o raciocínio desligado, e isso "
    "deixa cada resposta muito mais lenta. Para conversar por voz, use um modelo sem raciocínio "
    "obrigatório (veja 'Conversar por texto' em docs/USER_GUIDE.md)."
)


def format_stats(stats: ChatStats | None) -> str:
    if stats is None:
        return ""
    parts = []
    if stats.first_token_seconds is not None:
        parts.append(f"primeira palavra em {stats.first_token_seconds:.2f} s")
    # Where the wait before the first word went, as measured by the server.
    if stats.load_seconds is not None and stats.load_seconds >= 0.1:
        parts.append(f"carga do modelo {stats.load_seconds:.1f} s")
    if stats.prompt_seconds is not None:
        tokens = f", {stats.prompt_tokens} tokens" if stats.prompt_tokens else ""
        parts.append(f"leitura do pedido {stats.prompt_seconds:.2f} s{tokens}")
    if stats.tokens_per_second is not None:
        parts.append(f"{stats.tokens_per_second:.1f} tokens/s")
    parts.append(f"total {stats.total_seconds:.2f} s")
    return "[" + " · ".join(parts) + "]"


@dataclass
class _Answer:
    printed_text: bool = False
    marked_thinking: bool = False
    stats: ChatStats | None = None
    text: str = ""


@dataclass
class ChatSession:
    """One console conversation: the model, its history and what was already said."""

    llm: ChatModel
    conversation: Conversation = field(default_factory=Conversation)
    thinking_expected: bool = False
    speaker: Speaker | None = None
    _reasoning_warned: bool = False

    async def ask(self, text: str) -> bool:
        """Print (and speak, with a speaker) one answer. Returns False on failure.

        Reasoning is not printed (only a marker) nor spoken: it is not part of the answer.
        """
        print("Jarvis: ", end="", flush=True)
        answer = _Answer()
        pieces = self._answer_pieces(text, answer)
        speech: SpeechResult | None = None
        try:
            if self.speaker is None:
                async for _piece in pieces:
                    pass
            else:
                speech = await self.speaker.speak_stream(pieces)
        except (AiError, TtsError) as exc:
            print(f"\nErro: {exc}", file=sys.stderr)
            return False
        except AudioError as exc:
            print(
                f"\nErro de áudio: {exc}\nTeste a saída com 'jarvis-mic-test' ou escolha outra em "
                "JARVIS_AUDIO_OUTPUT_DEVICE.",
                file=sys.stderr,
            )
            return False

        if answer.text:
            self.conversation.record(text, answer.text)
        else:
            print("(sem resposta)", end="")
        print(f"\n{format_stats(answer.stats)}")
        if speech is not None and speech.first_audio_seconds is not None:
            print(format_speech(speech))
        stats = answer.stats
        if stats is not None:
            if stats.reasoning_in_answer and answer.text:
                # Reasoning was printed before it could be recognized: show the real answer.
                print(f"Resposta, sem o raciocínio: {answer.text}")
            if stats.thought and not self.thinking_expected and not self._reasoning_warned:
                print(REASONING_HINT, file=sys.stderr)
                self._reasoning_warned = True
        return bool(answer.text)

    async def _answer_pieces(self, text: str, answer: _Answer) -> AsyncIterator[str]:
        """Print the answer as it streams and hand the same pieces on (to the voice)."""
        async for event in self.llm.stream_chat(self.conversation.messages_for(text)):
            if isinstance(event, TextDelta):
                answer.printed_text = True
                print(event.text, end="", flush=True)
                yield event.text
            elif isinstance(event, ThinkingDelta):
                if not answer.marked_thinking and not answer.printed_text:
                    print("(pensando…) ", end="", flush=True)
                    answer.marked_thinking = True
            else:
                answer.stats, answer.text = event.stats, event.answer


def format_speech(speech: SpeechResult) -> str:
    parts = [f"primeira fala em {speech.first_audio_seconds:.2f} s"]
    if speech.real_time_factor is not None:
        parts.append(f"síntese {speech.real_time_factor:.2f}x o tempo da fala")
    if speech.interrupted:
        parts.append("interrompida")
    return "[voz: " + " · ".join(parts) + "]"


def create_speaker(settings: Settings) -> Speaker:
    """Load the voice and open the output device. Raises TtsError or AudioError."""
    engine = PiperEngine(
        config_from_settings(settings),
        on_download=lambda voice: print(f"Baixando a voz {voice} (só na primeira vez)..."),
    )
    info = engine.load()
    backend = load_backend()
    selection = select_device(
        list_devices(backend), DeviceKind.OUTPUT, settings.audio_output_device
    )
    print(
        f"Voz: {info.voice}, pronta em {info.load_seconds:.1f} s. Saída: {selection.device.name}."
    )
    return Speaker(
        engine,
        Player(backend),
        selection.device,
        volume=settings.tts_volume,
        speed=settings.tts_speed,
        pause_seconds=settings.tts_sentence_pause,
    )


async def run(
    settings: Settings, model: str | None, once: str | None, *, speak: bool = False
) -> int:
    speaker: Speaker | None = None
    if speak:
        try:
            speaker = await asyncio.to_thread(create_speaker, settings)
        except (TtsError, AudioError) as exc:
            print(f"Erro na voz: {exc}", file=sys.stderr)
            return 1
    async with ollama_from_settings(settings, model) as llm:
        try:
            chosen = await llm.resolve_model()
            print(f"Modelo: {chosen}. Carregando na memória…", end=" ", flush=True)
            print(f"pronto em {await llm.warm_up():.1f} s.")
        except AiError as exc:
            print(f"\nErro: {exc}", file=sys.stderr)
            return 1
        session = ChatSession(llm, thinking_expected=settings.llm_think, speaker=speaker)
        if once is not None:
            return 0 if await session.ask(once) else 1

        print(f"Escreva sua mensagem ({CLEAR_COMMAND} esquece a conversa, /sair encerra).")
        while True:
            try:
                text = (await asyncio.to_thread(input, "\nVocê: ")).strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            if not text:
                continue
            if text.lower() in EXIT_COMMANDS:
                return 0
            if text.lower() == CLEAR_COMMAND:
                session.conversation.clear()
                print("Conversa esquecida.")
                continue
            await session.ask(text)


def model_argument(value: str) -> str:
    try:
        return validate_model_name(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"nome de modelo inválido: {value!r}") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Conversa com o modelo local, por texto ou voz.")
    parser.add_argument(
        "--model",
        type=model_argument,
        help="modelo do Ollama (padrão: JARVIS_LLM_MODEL)",
    )
    parser.add_argument("--once", metavar="PERGUNTA", help="faz uma pergunta e sai")
    parser.add_argument("--speak", action="store_true", help="também fala as respostas (Piper)")
    args = parser.parse_args(argv)

    settings = get_settings_or_exit()
    configure_logging("WARNING", "console")
    try:
        return asyncio.run(run(settings, args.model, args.once, speak=args.speak))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
