from __future__ import annotations

import pytest

from app.services.tts import SentenceSplitter, clean_for_speech


def split(pieces: list[str], **kwargs: int) -> list[str]:
    splitter = SentenceSplitter(**kwargs)
    return [s for piece in pieces for s in splitter.feed(piece)] + splitter.flush()


def test_sentence_comes_out_as_soon_as_it_ends() -> None:
    splitter = SentenceSplitter()
    assert splitter.feed("Olá, Abraão") == []
    assert splitter.feed("! Tudo") == ["Olá, Abraão!"]
    assert splitter.feed(" bem?") == []  # the space after "?" has not arrived yet
    assert splitter.flush() == ["Tudo bem?"]


@pytest.mark.parametrize(
    ("pieces", "expected"),
    [
        (["A temperatura é 3", ".5 graus. Ok."], ["A temperatura é 3.5 graus.", "Ok."]),
        (["Bem... ", "talvez."], ["Bem...", "talvez."]),
        (["O Dr. Silva chegou. Sim."], ["O Dr. Silva chegou.", "Sim."]),
        (["Falei com J. Souza hoje. Certo."], ["Falei com J. Souza hoje.", "Certo."]),
        (['Ele disse "pronto." Depois saiu.'], ['Ele disse "pronto."', "Depois saiu."]),
        (["Primeira linha\nSegunda linha"], ["Primeira linha", "Segunda linha"]),
        (["Sério?! Sim."], ["Sério?!", "Sim."]),
        (["Estou no carro. Já chego."], ["Estou no carro.", "Já chego."]),
    ],
)
def test_sentence_boundaries(pieces: list[str], expected: list[str]) -> None:
    assert split(pieces) == expected


def test_every_split_point_gives_the_same_sentences() -> None:
    text = "Olá! O Dr. Silva mede 1.80 m. Tudo certo? Sim."
    expected = ["Olá!", "O Dr. Silva mede 1.80 m.", "Tudo certo?", "Sim."]
    for cut in range(1, len(text)):
        assert split([text[:cut], text[cut:]]) == expected, cut


def test_long_sentence_is_cut_at_a_comma() -> None:
    text = "Primeiro eu vou falar de uma coisa bem comprida, depois de outra coisa qualquer"
    sentences = split([text], max_characters=60)
    assert sentences[0] == "Primeiro eu vou falar de uma coisa bem comprida,"
    assert " ".join(sentences) == text


def test_long_sentence_without_commas_is_cut_at_a_space() -> None:
    sentences = split(["palavra " * 20], max_characters=30)
    assert all(len(s) <= 30 for s in sentences)
    assert " ".join(sentences).split() == ["palavra"] * 20


def test_blank_text_gives_nothing() -> None:
    assert split(["   ", "\n\n"]) == []


def test_invalid_limit() -> None:
    with pytest.raises(ValueError):
        SentenceSplitter(max_characters=5)


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("**Atenção**: use `jarvis-chat`.", "Atenção : use jarvis-chat ."),
        ("Veja https://example.com/a?b=1 agora.", "Veja o link agora."),
        ("- primeiro item", "primeiro item"),
        ("Tudo certo 👍🙂", "Tudo certo"),
        ("Linha\x00com\x1bcontrole", "Linhacomcontrole"),
        ("🙂 ... !!", ""),
        ("# Título", "Título"),
    ],
)
def test_clean_for_speech(text: str, spoken: str) -> None:
    assert clean_for_speech(text) == spoken
