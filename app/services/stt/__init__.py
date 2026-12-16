"""Speech-to-text: engine contract and the faster-whisper implementation."""

from app.services.stt.base import (
    STT_SAMPLE_RATE,
    SpeechToText,
    SttEngineInfo,
    SttError,
    Transcript,
)
from app.services.stt.whisper_engine import WhisperConfig, WhisperEngine, config_from_settings

__all__ = [
    "STT_SAMPLE_RATE",
    "SpeechToText",
    "SttEngineInfo",
    "SttError",
    "Transcript",
    "WhisperConfig",
    "WhisperEngine",
    "config_from_settings",
]
