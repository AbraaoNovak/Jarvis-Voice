"""Turns streamed answer text into speakable sentences.

Speaking sentence by sentence, as soon as each one is complete, cuts the wait
before the first spoken word to the time of the first sentence instead of the
whole answer.
"""

from __future__ import annotations

import re
import unicodedata

# A sentence ends at . ! ? or … (optionally repeated or followed by closing quotes or
# brackets), but only once the whitespace after it has arrived: "3.5" and "..." must not
# be cut while they are still streaming.
_BOUNDARY = re.compile(r"[.!?…]+[\"'\u201d\u2019)\]]*(?=\s)|\n+")
_WORD_BEFORE = re.compile(r"(\w+)\.$")
_ABBREVIATIONS = frozenset(
    {
        "sr",
        "sra",
        "srta",
        "dr",
        "dra",
        "prof",
        "profa",
        "av",
        "etc",
        "ex",
        "obs",
        "pág",
        "tel",
        "jr",
        "nº",
        "num",
        "vol",
        "cap",
        "fig",
        "aprox",
        "min",
        "máx",
        "mín",
        "vs",
    }
)
_SOFT_BREAK = re.compile(r"[,;:]\s")

_URL = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_MARKDOWN = re.compile(r"[*_`#>|~]+")
_LIST_MARK = re.compile(r"^\s*(?:[-•]|\d+[.)])\s+", re.MULTILINE)
_SPACES = re.compile(r"\s+")

DEFAULT_MAX_CHARACTERS = 220


class SentenceSplitter:
    """Feed text pieces in order; complete sentences come out as soon as they end.

    Sentences longer than ``max_characters`` are cut at a comma, or else at a space,
    so a long run-on does not delay speech.
    """

    def __init__(self, *, max_characters: int = DEFAULT_MAX_CHARACTERS) -> None:
        if max_characters < 20:
            raise ValueError("max_characters must be at least 20")
        self._max = max_characters
        self._buffer = ""

    def feed(self, text: str) -> list[str]:
        self._buffer += text
        sentences: list[str] = []
        while True:
            end = self._next_end()
            if end is None:
                break
            sentence, self._buffer = self._buffer[:end], self._buffer[end:]
            sentences.extend(_non_empty(sentence))
        return sentences

    def flush(self) -> list[str]:
        """The rest of the text, at the end of the answer."""
        rest, self._buffer = self._buffer, ""
        return _non_empty(rest)

    def _next_end(self) -> int | None:
        search_from = 0
        while match := _BOUNDARY.search(self._buffer, search_from):
            if not _is_abbreviation(self._buffer[: match.end()]):
                return match.end()
            search_from = match.end()
        if len(self._buffer) > self._max:
            return _soft_cut(self._buffer, self._max)
        return None


def _is_abbreviation(text: str) -> bool:
    """True if ``text`` ends in an abbreviation or an initial ("Dr.", "J.")."""
    match = _WORD_BEFORE.search(text)
    if match is None:
        return False
    word = match[1]
    return word.lower() in _ABBREVIATIONS or (len(word) == 1 and word.isupper())


def _soft_cut(text: str, limit: int) -> int:
    breaks = [m.end() for m in _SOFT_BREAK.finditer(text, 0, limit)]
    if breaks:
        return breaks[-1]
    space = text.rfind(" ", 0, limit)
    return space + 1 if space > 0 else limit


def _non_empty(sentence: str) -> list[str]:
    stripped = sentence.strip()
    return [stripped] if stripped else []


def clean_for_speech(text: str) -> str:
    """Remove what should not be read aloud: links, markdown, emojis, list marks.

    Returns an empty string when nothing speakable is left.
    """
    text = _URL.sub("o link", text)
    text = _LIST_MARK.sub("", text)
    text = _MARKDOWN.sub(" ", text)
    text = "".join(
        char
        for char in text
        if unicodedata.category(char) not in {"So", "Cc", "Cf", "Cs", "Co"} or char in "\n\t"
    )
    text = _SPACES.sub(" ", text).strip()
    return text if any(char.isalnum() for char in text) else ""
