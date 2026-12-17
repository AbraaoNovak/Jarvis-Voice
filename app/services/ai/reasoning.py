"""Separates a model's written reasoning from its answer, while streaming.

Some models write their reasoning in the answer text instead of the separate
field the server offers:

* ``<think>…</think>`` blocks, opened and closed by the model;
* only ``</think>``, when the chat template opens the block in the prompt
  (reasoning-only models do this even when asked not to reason).

The second form cannot be recognized before the closing tag arrives: text
streamed before it was already handed out as answer. The filter reports it in
``found_unopened_block`` so the caller can start the next answer of that model
in reasoning mode. Reasoning must never be spoken or stored as the answer.
"""

from __future__ import annotations

from app.services.ai.base import TextDelta, ThinkingDelta

OPEN_TAG = "<think>"
CLOSE_TAG = "</think>"

Delta = TextDelta | ThinkingDelta


class ReasoningFilter:
    def __init__(self, *, starts_in_reasoning: bool = False) -> None:
        self._reasoning = starts_in_reasoning
        self._pending = ""  # a possible partial tag, held until the next piece
        self._strip_leading_space = True
        self._answer: list[str] = []
        self.found_unopened_block = False

    @property
    def answer(self) -> str:
        """The answer so far, without reasoning (even reasoning already handed out)."""
        return "".join(self._answer).strip()

    def feed(self, text: str) -> list[Delta]:
        buffer, self._pending = self._pending + text, ""
        deltas: list[Delta] = []
        while buffer:
            tags = (CLOSE_TAG,) if self._reasoning else (OPEN_TAG, CLOSE_TAG)
            found = [(buffer.find(tag), tag) for tag in tags if tag in buffer]
            if not found:
                keep = _partial_tag_length(buffer, tags)
                self._emit(deltas, buffer[: len(buffer) - keep], reasoning=self._reasoning)
                self._pending = buffer[len(buffer) - keep :]
                break
            index, tag = min(found)
            if tag == OPEN_TAG:
                self._emit(deltas, buffer[:index], reasoning=False)
                self._reasoning = True
            else:
                if not self._reasoning:
                    self.found_unopened_block = True
                    self._answer.clear()  # it was all reasoning
                self._emit(deltas, buffer[:index], reasoning=True)
                self._reasoning = False
                self._strip_leading_space = True
            buffer = buffer[index + len(tag) :]
        return deltas

    def finish(self) -> list[Delta]:
        """Release whatever is held at the end of the stream."""
        rest, self._pending = self._pending, ""
        deltas: list[Delta] = []
        self._emit(deltas, rest, reasoning=self._reasoning)
        return deltas

    def _emit(self, deltas: list[Delta], text: str, *, reasoning: bool) -> None:
        if reasoning:
            if text:
                deltas.append(ThinkingDelta(text))
            return
        if self._strip_leading_space:
            text = text.lstrip()
            if text:
                self._strip_leading_space = False
        if text:
            self._answer.append(text)
            deltas.append(TextDelta(text))


def _partial_tag_length(buffer: str, tags: tuple[str, ...]) -> int:
    """Length of the longest end of ``buffer`` that could be the start of a tag."""
    for length in range(min(len(buffer), max(map(len, tags)) - 1), 0, -1):
        if any(tag.startswith(buffer[-length:]) for tag in tags):
            return length
    return 0
