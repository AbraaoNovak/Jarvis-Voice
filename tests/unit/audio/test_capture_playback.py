from __future__ import annotations

import threading
import time

import numpy as np
import pytest

from app.services.audio.capture import TARGET_SAMPLE_RATE, Recorder
from app.services.audio.devices import AudioDevice, DeviceKind, list_devices, select_device
from app.services.audio.dsp import AudioLevel
from app.services.audio.errors import AudioStreamError
from app.services.audio.playback import Player
from tests.fakes.audio import FakeBackend, as_blocks, sine


def device(backend: FakeBackend, kind: DeviceKind) -> AudioDevice:
    return select_device(list_devices(backend), kind).device


# --- capture ------------------------------------------------------------------


def test_records_stereo_48k_as_mono_16k() -> None:
    backend = FakeBackend(input_blocks=as_blocks(sine(440, 48000, 1.0), 2400))
    mic = device(backend, DeviceKind.INPUT)
    recorder = Recorder(backend, mic)
    recorder.start()
    assert recorder.is_recording
    recording = recorder.stop()

    assert not recorder.is_recording
    assert backend.inputs_opened == [{"device": 3, "sample_rate": 48000.0, "channels": 2}]
    assert recording.sample_rate == TARGET_SAMPLE_RATE
    assert recording.samples.dtype == np.float32
    assert recording.duration_seconds == pytest.approx(1.0)
    assert recording.level.peak_dbfs == pytest.approx(-6.02, abs=0.1)
    assert not recording.truncated
    assert backend.last_input is not None and backend.last_input.closed


def test_level_listener_receives_each_block() -> None:
    backend = FakeBackend(input_blocks=as_blocks(sine(440, 48000, 0.5), 2400))
    levels: list[AudioLevel] = []
    recorder = Recorder(backend, device(backend, DeviceKind.INPUT), on_level=levels.append)
    recorder.start()
    recorder.stop()
    assert len(levels) == 10
    assert all(level.peak_dbfs > -7 for level in levels)


def test_recording_is_capped_at_max_duration() -> None:
    backend = FakeBackend(input_blocks=as_blocks(sine(440, 48000, 3.0), 2400))
    recorder = Recorder(backend, device(backend, DeviceKind.INPUT), max_seconds=1.0)
    recorder.start()
    recording = recorder.stop()
    assert recording.truncated
    assert recording.duration_seconds == pytest.approx(1.0)


def test_driver_overflow_is_reported() -> None:
    blocks = as_blocks(sine(440, 48000, 0.2), 2400)
    backend = FakeBackend(input_blocks=blocks, input_errors=[False, True])
    recorder = Recorder(backend, device(backend, DeviceKind.INPUT))
    recorder.start()
    assert recorder.stop().dropped_input


def test_failing_level_listener_does_not_break_capture() -> None:
    def explode(_level: AudioLevel) -> None:
        raise RuntimeError("UI went away")

    backend = FakeBackend(input_blocks=as_blocks(sine(440, 48000, 0.2), 2400))
    recorder = Recorder(backend, device(backend, DeviceKind.INPUT), on_level=explode)
    recorder.start()
    assert recorder.stop().duration_seconds == pytest.approx(0.2)


def test_empty_recording() -> None:
    backend = FakeBackend()
    recorder = Recorder(backend, device(backend, DeviceKind.INPUT))
    recorder.start()
    recording = recorder.stop()
    assert recording.samples.size == 0
    assert recording.level.peak_dbfs == -100.0


def test_start_failure_closes_stream_and_allows_retry() -> None:
    backend = FakeBackend(fail_on_start=True)
    recorder = Recorder(backend, device(backend, DeviceKind.INPUT))
    with pytest.raises(AudioStreamError):
        recorder.start()
    assert backend.last_input is not None and backend.last_input.closed
    assert not recorder.is_recording


def test_invalid_recorder_usage() -> None:
    backend = FakeBackend()
    mic = device(backend, DeviceKind.INPUT)
    recorder = Recorder(backend, mic)
    with pytest.raises(RuntimeError):
        recorder.stop()
    recorder.start()
    with pytest.raises(RuntimeError):
        recorder.start()
    with pytest.raises(ValueError):
        Recorder(backend, device(backend, DeviceKind.OUTPUT))
    with pytest.raises(ValueError):
        Recorder(backend, mic, max_seconds=0)


# --- playback -----------------------------------------------------------------


def played_signal(backend: FakeBackend) -> np.ndarray:
    return np.concatenate(backend.outputs[-1].played)


def test_plays_whole_clip_on_every_channel_at_device_rate() -> None:
    backend = FakeBackend()
    speaker = device(backend, DeviceKind.OUTPUT)
    completed = Player(backend).play(sine(440, 16000, 0.5), 16000, speaker)

    assert completed
    output = played_signal(backend)
    assert not np.isnan(output).any()  # every sample written, including the padding
    assert output.shape[1] == 2
    np.testing.assert_array_equal(output[:, 0], output[:, 1])
    audible = output[np.abs(output[:, 0]) > 1e-4]
    assert len(audible) == pytest.approx(24000, rel=0.02)  # 0.5 s at 48 kHz
    assert backend.outputs[-1].closed


def test_volume_scales_output() -> None:
    backend = FakeBackend()
    Player(backend).play(
        sine(440, 16000, 0.2), 16000, device(backend, DeviceKind.OUTPUT), volume=0.5
    )
    assert np.max(np.abs(played_signal(backend))) == pytest.approx(0.25, abs=0.01)


def test_stop_interrupts_playback() -> None:
    backend = FakeBackend()
    player = Player(backend)
    backend.before_output_block = lambda index: player.stop() if index == 3 else None
    completed = player.play(sine(440, 16000, 2.0), 16000, device(backend, DeviceKind.OUTPUT))
    assert not completed
    assert len(backend.outputs[-1].played) == 4
    assert not np.any(backend.outputs[-1].played[-1])  # silenced, not cut mid-sample


def test_stop_before_play_does_not_cancel_next_clip() -> None:
    backend = FakeBackend()
    player = Player(backend)
    player.stop()
    assert player.play(sine(440, 16000, 0.1), 16000, device(backend, DeviceKind.OUTPUT))


def test_invalid_playback_arguments() -> None:
    backend = FakeBackend()
    player = Player(backend)
    speaker = device(backend, DeviceKind.OUTPUT)
    with pytest.raises(ValueError):
        player.play(sine(440, 16000, 0.1), 16000, speaker, volume=1.5)
    with pytest.raises(ValueError):
        player.play(sine(440, 16000, 0.1), 16000, device(backend, DeviceKind.INPUT))


def test_recording_reports_clipping() -> None:
    clipped = np.clip(sine(440, 48000, 0.5, amplitude=2.0), -1.0, 1.0)
    backend = FakeBackend(input_blocks=as_blocks(clipped, 2400))
    recorder = Recorder(backend, device(backend, DeviceKind.INPUT))
    recorder.start()
    assert recorder.stop().clipped_ratio > 0.3


def _play_in_background(player: Player, backend: FakeBackend) -> threading.Thread:
    started = threading.Event()
    backend.before_output_block = lambda index: (started.set(), time.sleep(0.005))  # type: ignore[func-returns-value]
    thread = threading.Thread(
        target=player.play,
        args=(sine(440, 16000, 2.0), 16000, device(backend, DeviceKind.OUTPUT)),
    )
    thread.start()
    assert started.wait(2)
    return thread


def test_next_clip_waits_for_an_interrupted_one() -> None:
    backend = FakeBackend()
    player = Player(backend)
    first = _play_in_background(player, backend)
    player.stop()  # e.g. barge-in; the first clip ends within one block
    backend.before_output_block = None
    assert player.play(sine(440, 16000, 0.1), 16000, device(backend, DeviceKind.OUTPUT))
    first.join(2)


def test_busy_player_gives_up_after_waiting() -> None:
    backend = FakeBackend()
    player = Player(backend, busy_wait_seconds=0.02)
    first = _play_in_background(player, backend)
    with pytest.raises(RuntimeError, match="already playing"):
        player.play(sine(440, 16000, 0.1), 16000, device(backend, DeviceKind.OUTPUT))
    player.stop()
    first.join(2)
