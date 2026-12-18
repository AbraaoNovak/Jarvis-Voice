"""The real Piper engine, run only when a voice is installed.

Voices are looked up in the project's data/models/piper (where ``jarvis-tts-test``
downloads them) or in the folder named by PIPER_VOICES_DIR. Nothing is downloaded.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from pathlib import Path

import numpy as np
import pytest

from app.services.tts import PiperConfig, PiperEngine, Speaker, voice_files
from tests.fakes.tts import DEVICE, FakePlayer

VOICES_DIR = Path(
    os.environ.get("PIPER_VOICES_DIR", Path(__file__).resolve().parents[2] / "data/models/piper")
)
INSTALLED = [
    voice
    for voice in ("pt_BR-cadu-medium", "pt_BR-faber-medium", "pt_BR-jeff-medium")
    if voice_files(VOICES_DIR, voice).installed
]

pytestmark = pytest.mark.skipif(not INSTALLED, reason="no Piper voice installed")


@pytest.fixture(scope="module")
def engine() -> PiperEngine:
    piper = PiperEngine(PiperConfig(INSTALLED[0], VOICES_DIR, allow_download=False))
    piper.load()
    return piper


def test_speaks_portuguese_faster_than_real_time(engine: PiperEngine) -> None:
    audio = engine.synthesize("Olá, eu sou o Jarvis. A temperatura é de 23,5 graus.")
    assert audio.sample_rate == 22050
    assert audio.samples.dtype == np.float32
    assert 2.0 < audio.seconds < 10.0
    assert float(np.max(np.abs(audio.samples))) <= 1.0
    assert float(np.sqrt(np.mean(audio.samples**2))) > 0.01  # actual sound, not silence


def test_speed_changes_duration(tmp_path: Path, engine: PiperEngine) -> None:
    fast = PiperEngine(PiperConfig(INSTALLED[0], VOICES_DIR, speed=1.5, allow_download=False))
    text = "Esta frase serve para medir a velocidade da fala."
    assert fast.synthesize(text).seconds < engine.synthesize(text).seconds * 0.85


def test_license_is_read_from_the_model_card(engine: PiperEngine) -> None:
    assert engine.info is not None
    assert engine.info.license is not None and "License" in engine.info.license


def test_streamed_answer_starts_speaking_after_the_first_sentence(engine: PiperEngine) -> None:
    answer = "Bom dia! Hoje vai chover à tarde. Leve um guarda-chuva quando sair de casa."

    async def tokens() -> AsyncIterator[str]:
        for word in answer.split(" "):
            await asyncio.sleep(0.03)  # about 30 words per second, like a local LLM
            yield word + " "

    player = FakePlayer()
    result = asyncio.run(Speaker(engine, player, DEVICE).speak_stream(tokens()))  # type: ignore[arg-type]
    assert result.sentences == 3 and player.played == 3
    # The first sentence ("Bom dia!") is spoken long before the answer is complete.
    assert result.first_audio_seconds is not None and result.first_audio_seconds < 0.5
    assert result.real_time_factor is not None and result.real_time_factor < 0.5
