"""Text-to-speech: engine contract, Piper implementation and sentence-by-sentence speaker."""

from app.services.tts.base import (
    SpeechAudio,
    TextToSpeech,
    TtsEngineInfo,
    TtsError,
    VoiceNotFoundError,
)
from app.services.tts.piper_engine import PiperConfig, PiperEngine, config_from_settings
from app.services.tts.sentences import SentenceSplitter, clean_for_speech
from app.services.tts.speaker import Speaker, SpeechResult
from app.services.tts.voices import VoiceFiles, declared_license, voice_files

__all__ = [
    "PiperConfig",
    "PiperEngine",
    "SentenceSplitter",
    "Speaker",
    "SpeechAudio",
    "SpeechResult",
    "TextToSpeech",
    "TtsEngineInfo",
    "TtsError",
    "VoiceFiles",
    "VoiceNotFoundError",
    "clean_for_speech",
    "config_from_settings",
    "declared_license",
    "voice_files",
]
