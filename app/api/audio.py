"""Audio device routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.services.audio import (
    AudioBackend,
    AudioDevice,
    AudioUnavailableError,
    DeviceKind,
    list_devices,
    load_backend,
)

router = APIRouter(prefix="/audio", tags=["audio"])


class AudioDeviceOut(BaseModel):
    name: str
    channels: int
    default_sample_rate: float
    is_default: bool


class AudioDevicesResponse(BaseModel):
    host_api: str | None
    inputs: list[AudioDeviceOut]
    outputs: list[AudioDeviceOut]


def get_audio_backend() -> AudioBackend:
    """Dependency; tests override it with a fake backend."""
    return load_backend()


def _as_output(devices: list[AudioDevice], kind: DeviceKind) -> list[AudioDeviceOut]:
    return [
        AudioDeviceOut(
            name=device.name,
            channels=(
                device.max_input_channels
                if kind is DeviceKind.INPUT
                else device.max_output_channels
            ),
            default_sample_rate=device.default_sample_rate,
            is_default=device.is_default(kind),
        )
        for device in devices
        if device.supports(kind)
    ]


@router.get("/devices", response_model=AudioDevicesResponse)
def audio_devices(
    backend: Annotated[AudioBackend, Depends(get_audio_backend)],
) -> AudioDevicesResponse:
    devices = list_devices(backend)
    return AudioDevicesResponse(
        host_api=devices[0].host_api if devices else None,
        inputs=_as_output(devices, DeviceKind.INPUT),
        outputs=_as_output(devices, DeviceKind.OUTPUT),
    )


async def audio_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Hardware/driver problems: 503 if audio is unavailable, 409 if a device is busy/missing."""
    status = 503 if isinstance(exc, AudioUnavailableError) else 409
    return JSONResponse(status_code=status, content={"detail": str(exc)})
