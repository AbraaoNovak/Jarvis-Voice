"""Device discovery and selection.

Windows lists every physical device once per host API (MME, DirectSound,
WASAPI, WDM-KS), and MME truncates names to 31 characters. Showing only one
host API (WASAPI on Windows) gives the user one clean entry per device.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.services.audio.backend import AudioBackend, HostApi
from app.services.audio.errors import DeviceNotFoundError

PREFERRED_HOST_API = "Windows WASAPI"


class DeviceKind(StrEnum):
    INPUT = "input"
    OUTPUT = "output"


@dataclass(frozen=True)
class AudioDevice:
    index: int
    name: str
    host_api: str
    max_input_channels: int
    max_output_channels: int
    default_sample_rate: float
    is_default_input: bool
    is_default_output: bool

    def supports(self, kind: DeviceKind) -> bool:
        channels = self.max_input_channels if kind is DeviceKind.INPUT else self.max_output_channels
        return channels > 0

    def is_default(self, kind: DeviceKind) -> bool:
        return self.is_default_input if kind is DeviceKind.INPUT else self.is_default_output


@dataclass(frozen=True)
class DeviceSelection:
    device: AudioDevice
    used_fallback: bool  # the requested name was not found; the default was used


def _choose_host_api(apis: list[HostApi]) -> HostApi | None:
    for api in apis:
        if api.name == PREFERRED_HOST_API:
            return api
    for api in apis:
        if api.default_input >= 0 or api.default_output >= 0:
            return api
    return apis[0] if apis else None


def list_devices(backend: AudioBackend) -> list[AudioDevice]:
    """Devices of the preferred host API, with default markers."""
    api = _choose_host_api(backend.host_apis())
    if api is None:
        return []
    return [
        AudioDevice(
            index=raw.index,
            name=raw.name,
            host_api=api.name,
            max_input_channels=raw.max_input_channels,
            max_output_channels=raw.max_output_channels,
            default_sample_rate=raw.default_sample_rate,
            is_default_input=raw.index == api.default_input,
            is_default_output=raw.index == api.default_output,
        )
        for raw in backend.devices()
        if raw.host_api == api.index
    ]


def select_device(
    devices: list[AudioDevice], kind: DeviceKind, name: str | None = None
) -> DeviceSelection:
    """Pick a device by name (case-insensitive) or fall back to the default.

    Names are used instead of indexes because indexes change when devices are
    plugged in, and differ between the computers Jarvis runs on.
    """
    candidates = [device for device in devices if device.supports(kind)]
    if not candidates:
        label = "entrada (microfone)" if kind is DeviceKind.INPUT else "saída (alto-falante)"
        raise DeviceNotFoundError(f"Nenhum dispositivo de {label} encontrado.")

    if name:
        wanted = name.strip().casefold()
        for device in candidates:
            if device.name.casefold() == wanted:
                return DeviceSelection(device, used_fallback=False)

    default = next((d for d in candidates if d.is_default(kind)), candidates[0])
    return DeviceSelection(default, used_fallback=bool(name))
