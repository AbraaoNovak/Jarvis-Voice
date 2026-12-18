from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator

import pytest

from app.services.tts import Speaker, SpeechAudio, TtsError
from tests.fakes.tts import DEVICE, FakePlayer, FakeTts


async def stream(*pieces: str) -> AsyncIterator[str]:
    for piece in pieces:
        await asyncio.sleep(0)
        yield piece


def make(
    tts: FakeTts | None = None, player: FakePlayer | None = None
) -> tuple[Speaker, FakeTts, FakePlayer]:
    tts = tts or FakeTts()
    player = player or FakePlayer()
    return Speaker(tts, player, DEVICE, volume=0.5), tts, player  # type: ignore[arg-type]


def test_speaks_each_sentence_in_order() -> None:
    speaker, tts, player = make()
    result = asyncio.run(speaker.speak_stream(stream("Olá, Abra", "ão! Tudo ", "bem? **Sim**.")))
    assert tts.texts == ["Olá, Abraão!", "Tudo bem?", "Sim ."]
    assert player.played == 3 and player.volumes == [0.5] * 3
    assert result.sentences == 3 and not result.interrupted
    assert result.audio_seconds == pytest.approx(0.3)
    assert result.first_audio_seconds is not None
    assert result.real_time_factor is not None


def test_unspeakable_sentences_are_skipped() -> None:
    speaker, tts, player = make()
    result = asyncio.run(speaker.speak("🙂 ... Ok."))
    assert tts.texts == ["Ok."] and player.played == 1 and result.sentences == 1


def test_empty_answer_says_nothing() -> None:
    speaker, _tts, player = make()
    result = asyncio.run(speaker.speak_stream(stream()))
    assert player.played == 0
    assert result.first_audio_seconds is None and result.real_time_factor is None


def test_stop_during_playback_drops_the_rest() -> None:
    player = FakePlayer()
    player.hold = True
    speaker, tts, _ = make(player=player)

    async def scenario() -> object:
        text = " ".join(f"Frase {n}." for n in range(20))
        task = asyncio.create_task(speaker.speak(text))
        while player.played == 0:
            await asyncio.sleep(0.01)
        speaker.stop()
        return await task

    result = asyncio.run(scenario())
    assert result.interrupted  # type: ignore[attr-defined]
    assert player.played == 1
    # Synthesis runs ahead by at most the queue (4), plus one being played and one
    # waiting to enter the queue; then the producer is cancelled.
    assert len(tts.texts) <= 6


def test_stop_between_sentences_plays_nothing_more() -> None:
    speaker, _tts, player = make()
    player.on_play = lambda count: speaker.stop() if count == 1 else None
    result = asyncio.run(speaker.speak("Um. Dois. Três."))
    assert player.played == 1 and result.interrupted


def test_next_answer_after_stop_is_spoken() -> None:
    speaker, _tts, player = make()
    speaker.stop()
    result = asyncio.run(speaker.speak("Oi."))
    assert player.played == 1 and not result.interrupted


def test_voice_error_reaches_the_caller() -> None:
    speaker, _tts, _player = make(FakeTts(fail_on="Dois"))
    with pytest.raises(TtsError, match="voz quebrada"):
        asyncio.run(speaker.speak("Um. Dois. Três."))


def test_text_source_error_reaches_the_caller() -> None:
    async def broken() -> AsyncIterator[str]:
        yield "Um. "
        raise ConnectionError("llm caiu")

    speaker, _tts, _player = make()
    with pytest.raises(ConnectionError, match="llm caiu"):
        asyncio.run(speaker.speak_stream(broken()))


def test_cancelling_the_task_stops_playback() -> None:
    player = FakePlayer()
    player.hold = True
    speaker, _tts, _ = make(player=player)

    async def scenario() -> None:
        task = asyncio.create_task(speaker.speak("Um. Dois."))
        while player.played == 0:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    started = time.perf_counter()
    asyncio.run(scenario())
    assert time.perf_counter() - started < 2  # the held clip was stopped, not waited out


def test_synthesis_runs_ahead_of_playback() -> None:
    order: list[str] = []
    tts = FakeTts(delay=0.01)
    original = tts.synthesize

    def synthesize(text: str, speed: float = 1.0) -> SpeechAudio:
        audio = original(text, speed)
        order.append(f"tts:{text}")
        return audio

    tts.synthesize = synthesize  # type: ignore[method-assign]
    player = FakePlayer(on_play=lambda count: (order.append(f"play:{count}"), time.sleep(0.05)))
    speaker, _, _ = make(tts, player)
    asyncio.run(speaker.speak("Um. Dois."))
    # "Dois." was synthesized while "Um." was still playing.
    assert order.index("tts:Dois.") < order.index("play:2")


def test_invalid_queue_size() -> None:
    with pytest.raises(ValueError):
        Speaker(FakeTts(), FakePlayer(), DEVICE, queue_size=0)  # type: ignore[arg-type]


def test_pause_goes_between_sentences_only() -> None:
    player = FakePlayer()
    lengths: list[int] = []
    player.on_play = lambda _count: None
    original = player.play

    def play(samples: object, rate: float, device: object, *, volume: float) -> bool:
        lengths.append(len(samples))  # type: ignore[arg-type]
        return original(samples, rate, device, volume=volume)  # type: ignore[arg-type]

    player.play = play  # type: ignore[method-assign]
    speaker = Speaker(FakeTts(), player, DEVICE, pause_seconds=0.5)  # type: ignore[arg-type]
    result = asyncio.run(speaker.speak("Um. Dois. Três."))
    # 0.1 s of speech each; half a second of silence before the 2nd and the 3rd.
    assert lengths == [2205, 2205 + 11025, 2205 + 11025]
    assert result.audio_seconds == pytest.approx(0.3 + 1.0)


def test_speed_reaches_the_voice() -> None:
    tts = FakeTts()
    speaker = Speaker(tts, FakePlayer(), DEVICE, speed=1.3)  # type: ignore[arg-type]
    asyncio.run(speaker.speak("Um. Dois."))
    assert tts.speeds == [1.3, 1.3]


def test_new_voice_and_style_wait_for_the_next_answer() -> None:
    first, second = FakeTts(), FakeTts()
    player = FakePlayer()
    speaker = Speaker(first, player, DEVICE)  # type: ignore[arg-type]

    def change_mid_answer(count: int) -> None:
        if count == 1:
            speaker.use_voice(second)  # type: ignore[arg-type]
            speaker.set_style(1.5, 0.0)

    player.on_play = change_mid_answer
    asyncio.run(speaker.speak("Um. Dois. Três."))
    assert first.texts == ["Um.", "Dois.", "Três."] and second.texts == []
    assert first.speeds == [1.0, 1.0, 1.0]

    asyncio.run(speaker.speak("Quatro."))
    assert second.texts == ["Quatro."] and second.speeds == [1.5]


@pytest.mark.parametrize(("speed", "pause"), [(0.4, 0.2), (2.1, 0.2), (1.0, -0.1), (1.0, 1.5)])
def test_invalid_style(speed: float, pause: float) -> None:
    speaker, _tts, _player = make()
    with pytest.raises(ValueError):
        speaker.set_style(speed, pause)
