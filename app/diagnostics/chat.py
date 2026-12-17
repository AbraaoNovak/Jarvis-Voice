"""Text chat with the local model: ``jarvis-chat``.

Tests the language model, its latency and the assistant instructions without
the voice pipeline. Nothing is saved; the context lives only while it runs.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from app.core.config import Settings, get_settings_or_exit, validate_model_name
from app.core.logging_config import configure_logging
from app.services.ai import (
    AiError,
    ChatModel,
    ChatStats,
    Conversation,
    TextDelta,
    ollama_from_settings,
)

EXIT_COMMANDS = {"/sair", "/exit", "/quit"}
CLEAR_COMMAND = "/limpar"


def format_stats(stats: ChatStats | None) -> str:
    if stats is None:
        return ""
    parts = []
    if stats.first_token_seconds is not None:
        parts.append(f"primeira palavra em {stats.first_token_seconds:.2f} s")
    if stats.tokens_per_second is not None:
        parts.append(f"{stats.tokens_per_second:.1f} tokens/s")
    parts.append(f"total {stats.total_seconds:.2f} s")
    return "[" + " · ".join(parts) + "]"


async def ask(llm: ChatModel, conversation: Conversation, text: str) -> bool:
    """Stream one answer to the console. Returns False on failure."""
    print("Jarvis: ", end="", flush=True)
    parts: list[str] = []
    stats: ChatStats | None = None
    try:
        async for event in llm.stream_chat(conversation.messages_for(text)):
            if isinstance(event, TextDelta):
                parts.append(event.text)
                print(event.text, end="", flush=True)
            else:
                stats = event.stats
    except AiError as exc:
        print(f"\nErro: {exc}", file=sys.stderr)
        return False
    conversation.record(text, "".join(parts).strip())
    print(f"\n{format_stats(stats)}")
    return True


async def run(settings: Settings, model: str | None, once: str | None) -> int:
    async with ollama_from_settings(settings, model) as llm:
        try:
            chosen = await llm.resolve_model()
        except AiError as exc:
            print(f"Erro: {exc}", file=sys.stderr)
            return 1
        conversation = Conversation()
        if once is not None:
            print(f"Modelo: {chosen}")
            return 0 if await ask(llm, conversation, once) else 1

        print(
            f"Modelo: {chosen}. Escreva sua mensagem ({CLEAR_COMMAND} esquece a conversa, /sair)."
        )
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
                conversation.clear()
                print("Conversa esquecida.")
                continue
            await ask(llm, conversation, text)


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
        help="modelo do Ollama (padrão: JARVIS_LLM_MODEL ou o primeiro)",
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
