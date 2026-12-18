"""Text-to-speech: engine contract, Piper implementation and sentence-by-sentence speaker."""

from app.services.tts.base import (
    MAX_PAUSE,
    MAX_SPEED,
    MIN_PAUSE,
    MIN_SPEED,
    SpeechAudio,
    TextToSpeech,
    TtsEngineInfo,
    TtsError,
    VoiceNotFoundError,
)
from app.services.tts.library import (
    PiperLibrary,
    VoiceChoice,
    VoiceOption,
    describe_voice,
    library_from_settings,
)
from app.services.tts.piper_engine import PiperConfig, PiperEngine, config_from_settings
from app.services.tts.sentences import SentenceSplitter, clean_for_speech
from app.services.tts.speaker import Speaker, SpeechResult
from app.services.tts.voices import VoiceFiles, declared_license, voice_files

__all__ = [
    "MAX_PAUSE",
    "MAX_SPEED",
    "MIN_PAUSE",
    "MIN_SPEED",
    "PiperConfig",
    "PiperEngine",
    "PiperLibrary",
    "SentenceSplitter",
    "Speaker",
    "SpeechAudio",
    "SpeechResult",
    "TextToSpeech",
    "TtsEngineInfo",
    "TtsError",
    "VoiceChoice",
    "VoiceFiles",
    "VoiceNotFoundError",
    "VoiceOption",
    "clean_for_speech",
    "config_from_settings",
    "declared_license",
    "describe_voice",
    "library_from_settings",
    "voice_files",
]
