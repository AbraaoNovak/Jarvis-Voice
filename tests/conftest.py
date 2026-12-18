from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

TEST_HOSTS = '["127.0.0.1", "localhost", "testserver"]'


@pytest.fixture(autouse=True)
def _isolated_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Keep the developer's real JARVIS_* variables and .env out of the tests."""
    for key in list(os.environ):
        if key.startswith("JARVIS_"):
            monkeypatch.delenv(key)
    # Never load real models or devices when an app starts in a test, and accept
    # the Host header TestClient sends ("testserver").
    monkeypatch.setenv("JARVIS_ASSISTANT_AUTOLOAD", "false")
    monkeypatch.setenv("JARVIS_ALLOWED_HOSTS", TEST_HOSTS)
    monkeypatch.chdir(tmp_path_factory.mktemp("cwd"))


@pytest.fixture
def settings() -> Settings:
    return Settings(environment="test")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:
        yield test_client
