from __future__ import annotations

import pytest

from app.services.ai import TextDelta, ThinkingDelta
from app.services.ai.reasoning import ReasoningFilter


def run(pieces: list[str], *, starts_in_reasoning: bool = False) -> tuple[str, str, bool]:
    """Feed pieces; return (answer, reasoning, found_unopened_block)."""
    reasoning_filter = ReasoningFilter(starts_in_reasoning=starts_in_reasoning)
    deltas = [d for piece in pieces for d in reasoning_filter.feed(piece)]
    deltas += reasoning_filter.finish()
    answer = "".join(d.text for d in deltas if isinstance(d, TextDelta))
    thinking = "".join(d.text for d in deltas if isinstance(d, ThinkingDelta))
    return answer, thinking, reasoning_filter.found_unopened_block


def test_plain_answer_passes_through_unchanged() -> None:
    assert run(["Olá, ", "tudo bem?"]) == ("Olá, tudo bem?", "", False)


def test_plain_answer_is_not_delayed() -> None:
    assert ReasoningFilter().feed("Olá") == [TextDelta("Olá")]


def test_explicit_block_is_reasoning() -> None:
    answer, thinking, unopened = run(["<think>pensar", " mais</think>\n\nOlá!"])
    assert (answer, thinking, unopened) == ("Olá!", "pensar mais", False)


@pytest.mark.parametrize("split", range(1, 18))
def test_tags_split_across_pieces(split: int) -> None:
    text = "<think>abc</think>Olá"
    assert run([text[:split], text[split:]])[:2] == ("Olá", "abc")


def test_unopened_block_is_detected() -> None:
    # Reasoning-only template: the prompt opens the block, the model only closes it.
    answer, thinking, unopened = run(["Okay, the user asks", "...</think>\n\n", "Sou o Jarvis."])
    assert unopened
    # Pieces before the tag were already handed out; the piece with the tag is not.
    assert answer == "Okay, the user asksSou o Jarvis."
    assert thinking == "..."


def test_answer_property_drops_reasoning_already_handed_out() -> None:
    reasoning_filter = ReasoningFilter()
    reasoning_filter.feed("Okay, the user asks")
    reasoning_filter.feed("...</think>\n\nSou o ")
    reasoning_filter.feed("Jarvis.")
    reasoning_filter.finish()
    assert reasoning_filter.answer == "Sou o Jarvis."


def test_unopened_block_in_the_same_piece_is_separated() -> None:
    answer, thinking, unopened = run(["raciocínio</think>\n\nSou o Jarvis."])
    assert (answer, thinking, unopened) == ("Sou o Jarvis.", "raciocínio", True)


def test_learned_model_starts_in_reasoning() -> None:
    answer, thinking, unopened = run(
        ["Okay, the user", " asks...</think>", "\n\nSou o Jarvis."], starts_in_reasoning=True
    )
    assert (answer, thinking, unopened) == ("Sou o Jarvis.", "Okay, the user asks...", False)


def test_unfinished_reasoning_never_becomes_answer() -> None:
    assert run(["<think>sem fim <"]) == ("", "sem fim <", False)


def test_lone_less_than_sign_is_released_at_the_end() -> None:
    assert run(["2 <", " 3"])[0] == "2 < 3"
    assert run(["x <"])[0] == "x <"
