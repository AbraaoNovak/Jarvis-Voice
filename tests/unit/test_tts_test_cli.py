from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pytest

from app.diagnostics import tts_test
from app.services.tts import PiperConfig, PiperEngine, TtsEngineInfo
from tests.fakes.tts import VOICE, Loader, install


def test_voice_argument() -> None:
    assert tts_test.voice_argument("pt_BR-cadu-medium") == "pt_BR-cadu-medium"
    with pytest.raises(argparse.ArgumentTypeError):
        tts_test.voice_argument("../segredo")


def test_describe_warns_when_license_is_unknown() -> None:
    info = TtsEngineInfo("piper", VOICE, "cpu", 22050, 1.5, None)
    assert "confira antes de usar a voz" in tts_test.describe(info)


def test_synthesize_text_skips_unspeakable_sentences(tmp_path: Path) -> None:
    install(tmp_path)
    loader = Loader()
    engine = PiperEngine(PiperConfig(VOICE, tmp_path), voice_loader=loader)
    audio, seconds = tts_test.synthesize_text(engine, "Olá! 🙂 Tudo **bem**? ...")
    assert [text for text, _ in loader.voice.calls[1:]] == ["Olá!", "Tudo bem ?"]
    assert audio.samples.size == 200 and audio.sample_rate == 22050 and seconds >= 0


def test_invalid_arguments_exit_before_loading(capsys: pytest.CaptureFixture[str]) -> None:
    for argv in (["--text", "   "], ["--speed", "3"], ["--voice", "x"]):
        with pytest.raises(SystemExit) as exit_info:
            tts_test.main(argv)
        assert exit_info.value.code == 2
    capsys.readouterr()


def test_wav_is_written(tmp_path: Path) -> None:
    from app.services.audio.wav import write_wav

    path = tmp_path / "a.wav"
    write_wav(path, np.zeros(2205, np.float32), 22050)
    import wave

    with wave.open(str(path)) as wav:
        assert (wav.getframerate(), wav.getnframes(), wav.getnchannels()) == (22050, 2205, 1)
