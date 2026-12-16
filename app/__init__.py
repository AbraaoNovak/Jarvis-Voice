"""Jarvis Voice: local-first personal voice assistant."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("jarvis-voice")
except PackageNotFoundError:  # running from a source tree that was not installed
    __version__ = "0.0.0+unknown"
