from __future__ import annotations

import threading
from pathlib import Path

import numpy as np
import pytest

from app.services.tts import PiperConfig, PiperEngine, TtsError, VoiceNotFoundError, voice_files
from tests.fakes.tts import VOICE, FakeVoice, Loader, install


def no_download(*_args: object) -> str:
    raise AssertionError("should not download")


def test_load_warms_up_and_reports_the_license(tmp_path: Path) -> None:
    install(tmp_path)
    loader = Loader()
    engine = PiperEngine(PiperConfig(VOICE, tmp_path), voice_loader=loader, downloader=no_download)
    info = engine.load()
    assert (info.engine, info.voice, info.device, info.sample_rate) == (
        "piper",
        VOICE,
        "cpu",
        22050,
    )
    assert info.license == "License: CC-BY-4.0"
    assert loader.voice.calls == [("Olá.", 1.0)]
    assert engine.load() is info and loader.loads == 1


def test_missing_voice_is_downloaded_with_notice(tmp_path: Path) -> None:
    notices: list[str] = []

    def hub(repo_id: str, filename: str, revision: str, local_dir: Path) -> str:
        path = local_dir / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
        return str(path)

    engine = PiperEngine(
        PiperConfig(VOICE, tmp_path),
        voice_loader=Loader(),
        downloader=hub,
        on_download=notices.append,
    )
    engine.load()
    assert notices == [VOICE]
    assert voice_files(tmp_path, VOICE).installed


def test_missing_voice_without_download_permission(tmp_path: Path) -> None:
    engine = PiperEngine(PiperConfig(VOICE, tmp_path, allow_download=False), voice_loader=Loader())
    with pytest.raises(VoiceNotFoundError, match="não está instalada"):
        engine.load()


def test_broken_voice_files_give_a_friendly_error(tmp_path: Path) -> None:
    install(tmp_path)
    engine = PiperEngine(PiperConfig(VOICE, tmp_path), voice_loader=Loader(fail=True))
    with pytest.raises(TtsError, match="apague a pasta da voz"):
        engine.load()


def test_synthesize_joins_chunks_and_applies_speed(tmp_path: Path) -> None:
    install(tmp_path)
    loader = Loader()
    engine = PiperEngine(PiperConfig(VOICE, tmp_path), voice_loader=loader)
    audio = engine.synthesize("  Uma frase. Outra frase.  ", speed=1.25)
    assert audio.samples.dtype == np.float32
    assert audio.samples.size == 200 and audio.sample_rate == 22050
    assert audio.seconds == pytest.approx(200 / 22050)
    assert loader.voice.calls[-1] == ("Uma frase. Outra frase.", 0.8)


def test_nothing_speakable_gives_empty_audio(tmp_path: Path) -> None:
    install(tmp_path)
    engine = PiperEngine(PiperConfig(VOICE, tmp_path), voice_loader=Loader())
    assert engine.synthesize("...").samples.size == 0


def test_synthesis_failure_is_a_tts_error(tmp_path: Path) -> None:
    install(tmp_path)
    engine = PiperEngine(PiperConfig(VOICE, tmp_path), voice_loader=Loader(FakeVoice(fail=True)))
    with pytest.raises(TtsError, match="Falha ao sintetizar"):
        engine.synthesize("Oi")


def test_concurrent_first_use_loads_once(tmp_path: Path) -> None:
    install(tmp_path)
    loader = Loader()
    engine = PiperEngine(PiperConfig(VOICE, tmp_path), voice_loader=loader)
    threads = [threading.Thread(target=engine.synthesize, args=("Oi",)) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert loader.loads == 1


@pytest.mark.parametrize("speed", [0.4, 2.5])
def test_invalid_speed(tmp_path: Path, speed: float) -> None:
    install(tmp_path)
    engine = PiperEngine(PiperConfig(VOICE, tmp_path), voice_loader=Loader())
    with pytest.raises(ValueError):
        engine.synthesize("Oi", speed=speed)
