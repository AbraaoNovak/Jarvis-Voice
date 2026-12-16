from __future__ import annotations

from fastapi.testclient import TestClient

from app import __version__
from app.core.config import Settings
from app.core.middleware import REQUEST_ID_HEADER, SECURITY_HEADERS
from app.main import create_app


def test_health_reports_status_and_version_only(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_every_response_has_security_headers(client: TestClient) -> None:
    for path in ("/api/health", "/does-not-exist"):
        response = client.get(path)
        for name, value in SECURITY_HEADERS.items():
            assert response.headers[name] == value


def test_server_generates_request_id(client: TestClient) -> None:
    response = client.get("/api/health")
    assert len(response.headers[REQUEST_ID_HEADER]) == 32


def test_well_formed_client_request_id_is_echoed(client: TestClient) -> None:
    response = client.get("/api/health", headers={REQUEST_ID_HEADER: "client-req-0001"})
    assert response.headers[REQUEST_ID_HEADER] == "client-req-0001"


def test_malicious_request_id_is_replaced(client: TestClient) -> None:
    # The HTTP client refuses raw CR/LF, so test the charset filter with other bytes.
    forged = "abc def<script>"
    response = client.get("/api/health", headers={REQUEST_ID_HEADER: forged})
    assert response.headers[REQUEST_ID_HEADER] != forged
    assert "Set-Cookie" not in response.headers


def test_api_docs_hidden_outside_development() -> None:
    with TestClient(create_app(Settings(environment="production"))) as client:
        assert client.get("/api/docs").status_code == 404
        assert client.get("/api/openapi.json").status_code == 404


def test_api_docs_available_in_development() -> None:
    with TestClient(create_app(Settings(environment="development"))) as client:
        assert client.get("/api/openapi.json").status_code == 200
