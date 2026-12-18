from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings, get_settings_or_exit, is_loopback_host


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "LOCALHOST", "::1", "127.0.0.2"])
def test_loopback_hosts_are_recognized(host: str) -> None:
    assert is_loopback_host(host)


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.0.10", "::", "jarvis.local", ""])  # noqa: S104
def test_non_loopback_hosts_are_rejected(host: str) -> None:
    assert not is_loopback_host(host)


def test_defaults_are_local_and_safe() -> None:
    settings = Settings()
    assert settings.host == "127.0.0.1"
    assert settings.allow_network_exposure is False
    assert settings.environment == "development"


def test_network_exposure_requires_explicit_opt_in() -> None:
    with pytest.raises(ValidationError, match="expose Jarvis to the network"):
        Settings(host="0.0.0.0")  # noqa: S104


def test_network_exposure_allowed_when_opted_in() -> None:
    settings = Settings(host="0.0.0.0", allow_network_exposure=True)  # noqa: S104
    assert settings.host == "0.0.0.0"  # noqa: S104


def test_settings_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_PORT", "9000")
    monkeypatch.setenv("JARVIS_LOG_FORMAT", "json")
    settings = Settings()
    assert settings.port == 9000
    assert settings.log_format == "json"


@pytest.mark.parametrize("port", [0, 70000])
def test_invalid_port_is_rejected(port: int) -> None:
    with pytest.raises(ValidationError):
        Settings(port=port)


def test_api_docs_only_in_development() -> None:
    assert Settings(environment="development").api_docs_enabled
    assert not Settings(environment="production").api_docs_enabled


def test_cli_reports_invalid_configuration_without_traceback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("JARVIS_HOST", "0.0.0.0")  # noqa: S104
    get_settings.cache_clear()
    try:
        with pytest.raises(SystemExit) as exit_info:
            get_settings_or_exit()
    finally:
        get_settings.cache_clear()
    assert "Configuração inválida" in str(exit_info.value.code)
    assert "expose Jarvis to the network" in str(exit_info.value.code)


def test_llm_model_has_a_validated_default_and_empty_means_automatic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert Settings().llm_model == "qwen3:4b-instruct-2507-q4_K_M"
    monkeypatch.setenv("JARVIS_LLM_MODEL", "")
    assert Settings().llm_model is None


def test_tts_defaults_and_validation() -> None:
    settings = Settings()
    assert settings.tts_voice == "pt_BR-cadu-medium"
    assert len(settings.tts_voice_revision) == 40  # pinned commit, not a moving branch
    assert settings.voices_dir == settings.models_dir / "piper"
    for invalid in ({"tts_voice": "../x"}, {"tts_speed": 3.0}, {"tts_volume": 1.5}):
        with pytest.raises(ValidationError):
            Settings(**invalid)  # type: ignore[arg-type]


def test_empty_output_device_means_system_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_AUDIO_OUTPUT_DEVICE", "  ")
    assert Settings().audio_output_device is None
    monkeypatch.setenv("JARVIS_AUDIO_OUTPUT_DEVICE", " Alto-falantes ")
    assert Settings().audio_output_device == "Alto-falantes"


def test_assistant_and_network_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JARVIS_ASSISTANT_AUTOLOAD")  # the test suite turns it off
    monkeypatch.delenv("JARVIS_ALLOWED_HOSTS")
    settings = Settings()
    assert settings.assistant_autoload
    assert settings.allowed_hosts == ["127.0.0.1", "localhost", "::1"]
    assert settings.max_record_seconds == 30.0
    assert settings.audio_input_device is None


def test_websocket_origins_are_the_server_itself_plus_configured() -> None:
    settings = Settings(environment="production", allowed_origins=["http://jarvis.local:3000/"])
    assert settings.websocket_origins == {
        "http://127.0.0.1:8765",
        "http://localhost:8765",
        "http://[::1]:8765",
        "http://jarvis.local:3000",
    }
    assert "http://localhost:5173" in Settings(environment="development").websocket_origins


@pytest.mark.parametrize(
    "origin", ["*", "null", "evil.example", "javascript:alert(1)", "http://a b", "ftp://x"]
)
def test_invalid_origins_are_rejected(origin: str) -> None:
    with pytest.raises(ValidationError):
        Settings(allowed_origins=[origin])


@pytest.mark.parametrize("seconds", [1.0, 500.0])
def test_record_limit_is_bounded(seconds: float) -> None:
    with pytest.raises(ValidationError):
        Settings(max_record_seconds=seconds)


def test_voice_names_may_have_accents_but_not_paths() -> None:
    assert Settings(tts_voice="pt_PT-tugão-medium").tts_voice == "pt_PT-tugão-medium"
    for invalid in ("pt_PT-tug/ão-medium", "pt_PT-tug÷o-medium", "pt_PT-Tugão-medium"):
        with pytest.raises(ValidationError):
            Settings(tts_voice=invalid)


def test_preferences_live_in_the_data_folder() -> None:
    assert Settings(data_dir=Path("dados")).preferences_file == Path("dados/preferences.json")
