"""In-memory text-to-speech pieces: a voice, a player and Piper's loader."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt

from app.services.audio import AudioDevice
from app.services.tts import SpeechAudio, TtsError, voice_files

DEVICE = AudioDevice(
    index=4,
    name="Alto-falantes",
    host_api="Windows WASAPI",
    max_input_channels=0,
    max_output_channels=2,
    default_sample_rate=48000.0,
    is_default_input=False,
    is_default_output=True,
)


class FakeTts:
    def __init__(self, fail_on: str | None = None, delay: float = 0.0) -> None:
        self.fail_on = fail_on
        self.delay = delay
        self.texts: list[str] = []
        self.speeds: list[float] = []

    def load(self) -> None:
        return None

    def synthesize(self, text: str, speed: float = 1.0) -> SpeechAudio:
        time.sleep(self.delay)
        self.texts.append(text)
        self.speeds.append(speed)
        if self.fail_on and self.fail_on in text:
            raise TtsError("voz quebrada")
        return SpeechAudio(np.full(2205, 0.1, np.float32), 22050)  # 0.1 s


class FakePlayer:
    """Plays instantly unless ``hold`` is set; then it waits until stopped."""

    def __init__(self, on_play: Callable[[int], None] | None = None) -> None:
        self.played = 0
        self.on_play = on_play
        self.hold = False
        self.volumes: list[float] = []
        self._stopped = threading.Event()

    def stop(self) -> None:
        self._stopped.set()

    def play(self, samples: object, rate: float, device: AudioDevice, *, volume: float) -> bool:
        self._stopped.clear()
        self.played += 1
        self.volumes.append(volume)
        if self.on_play:
            self.on_play(self.played)
        if self.hold:
            return not self._stopped.wait(timeout=5)
        return True


VOICE = "pt_BR-faber-medium"


@dataclass
class FakeChunk:
    audio_float_array: npt.NDArray[np.float32]
    sample_rate: int = 22050


class FakeVoice:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[tuple[str, float]] = []

    def synthesize(self, text: str, length_scale: float) -> Iterable[FakeChunk]:
        self.calls.append((text, length_scale))
        if self.fail and text != "Olá.":
            raise RuntimeError("onnx exploded")
        if not any(char.isalnum() for char in text):
            return []
        # one chunk per sentence, like Piper
        return [FakeChunk(np.full(100, 0.1, np.float32)) for _ in text.split(". ")]


class Loader:
    def __init__(self, voice: FakeVoice | None = None, fail: bool = False) -> None:
        self.voice = voice or FakeVoice()
        self.fail = fail
        self.loads = 0

    def __call__(self, model: Path, config: Path) -> FakeVoice:
        self.loads += 1
        if self.fail:
            raise ValueError("bad onnx")
        assert model.name == f"{VOICE}.onnx" and config.name == f"{VOICE}.onnx.json"
        return self.voice


def install(voices_dir: Path, card: str = "* License: CC-BY-4.0") -> None:
    files = voice_files(voices_dir, VOICE)
    files.model.parent.mkdir(parents=True)
    files.model.write_bytes(b"onnx")
    files.config.write_text("{}")
    files.card.write_text(card)
