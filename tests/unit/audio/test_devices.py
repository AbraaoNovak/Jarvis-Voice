from __future__ import annotations

import pytest

from app.services.audio.backend import HostApi, RawDevice
from app.services.audio.devices import DeviceKind, list_devices, select_device
from app.services.audio.errors import DeviceNotFoundError
from tests.fakes.audio import FakeBackend


def test_windows_lists_only_wasapi_devices() -> None:
    devices = list_devices(FakeBackend())
    assert {d.host_api for d in devices} == {"Windows WASAPI"}
    assert [d.name for d in devices] == [
        "Headset USB",
        "Microfone (Realtek(R) Audio)",
        "Alto-falantes (Realtek(R) Audio)",
    ]


def test_defaults_are_marked() -> None:
    devices = {d.name: d for d in list_devices(FakeBackend())}
    assert devices["Microfone (Realtek(R) Audio)"].is_default_input
    assert devices["Alto-falantes (Realtek(R) Audio)"].is_default_output
    assert not devices["Headset USB"].is_default_input


def test_without_wasapi_uses_host_api_with_defaults() -> None:
    backend = FakeBackend(
        apis=[HostApi(0, "OSS", -1, -1), HostApi(1, "ALSA", 0, 0)],
        raw_devices=[RawDevice(0, "default", 1, 2, 2, 44100.0), RawDevice(1, "x", 0, 1, 0, 8000.0)],
    )
    assert [d.name for d in list_devices(backend)] == ["default"]


def test_no_host_apis_means_no_devices() -> None:
    assert list_devices(FakeBackend(apis=[], raw_devices=[])) == []


def test_select_by_name_is_case_insensitive() -> None:
    devices = list_devices(FakeBackend())
    selection = select_device(devices, DeviceKind.INPUT, "  headset usb ")
    assert selection.device.name == "Headset USB"
    assert not selection.used_fallback


def test_unknown_name_falls_back_to_default() -> None:
    devices = list_devices(FakeBackend())
    selection = select_device(devices, DeviceKind.INPUT, "Microfone do outro PC")
    assert selection.device.name == "Microfone (Realtek(R) Audio)"
    assert selection.used_fallback


def test_no_name_uses_default_without_fallback_flag() -> None:
    selection = select_device(list_devices(FakeBackend()), DeviceKind.OUTPUT)
    assert selection.device.name == "Alto-falantes (Realtek(R) Audio)"
    assert not selection.used_fallback


def test_output_name_does_not_match_input_device() -> None:
    devices = list_devices(FakeBackend())
    selection = select_device(devices, DeviceKind.OUTPUT, "Headset USB")
    assert selection.used_fallback


def test_missing_devices_raise() -> None:
    backend = FakeBackend(raw_devices=[RawDevice(4, "Alto-falantes", 1, 0, 2, 48000.0)])
    with pytest.raises(DeviceNotFoundError, match="microfone"):
        select_device(list_devices(backend), DeviceKind.INPUT)
