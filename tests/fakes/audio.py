"""In-memory ``AudioBackend`` that behaves like PortAudio, without hardware."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from app.services.audio.backend import (
    AudioBlock,
    HostApi,
    InputCallback,
    OutputCallback,
    RawDevice,
)
from app.services.audio.errors import AudioStreamError

WASAPI = HostApi(index=1, name="Windows WASAPI", default_input=3, default_output=4)
MME = HostApi(index=0, name="MME", default_input=0, default_output=1)

# The same two physical devices, listed once per host API as Windows does.
DEFAULT_DEVICES = [
    RawDevice(0, "Microfone (Realtek(R) Audio", 0, 2, 0, 44100.0),  # MME truncates names
    RawDevice(1, "Alto-falantes (Realtek(R) Aud", 0, 0, 2, 44100.0),
    RawDevice(2, "Headset USB", 1, 1, 0, 48000.0),
    RawDevice(3, "Microfone (Realtek(R) Audio)", 1, 2, 0, 48000.0),
    RawDevice(4, "Alto-falantes (Realtek(R) Audio)", 1, 0, 2, 48000.0),
]


@dataclass
class FakeInputStream:
    callback: InputCallback
    blocks: list[AudioBlock]
    errors: list[bool]
    fail_on_start: bool = False
    closed: bool = False

    def start(self) -> None:
        if self.fail_on_start:
            raise AudioStreamError("device busy")
        for index, block in enumerate(self.blocks):
            self.callback(block, self.errors[index] if index < len(self.errors) else False)

    def stop(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


@dataclass
class FakeOutputStream:
    callback: OutputCallback
    on_finished: Callable[[], None]
    channels: int
    block_size: int
    before_block: Callable[[int], None] | None
    played: list[AudioBlock] = field(default_factory=list)
    closed: bool = False

    def start(self) -> None:
        for index in range(100_000):  # safety bound
            if self.before_block is not None:
                self.before_block(index)
            out = np.full((self.block_size, self.channels), np.nan, dtype=np.float32)
            keep_going = self.callback(out)
            self.played.append(out.copy())
            if not keep_going:
                break
        self.on_finished()

    def stop(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


@dataclass
class FakeBackend:
    apis: list[HostApi] = field(default_factory=lambda: [MME, WASAPI])
    raw_devices: list[RawDevice] = field(default_factory=lambda: list(DEFAULT_DEVICES))
    input_blocks: list[AudioBlock] = field(default_factory=list)
    input_errors: list[bool] = field(default_factory=list)
    fail_on_start: bool = False
    before_output_block: Callable[[int], None] | None = None
    inputs_opened: list[dict[str, object]] = field(default_factory=list)
    outputs: list[FakeOutputStream] = field(default_factory=list)
    last_input: FakeInputStream | None = None

    def host_apis(self) -> list[HostApi]:
        return self.apis

    def devices(self) -> list[RawDevice]:
        return self.raw_devices

    def open_input(
        self,
        *,
        device: int,
        sample_rate: float,
        channels: int,
        block_size: int,
        callback: InputCallback,
    ) -> FakeInputStream:
        self.inputs_opened.append(
            {"device": device, "sample_rate": sample_rate, "channels": channels}
        )
        self.last_input = FakeInputStream(
            callback, self.input_blocks, self.input_errors, self.fail_on_start
        )
        return self.last_input

    def open_output(
        self,
        *,
        device: int,
        sample_rate: float,
        channels: int,
        block_size: int,
        callback: OutputCallback,
        on_finished: Callable[[], None],
    ) -> FakeOutputStream:
        stream = FakeOutputStream(
            callback, on_finished, channels, block_size, self.before_output_block
        )
        self.outputs.append(stream)
        return stream


def sine(
    frequency: float, sample_rate: float, seconds: float, amplitude: float = 0.5
) -> np.ndarray:
    t = np.arange(int(sample_rate * seconds)) / sample_rate
    return (amplitude * np.sin(2 * np.pi * frequency * t)).astype(np.float32)


def as_blocks(mono: np.ndarray, block_size: int, channels: int = 2) -> list[AudioBlock]:
    """Split a mono signal into ``[frames, channels]`` blocks like a driver would."""
    stereo = np.repeat(mono[:, np.newaxis], channels, axis=1).astype(np.float32)
    return [stereo[i : i + block_size] for i in range(0, len(stereo), block_size)]
