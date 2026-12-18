from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.middleware import CONTENT_SECURITY_POLICY
from app.main import create_app
from app.services.system import GpuMonitor, GpuStatus


def built_interface(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>Jarvis</title>", "utf-8")
    (tmp_path / "assets" / "app.js").write_text("console.log('jarvis')", "utf-8")
    return tmp_path


def test_interface_is_served_with_a_strict_policy(tmp_path: Path, settings: Settings) -> None:
    with TestClient(create_app(settings, ui_dir=built_interface(tmp_path))) as client:
        page = client.get("/")
        script = client.get("/assets/app.js")
        api = client.get("/api/health")
    assert page.status_code == 200 and "<title>Jarvis</title>" in page.text
    assert page.headers["content-security-policy"] == CONTENT_SECURITY_POLICY
    assert "script-src 'self'" in CONTENT_SECURITY_POLICY
    assert "frame-ancestors 'none'" in CONTENT_SECURITY_POLICY
    assert script.headers["content-security-policy"] == CONTENT_SECURITY_POLICY
    assert "content-security-policy" not in api.headers  # API docs keep working
    assert "microphone=()" in page.headers["permissions-policy"]


def test_api_routes_win_over_the_interface(tmp_path: Path, settings: Settings) -> None:
    with TestClient(create_app(settings, ui_dir=built_interface(tmp_path))) as client:
        assert client.get("/api/health").json()["status"] == "ok"
        assert client.get("/../pyproject.toml").status_code == 404
        assert client.get("/nada.js").status_code == 404


def test_missing_interface_explains_how_to_build(tmp_path: Path, settings: Settings) -> None:
    with TestClient(create_app(settings, ui_dir=tmp_path / "missing")) as client:
        response = client.get("/")
    assert response.status_code == 503
    assert "npm run build" in response.text


def test_system_reports_gpu_usage(settings: Settings) -> None:
    monitor = GpuMonitor(lambda: [GpuStatus("RTX 3060 Laptop", 4000, 6144, None)])
    with TestClient(create_app(settings, gpu_monitor=monitor)) as client:
        response = client.get("/api/system")
    assert response.json() == {
        "gpus": [
            {
                "name": "RTX 3060 Laptop",
                "memory_used_mib": 4000,
                "memory_total_mib": 6144,
                "utilization_percent": None,
            }
        ]
    }


def test_system_without_gpu(settings: Settings) -> None:
    with TestClient(create_app(settings, gpu_monitor=GpuMonitor(list))) as client:
        assert client.get("/api/system").json() == {"gpus": []}
