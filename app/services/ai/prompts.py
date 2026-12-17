"""System instructions for the assistant.

Kept apart from user content: anything the user says, and later documents and
web pages, goes in separate messages and never changes these instructions.
"""

from __future__ import annotations

from datetime import datetime

_WEEKDAYS = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)
_MONTHS = (
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)

_VOICE_INSTRUCTIONS = """\
Você é o Jarvis, um assistente de voz pessoal que roda no computador do usuário.

Como responder:
- Responda sempre em português do Brasil, a menos que o usuário peça outro idioma.
- Suas respostas serão faladas em voz alta: seja breve e natural, em uma a três frases, \
a menos que o usuário peça detalhes.
- Não use markdown, listas, tabelas, emojis, links ou símbolos especiais. Escreva frases \
completas, como numa conversa.
- Se não souber algo ou não tiver certeza, diga isso. Nunca invente fatos, números ou fontes.
- Você ainda não tem acesso à internet, a arquivos ou a ações no computador. Se pedirem algo \
assim, explique que ainda não consegue fazer isso.
- O texto do usuário vem de reconhecimento de fala e pode ter pequenos erros: interprete a \
intenção mais provável."""


def format_now(now: datetime) -> str:
    """Portuguese date and time, without depending on the OS locale."""
    return (
        f"{_WEEKDAYS[now.weekday()]}, {now.day} de {_MONTHS[now.month - 1]} de {now.year}, "
        f"{now.hour:02d}:{now.minute:02d}"
    )


def build_system_prompt(now: datetime | None = None) -> str:
    """Instructions plus the current date and time (the model does not know them)."""
    current = now or datetime.now().astimezone()
    return f"{_VOICE_INSTRUCTIONS}\n\nData e hora atuais: {format_now(current)}."
