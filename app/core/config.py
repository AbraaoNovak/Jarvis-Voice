"""Centralized, validated application settings.

Values come from environment variables prefixed with ``JARVIS_`` or from a local
``.env`` file. Secrets must never have defaults in source code.
"""

from __future__ import annotations

import ipaddress
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "production", "test"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
LogFormat = Literal["console", "json"]
SttDevice = Literal["auto", "cuda", "cpu"]
SttComputeType = Literal["auto", "float16", "int8_float16", "int8", "float32"]

# Model names: Whisper sizes ("large-v3-turbo"), Hugging Face repo ids, Ollama tags ("qwen3:4b").
_MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:-]{0,127}$")


def validate_model_name(value: str) -> str:
    """Return ``value`` if it is a safe model name, otherwise raise ``ValueError``."""
    if not _MODEL_NAME.fullmatch(value) or ".." in value:
        raise ValueError("invalid model name (letters, digits, '.', '_', '-', '/', ':')")
    return value


def is_loopback_host(host: str) -> bool:
    """Return True when ``host`` only accepts connections from this computer."""
    if host.strip().lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        # Any other hostname may resolve to a network interface.
        return False


class Settings(BaseSettings):
    """Application settings. Defaults are safe for a single local user."""

    model_config = SettingsConfigDict(
        env_prefix="JARVIS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Environment = "development"

    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=1, le=65535)
    allow_network_exposure: bool = False

    log_level: LogLevel = "INFO"
    log_format: LogFormat = "console"

    data_dir: Path = Path("data")

    ollama_base_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:11434")

    # Speech-to-text (faster-whisper). Empty model = default for the device in use.
    stt_model: str | None = None
    stt_device: SttDevice = "auto"
    stt_compute_type: SttComputeType = "auto"
    stt_language: str = Field(default="pt", pattern=r"^[a-z]{2,3}$")
    stt_beam_size: int = Field(default=5, ge=1, le=10)

    # Language model (Ollama). Validated on the development laptop (6 GB VRAM, next to
    # the STT): answers without reasoning first. Empty = first installed model.
    llm_model: str | None = "qwen3:4b-instruct-2507-q4_K_M"
    llm_temperature: float = Field(default=0.6, ge=0.0, le=2.0)
    # How long Ollama keeps the model in (V)RAM after a request ("10m", "1h", "-1" = forever).
    llm_keep_alive: str = Field(default="10m", pattern=r"^(-1|\d{1,4}[smh])$")
    # "Thinking" models reason before answering: better answers, seconds of extra delay.
    llm_think: bool = False
    llm_timeout_seconds: float = Field(default=120.0, gt=0, le=600)

    # Text-to-speech (Piper, on the CPU: the GPU memory stays for STT and the LLM).
    # Voice used until another is chosen in the interface (the choice is saved in
    # data/preferences.json and takes precedence). Same pattern as tts/voices.py.
    tts_voice: str = Field(
        default="pt_BR-cadu-medium",
        pattern=r"^[a-z]{2,3}_[A-Z]{2}-[a-z0-9_à-öø-ÿ]{1,40}-(x_low|low|medium|high)$",
    )
    # Commit of rhasspy/piper-voices the voice is downloaded from. Pinned: a moving
    # branch could change the voice (or its license) without notice.
    tts_voice_revision: str = Field(
        default="890beba2eedb4aa016bdea94cd4f8b0b47dfd359", pattern=r"^[A-Za-z0-9._-]{1,64}$"
    )
    tts_speed: float = Field(default=1.0, ge=0.5, le=2.0)
    # Silence between sentences, in seconds: short pauses make speech less hurried.
    tts_sentence_pause: float = Field(default=0.2, ge=0.0, le=1.0)
    tts_volume: float = Field(default=1.0, ge=0.0, le=1.0)
    # Audio devices by exact name (see 'jarvis-mic-test --list'); empty = system default.
    audio_input_device: str | None = Field(default=None, max_length=200)
    audio_output_device: str | None = Field(default=None, max_length=200)
    # Longest push-to-talk recording; listening stops by itself after this.
    max_record_seconds: float = Field(default=30.0, ge=3.0, le=120.0)

    # Load microphone, speech recognition, voice and language model when the server starts.
    assistant_autoload: bool = True
    # Host names the server answers to (DNS rebinding protection). Ports are not part of it.
    allowed_hosts: list[str] = Field(default=["127.0.0.1", "localhost", "::1"], min_length=1)
    # Browser origins allowed to open the WebSocket besides the server's own address,
    # e.g. ["http://localhost:5173"] for the interface's development server.
    allowed_origins: list[str] = Field(default=[], max_length=20)

    @field_validator("stt_model", "llm_model", mode="before")
    @classmethod
    def _validate_model_name(cls, value: object) -> object:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None  # empty means "choose automatically"
        if not isinstance(value, str):
            raise ValueError("model name must be text")
        return validate_model_name(value)

    @field_validator("allowed_origins")
    @classmethod
    def _validate_origins(cls, origins: list[str]) -> list[str]:
        cleaned = [origin.strip().rstrip("/") for origin in origins]
        for origin in cleaned:
            if not re.fullmatch(r"https?://[A-Za-z0-9.\-\[\]:]+", origin):
                raise ValueError(f"invalid origin {origin!r} (expected e.g. http://localhost:5173)")
        return cleaned

    @field_validator("audio_input_device", "audio_output_device", mode="before")
    @classmethod
    def _empty_device_means_default(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip() or None
        return value

    @model_validator(mode="after")
    def _refuse_accidental_network_exposure(self) -> Settings:
        if not is_loopback_host(self.host) and not self.allow_network_exposure:
            raise ValueError(
                f"JARVIS_HOST={self.host!r} would expose Jarvis to the network. "
                "Use 127.0.0.1, or set JARVIS_ALLOW_NETWORK_EXPOSURE=true explicitly."
            )
        return self

    @property
    def models_dir(self) -> Path:
        """Downloaded model weights (ignored by Git, like the rest of data/)."""
        return self.data_dir / "models"

    @property
    def websocket_origins(self) -> frozenset[str]:
        """Origins allowed to open the WebSocket: the server itself plus the configured ones."""
        own = {f"http://{host}:{self.port}" for host in ("127.0.0.1", "localhost", "[::1]")}
        if self.environment == "development":
            own |= {"http://localhost:5173", "http://127.0.0.1:5173"}  # interface dev server
        return frozenset(own | set(self.allowed_origins))

    @property
    def voices_dir(self) -> Path:
        return self.models_dir / "piper"

    @property
    def preferences_file(self) -> Path:
        return self.data_dir / "preferences.json"

    @property
    def api_docs_enabled(self) -> bool:
        """Interactive API docs are only served during development."""
        return self.environment == "development"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings instance."""
    return Settings()


def get_settings_or_exit() -> Settings:
    """For command line entry points: report invalid configuration without a traceback."""
    try:
        return get_settings()
    except ValidationError as exc:
        problems = "\n".join(f"  - {error['msg']}" for error in exc.errors())
        raise SystemExit(
            f"Configuração inválida (variáveis JARVIS_* ou .env):\n{problems}"
        ) from None
