"""SoundDeviceBackend against a fake ``sounddevice`` module (no PortAudio needed)."""

from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from app.services.audio import backend as backend_module
from app.services.audio.backend import AudioThread, SoundDeviceBackend, load_backend
from app.services.audio.errors import AudioStreamError, AudioUnavailableError


class FakePortAudioError(Exception):
    pass


class FakeCallbackStop(Exception):  # noqa: N818 - mirrors sounddevice.CallbackStop
    pass


class FakeStream:
    def __init__(self, fail: bool = False, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.fail = fail

    def start(self) -> None:
        if self.fail:
            raise FakePortAudioError("Device unavailable")

    def stop(self) -> None: ...

    def close(self) -> None: ...


def fake_sd(
    *, host_api: str = "Windows WASAPI", fail_open: bool = False, fail_start: bool = False
) -> Any:
    devices = [
        {
            "index": 0,
            "name": "Mic",
            "hostapi": 0,
            "max_input_channels": 2,
            "max_output_channels": 0,
            "default_samplerate": 48000.0,
        }
    ]
    apis = [{"name": host_api, "default_input_device": 0, "default_output_device": -1}]
    created: list[FakeStream] = []

    def make_stream(**kwargs: Any) -> FakeStream:
        if fail_open:
            raise FakePortAudioError("Invalid sample rate")
        stream = FakeStream(fail=fail_start, **kwargs)
        created.append(stream)
        return stream

    return SimpleNamespace(
        query_devices=lambda index=None: devices if index is None else devices[index],
        query_hostapis=lambda index=None: apis if index is None else apis[index],
        InputStream=make_stream,
        OutputStream=make_stream,
        WasapiSettings=lambda **kwargs: ("wasapi", kwargs),
        PortAudioError=FakePortAudioError,
        CallbackStop=FakeCallbackStop,
        created=created,
    )


def test_devices_and_host_apis_are_mapped() -> None:
    backend = SoundDeviceBackend(fake_sd())
    [api] = backend.host_apis()
    assert (api.name, api.default_input, api.default_output) == ("Windows WASAPI", 0, -1)
    [device] = backend.devices()
    assert (device.name, device.max_input_channels, device.default_sample_rate) == (
        "Mic",
        2,
        48000.0,
    )


def test_wasapi_streams_enable_auto_convert() -> None:
    sd = fake_sd()
    SoundDeviceBackend(sd).open_input(
        device=0, sample_rate=48000, channels=2, block_size=2400, callback=lambda *_: None
    )
    kwargs = sd.created[0].kwargs
    assert kwargs["extra_settings"] == ("wasapi", {"auto_convert": True})
    assert kwargs["dtype"] == "float32"


def test_other_host_apis_get_no_extra_settings() -> None:
    sd = fake_sd(host_api="ALSA")
    SoundDeviceBackend(sd).open_input(
        device=0, sample_rate=48000, channels=2, block_size=2400, callback=lambda *_: None
    )
    assert sd.created[0].kwargs["extra_settings"] is None


def test_input_callback_translates_status() -> None:
    sd = fake_sd()
    received: list[bool] = []
    SoundDeviceBackend(sd).open_input(
        device=0,
        sample_rate=48000,
        channels=2,
        block_size=4,
        callback=lambda _block, error: received.append(error),
    )
    portaudio_callback = sd.created[0].kwargs["callback"]
    portaudio_callback(np.zeros((4, 2), np.float32), 4, None, 0)
    portaudio_callback(np.zeros((4, 2), np.float32), 4, None, "input overflow")
    assert received == [False, True]


def test_output_callback_signals_completion_with_callback_stop() -> None:
    sd = fake_sd()
    SoundDeviceBackend(sd).open_output(
        device=0,
        sample_rate=48000,
        channels=2,
        block_size=4,
        callback=lambda _out: False,
        on_finished=lambda: None,
    )
    with pytest.raises(FakeCallbackStop):
        sd.created[0].kwargs["callback"](np.zeros((4, 2), np.float32), 4, None, 0)


def test_open_failure_becomes_audio_stream_error() -> None:
    with pytest.raises(AudioStreamError, match="microfone"):
        SoundDeviceBackend(fake_sd(fail_open=True)).open_input(
            device=0, sample_rate=1, channels=2, block_size=1, callback=lambda *_: None
        )


def test_start_failure_becomes_audio_stream_error() -> None:
    stream = SoundDeviceBackend(fake_sd(fail_start=True)).open_input(
        device=0, sample_rate=48000, channels=2, block_size=1, callback=lambda *_: None
    )
    with pytest.raises(AudioStreamError, match="Device unavailable"):
        stream.start()


def test_missing_portaudio_is_reported_clearly(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_import(_name: str) -> Any:
        raise OSError("PortAudio library not found")

    monkeypatch.setattr(backend_module.importlib, "import_module", broken_import)
    with pytest.raises(AudioUnavailableError, match="PortAudio"):
        load_backend()


class ThreadRecordingStream(FakeStream):
    def __init__(self, threads: list[int], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.threads = threads
        threads.append(threading.get_ident())

    def start(self) -> None:
        self.threads.append(threading.get_ident())

    def close(self) -> None:
        self.threads.append(threading.get_ident())


def test_every_portaudio_call_runs_on_one_thread_whoever_calls() -> None:
    # Windows WASAPI fails when streams are used from a thread other than the one
    # that initialized PortAudio; jarvis-chat --speak calls from worker threads.
    threads: list[int] = []
    sd = fake_sd()
    original_query = sd.query_devices

    def query_devices(index: int | None = None) -> Any:
        threads.append(threading.get_ident())
        return original_query(index)

    sd.query_devices = query_devices
    sd.OutputStream = lambda **kwargs: ThreadRecordingStream(threads, **kwargs)
    backend = SoundDeviceBackend(sd, AudioThread())

    def use() -> None:
        backend.devices()
        stream = backend.open_output(
            device=0,
            sample_rate=48000,
            channels=2,
            block_size=960,
            callback=lambda _out: False,
            on_finished=lambda: None,
        )
        stream.start()
        stream.close()

    workers = [threading.Thread(target=use) for _ in range(3)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    use()  # and from the test's own thread
    assert len(threads) >= 16
    assert len(set(threads)) == 1
    assert threads[0] != threading.get_ident()


def test_audio_thread_returns_results_errors_and_allows_nested_calls() -> None:
    audio = AudioThread()
    assert audio.run(lambda: audio.run(lambda: 42)) == 42  # nested: no deadlock
    with pytest.raises(ZeroDivisionError):
        audio.run(lambda: 1 / 0)
    assert audio.run(threading.get_ident) == audio.run(threading.get_ident)


def test_portaudio_is_initialized_on_the_audio_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    importing_thread: list[int] = []

    def fake_import(name: str) -> Any:
        importing_thread.append(threading.get_ident())
        return fake_sd()

    monkeypatch.setattr(backend_module.importlib, "import_module", fake_import)
    load_backend()
    assert importing_thread[0] != threading.get_ident()
    assert backend_module._AUDIO_THREAD.run(threading.get_ident) == importing_thread[0]
