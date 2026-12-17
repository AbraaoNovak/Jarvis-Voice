"""Text chat with the local model: ``jarvis-chat``.

Tests the language model, its latency and the assistant instructions without
the voice pipeline. Nothing is saved; the context lives only while it runs.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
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
class ChatSession:
    """One console conversation: the model, its history and what was already said."""

    llm: ChatModel
    conversation: Conversation = field(default_factory=Conversation)
    thinking_expected: bool = False
    _reasoning_warned: bool = False

    async def ask(self, text: str) -> bool:
        """Stream one answer to the console. Returns False on failure or no answer.

        Reasoning is not printed (only a marker): it is not part of the answer.
        """
        print("Jarvis: ", end="", flush=True)
        printed_text = False
        marked_thinking = False
        stats: ChatStats | None = None
        answer = ""
        try:
            async for event in self.llm.stream_chat(self.conversation.messages_for(text)):
                if isinstance(event, TextDelta):
                    printed_text = True
                    print(event.text, end="", flush=True)
                elif isinstance(event, ThinkingDelta):
                    if not marked_thinking and not printed_text:
                        print("(pensando…) ", end="", flush=True)
                        marked_thinking = True
                else:
                    stats, answer = event.stats, event.answer
        except AiError as exc:
            print(f"\nErro: {exc}", file=sys.stderr)
            return False

        if answer:
            self.conversation.record(text, answer)
        else:
            print("(sem resposta)", end="")
        print(f"\n{format_stats(stats)}")
        if stats is not None:
            if stats.reasoning_in_answer and answer:
                # Reasoning was printed before it could be recognized: show the real answer.
                print(f"Resposta, sem o raciocínio: {answer}")
            if stats.thought and not self.thinking_expected and not self._reasoning_warned:
                print(REASONING_HINT, file=sys.stderr)
                self._reasoning_warned = True
        return bool(answer)


async def run(settings: Settings, model: str | None, once: str | None) -> int:
    async with ollama_from_settings(settings, model) as llm:
        try:
            chosen = await llm.resolve_model()
            print(f"Modelo: {chosen}. Carregando na memória…", end=" ", flush=True)
            print(f"pronto em {await llm.warm_up():.1f} s.")
        except AiError as exc:
            print(f"\nErro: {exc}", file=sys.stderr)
            return 1
        session = ChatSession(llm, thinking_expected=settings.llm_think)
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
    parser = argparse.ArgumentParser(description="Conversa por texto com o modelo local.")
    parser.add_argument(
        "--model",
        type=model_argument,
        help="modelo do Ollama (padrão: JARVIS_LLM_MODEL)",
    )
    parser.add_argument("--once", metavar="PERGUNTA", help="faz uma pergunta e sai")
    args = parser.parse_args(argv)

    settings = get_settings_or_exit()
    configure_logging("WARNING", "console")
    try:
        return asyncio.run(run(settings, args.model, args.once))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
