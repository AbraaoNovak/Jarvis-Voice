"""The only module that touches ``sounddevice`` (PortAudio).

Everything else depends on the ``AudioBackend`` protocol, so tests run with a
fake backend and machines without PortAudio can still import the package.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np
import numpy.typing as npt

from app.services.audio.errors import AudioStreamError, AudioUnavailableError

AudioBlock = npt.NDArray[np.float32]

# (block of shape [frames, channels], True if the driver reported an over/underflow)
InputCallback = Callable[[AudioBlock, bool], None]
# Fills ``outdata`` in place; returns False after writing the final block.
OutputCallback = Callable[[AudioBlock], bool]


@dataclass(frozen=True)
class HostApi:
    index: int
    name: str
    default_input: int
    default_output: int


@dataclass(frozen=True)
class RawDevice:
    index: int
    name: str
    host_api: int
    max_input_channels: int
    max_output_channels: int
    default_sample_rate: float


class AudioStream(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def close(self) -> None: ...


class AudioBackend(Protocol):
    def host_apis(self) -> list[HostApi]: ...
    def devices(self) -> list[RawDevice]: ...
    def open_input(
        self,
        *,
        device: int,
        sample_rate: float,
        channels: int,
        block_size: int,
        callback: InputCallback,
    ) -> AudioStream: ...
    def open_output(
        self,
        *,
        device: int,
        sample_rate: float,
        channels: int,
        block_size: int,
        callback: OutputCallback,
        on_finished: Callable[[], None],
    ) -> AudioStream: ...


class _GuardedStream:
    """Translates PortAudio exceptions into ``AudioStreamError``."""

    def __init__(self, stream: Any, error_type: type[Exception]) -> None:
        self._stream = stream
        self._error_type = error_type

    def _call(self, method: str) -> None:
        try:
            getattr(self._stream, method)()
        except self._error_type as exc:
            raise AudioStreamError(f"Falha no dispositivo de áudio: {exc}") from exc

    def start(self) -> None:
        self._call("start")

    def stop(self) -> None:
        self._call("stop")

    def close(self) -> None:
        self._call("close")


class SoundDeviceBackend:
    """``AudioBackend`` implemented with the ``sounddevice`` module."""

    def __init__(self, sd: Any) -> None:
        self._sd = sd

    def host_apis(self) -> list[HostApi]:
        return [
            HostApi(
                index=index,
                name=str(api["name"]),
                default_input=int(api["default_input_device"]),
                default_output=int(api["default_output_device"]),
            )
            for index, api in enumerate(self._sd.query_hostapis())
        ]

    def devices(self) -> list[RawDevice]:
        return [
            RawDevice(
                index=int(dev["index"]),
                name=str(dev["name"]),
                host_api=int(dev["hostapi"]),
                max_input_channels=int(dev["max_input_channels"]),
                max_output_channels=int(dev["max_output_channels"]),
                default_sample_rate=float(dev["default_samplerate"]),
            )
            for dev in self._sd.query_devices()
        ]

    def _extra_settings(self, device: int) -> Any:
        # WASAPI shared mode only accepts the mixer's format; let Windows convert
        # if the requested channels or rate ever differ from it.
        host_api = self._sd.query_hostapis(self._sd.query_devices(device)["hostapi"])
        if "WASAPI" in str(host_api["name"]):
            return self._sd.WasapiSettings(auto_convert=True)
        return None

    def open_input(
        self,
        *,
        device: int,
        sample_rate: float,
        channels: int,
        block_size: int,
        callback: InputCallback,
    ) -> AudioStream:
        def _callback(indata: AudioBlock, _frames: int, _time: Any, status: Any) -> None:
            callback(indata, bool(status))

        try:
            stream = self._sd.InputStream(
                device=device,
                samplerate=sample_rate,
                channels=channels,
                blocksize=block_size,
                dtype="float32",
                callback=_callback,
                extra_settings=self._extra_settings(device),
            )
        except self._sd.PortAudioError as exc:
            raise AudioStreamError(f"Não foi possível abrir o microfone: {exc}") from exc
        return _GuardedStream(stream, self._sd.PortAudioError)

    def open_output(
        self,
        *,
        device: int,
        sample_rate: float,
        channels: int,
        block_size: int,
        callback: OutputCallback,
        on_finished: Callable[[], None],
    ) -> AudioStream:
        stop_signal = self._sd.CallbackStop

        def _callback(outdata: AudioBlock, _frames: int, _time: Any, _status: Any) -> None:
            if not callback(outdata):
                raise stop_signal  # PortAudio still plays this last block

        try:
            stream = self._sd.OutputStream(
                device=device,
                samplerate=sample_rate,
                channels=channels,
                blocksize=block_size,
                dtype="float32",
                callback=_callback,
                finished_callback=on_finished,
                extra_settings=self._extra_settings(device),
            )
        except self._sd.PortAudioError as exc:
            raise AudioStreamError(f"Não foi possível abrir a saída de áudio: {exc}") from exc
        return _GuardedStream(stream, self._sd.PortAudioError)


def load_backend() -> AudioBackend:
    """Load PortAudio lazily. Raises ``AudioUnavailableError`` with a helpful message."""
    try:
        sd = importlib.import_module("sounddevice")
    except (ImportError, OSError) as exc:
        raise AudioUnavailableError(
            "Biblioteca de áudio (PortAudio) indisponível. No Windows ela vem com o "
            "pacote sounddevice; rode 'uv sync'. No Linux instale 'libportaudio2'."
        ) from exc
    return SoundDeviceBackend(sd)
