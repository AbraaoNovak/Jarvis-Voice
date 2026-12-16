from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.api.audio import get_audio_backend
from app.core.config import Settings
from app.main import create_app
from app.services.audio import AudioUnavailableError
from tests.fakes.audio import FakeBackend


@pytest.fixture
def app_with_fake_audio(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    app.dependency_overrides[get_audio_backend] = lambda: FakeBackend()
    with TestClient(app) as client:
        yield client


def test_lists_wasapi_devices_with_defaults(app_with_fake_audio: TestClient) -> None:
    response = app_with_fake_audio.get("/api/audio/devices")
    assert response.status_code == 200
    body = response.json()
    assert body["host_api"] == "Windows WASAPI"
    assert body["inputs"] == [
        {"name": "Headset USB", "channels": 1, "default_sample_rate": 48000.0, "is_default": False},
        {
            "name": "Microfone (Realtek(R) Audio)",
            "channels": 2,
            "default_sample_rate": 48000.0,
            "is_default": True,
        },
    ]
    assert [o["name"] for o in body["outputs"]] == ["Alto-falantes (Realtek(R) Audio)"]


def test_unavailable_audio_returns_503(settings: Settings) -> None:
    def unavailable() -> FakeBackend:
        raise AudioUnavailableError("PortAudio indisponível")

    app = create_app(settings)
    app.dependency_overrides[get_audio_backend] = unavailable
    with TestClient(app) as client:
        response = client.get("/api/audio/devices")
    assert response.status_code == 503
    assert response.json() == {"detail": "PortAudio indisponível"}
