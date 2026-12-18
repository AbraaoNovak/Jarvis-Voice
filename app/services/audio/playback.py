"""Playback on a chosen output device, interruptible from another thread."""

from __future__ import annotations

import threading

import numpy as np

from app.services.audio.backend import AudioBackend, AudioBlock
from app.services.audio.devices import AudioDevice
from app.services.audio.dsp import Samples, resample

DEFAULT_BLOCK_MS = 20
# Extra wait beyond the clip length before giving up on a stuck driver.
FINISH_GRACE_SECONDS = 5.0
# How long a new clip waits for an interrupted one to release the device.
BUSY_WAIT_SECONDS = 1.0


class Player:
    """Plays one clip at a time. ``play`` blocks; ``stop`` may be called from any thread."""

    def __init__(
        self,
        backend: AudioBackend,
        *,
        block_ms: int = DEFAULT_BLOCK_MS,
        busy_wait_seconds: float = BUSY_WAIT_SECONDS,
    ) -> None:
        self._backend = backend
        self._busy_wait_seconds = busy_wait_seconds
        self._block_ms = block_ms
        self._stop_requested = threading.Event()
        self._busy = threading.Lock()

    def stop(self) -> None:
        self._stop_requested.set()

    def play(
        self,
        samples: Samples,
        sample_rate: float,
        device: AudioDevice,
        *,
        volume: float = 1.0,
    ) -> bool:
        """Play mono ``samples``. Returns True if it finished, False if stopped."""
        if not 0.0 <= volume <= 1.0:
            raise ValueError("volume must be between 0.0 and 1.0")
        if device.max_output_channels <= 0:
            raise ValueError(f"{device.name!r} is not an output device")
        # A stopped clip finishes within one block: wait for it instead of failing,
        # so an answer can start right after the previous one was interrupted.
        if not self._busy.acquire(timeout=self._busy_wait_seconds):
            raise RuntimeError("already playing")
        try:
            return self._play(samples, sample_rate, device, volume)
        finally:
            self._busy.release()

    def _play(
        self, samples: Samples, sample_rate: float, device: AudioDevice, volume: float
    ) -> bool:
        self._stop_requested.clear()
        device_rate = device.default_sample_rate
        data = np.clip(resample(samples, sample_rate, device_rate) * volume, -1.0, 1.0)
        position = 0
        finished = threading.Event()

        def fill(outdata: AudioBlock) -> bool:
            nonlocal position
            if self._stop_requested.is_set():
                outdata.fill(0.0)
                return False
            chunk = data[position : position + len(outdata)]
            outdata[: chunk.size] = chunk[:, np.newaxis]  # same signal on every channel
            outdata[chunk.size :] = 0.0
            position += chunk.size
            return bool(position < data.size)

        stream = self._backend.open_output(
            device=device.index,
            sample_rate=device_rate,
            channels=device.max_output_channels,
            block_size=max(1, int(device_rate * self._block_ms / 1000)),
            callback=fill,
            on_finished=finished.set,
        )
        try:
            stream.start()
            finished.wait(timeout=data.size / device_rate + FINISH_GRACE_SECONDS)
        finally:
            stream.close()
        return not self._stop_requested.is_set()
