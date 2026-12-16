"""Audio errors. Messages are user-facing (Portuguese) and never include audio data."""

from __future__ import annotations


class AudioError(Exception):
    """Base class for every audio failure."""


class AudioUnavailableError(AudioError):
    """The audio library (PortAudio) cannot be loaded on this system."""


class DeviceNotFoundError(AudioError):
    """No usable input or output device exists."""


class AudioStreamError(AudioError):
    """A device was found but could not be opened or started."""
