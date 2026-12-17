"""Push-to-talk microphone capture.

Audio stays in memory only: nothing is written to disk. The device is opened in
its native format (what WASAPI shared mode expects) and converted afterwards to
16 kHz mono float32, the format speech recognition uses.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from app.services.audio.backend import AudioBackend, AudioBlock, AudioStream
from app.services.audio.devices import AudioDevice
from app.services.audio.dsp import (
    AudioLevel,
    Samples,
    clipped_ratio,
    measure_level,
    resample,
    to_mono,
)
from app.services.audio.errors import AudioStreamError

TARGET_SAMPLE_RATE = 16_000
DEFAULT_MAX_SECONDS = 60.0
DEFAULT_BLOCK_MS = 50

LevelListener = Callable[[AudioLevel], None]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Recording:
    samples: Samples  # mono float32 at ``sample_rate``
    sample_rate: int
    level: AudioLevel
    truncated: bool  # the maximum duration was reached
    dropped_input: bool  # the driver reported lost audio (overflow)
    clipped_ratio: float = 0.0  # fraction of samples at full scale

    @property
    def duration_seconds(self) -> float:
        return self.samples.size / self.sample_rate


class Recorder:
    """Records from one input device between ``start()`` and ``stop()``.

    ``on_level`` runs on the audio thread for every block (about 20 times per
    second): it must be fast and must not block.
    """

    def __init__(
        self,
        backend: AudioBackend,
        device: AudioDevice,
        *,
        max_seconds: float = DEFAULT_MAX_SECONDS,
        block_ms: int = DEFAULT_BLOCK_MS,
        on_level: LevelListener | None = None,
    ) -> None:
        if device.max_input_channels <= 0:
            raise ValueError(f"{device.name!r} is not an input device")
        if max_seconds <= 0 or block_ms <= 0:
            raise ValueError("max_seconds and block_ms must be positive")
        self._backend = backend
        self._device = device
        self._sample_rate = device.default_sample_rate
        self._max_frames = int(max_seconds * self._sample_rate)
        self._block_size = max(1, int(self._sample_rate * block_ms / 1000))
        self._on_level = on_level

        self._lock = threading.Lock()
        self._chunks: list[Samples] = []
        self._frames = 0
        self._truncated = False
        self._dropped_input = False
        self._stream: AudioStream | None = None

    @property
    def is_recording(self) -> bool:
        return self._stream is not None

    def _on_block(self, block: AudioBlock, had_error: bool) -> None:
        # Runs on PortAudio's thread: never raise from here.
        try:
            mono = to_mono(block).copy()
            with self._lock:
                self._dropped_input |= had_error
                room = self._max_frames - self._frames
                if room <= 0:
                    self._truncated = True
                    return
                if mono.size > room:
                    mono = mono[:room]
                    self._truncated = True
                self._chunks.append(mono)
                self._frames += mono.size
            if self._on_level is not None:
                self._on_level(measure_level(mono))
        except Exception:
            logger.exception("audio input callback failed")

    def start(self) -> None:
        if self._stream is not None:
            raise RuntimeError("recording already in progress")
        with self._lock:
            self._chunks, self._frames = [], 0
            self._truncated = self._dropped_input = False
        stream = self._backend.open_input(
            device=self._device.index,
            sample_rate=self._sample_rate,
            channels=self._device.max_input_channels,
            block_size=self._block_size,
            callback=self._on_block,
        )
        try:
            stream.start()
        except AudioStreamError:
            stream.close()
            raise
        self._stream = stream

    def stop(self) -> Recording:
        """Stop capturing and return the audio converted to 16 kHz mono."""
        stream, self._stream = self._stream, None
        if stream is None:
            raise RuntimeError("no recording in progress")
        try:
            stream.stop()
        finally:
            stream.close()

        with self._lock:
            native = np.concatenate(self._chunks) if self._chunks else np.zeros(0, dtype=np.float32)
            truncated, dropped = self._truncated, self._dropped_input
            self._chunks = []

        samples = resample(native, self._sample_rate, TARGET_SAMPLE_RATE)
        return Recording(
            samples=samples,
            sample_rate=TARGET_SAMPLE_RATE,
            level=measure_level(native),
            truncated=truncated,
            dropped_input=dropped,
            clipped_ratio=clipped_ratio(native),
        )
