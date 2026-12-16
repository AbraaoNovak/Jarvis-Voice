"""Local audio: device discovery, push-to-talk capture and playback."""

from app.services.audio.backend import AudioBackend, load_backend
from app.services.audio.capture import TARGET_SAMPLE_RATE, Recorder, Recording
from app.services.audio.devices import (
    AudioDevice,
    DeviceKind,
    DeviceSelection,
    list_devices,
    select_device,
)
from app.services.audio.dsp import AudioLevel
from app.services.audio.errors import (
    AudioError,
    AudioStreamError,
    AudioUnavailableError,
    DeviceNotFoundError,
)
from app.services.audio.playback import Player

__all__ = [
    "TARGET_SAMPLE_RATE",
    "AudioBackend",
    "AudioDevice",
    "AudioError",
    "AudioLevel",
    "AudioStreamError",
    "AudioUnavailableError",
    "DeviceKind",
    "DeviceNotFoundError",
    "DeviceSelection",
    "Player",
    "Recorder",
    "Recording",
    "list_devices",
    "load_backend",
    "select_device",
]
