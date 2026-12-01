from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from devinah.core.config import Settings
from devinah.main import create_app
from devinah.schemas.health import DependencyStatus


def test_liveness_does_not_require_dependencies(monkeypatch):
    checker = AsyncMock(side_effect=AssertionError("Liveness must not check dependencies"))
    monkeypatch.setattr("devinah.api.health.check_readiness", checker)
    with TestClient(create_app(Settings(_env_file=None))) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "devinah-api"}
    checker.assert_not_called()


@pytest.mark.parametrize(
    ("database_status", "ollama_status", "code"),
    [("ready", "ready", 200), ("unavailable", "ready", 503), ("ready", "missing_model", 503)],
)
def test_readiness_http_contract(monkeypatch, database_status, ollama_status, code):
    monkeypatch.setattr(
        "devinah.core.readiness.check_database",
        AsyncMock(return_value=DependencyStatus(status=database_status, detail="Database result")),
    )
    monkeypatch.setattr(
        "devinah.core.readiness.check_ollama",
        AsyncMock(return_value=DependencyStatus(status=ollama_status, detail="Model result")),
    )
    with TestClient(create_app(Settings(_env_file=None))) as client:
        response = client.get("/api/ready")
        assert not client.app.state.http_client.is_closed
    assert client.app.state.http_client.is_closed
    assert response.status_code == code
    assert response.json()["status"] == ("ready" if code == 200 else "not_ready")
    assert response.json()["dependencies"]["database"]["status"] == database_status
    assert response.headers["cache-control"] == "no-store"


def test_cors_allows_only_configured_origins():
    with TestClient(create_app(Settings(_env_file=None))) as client:
        allowed = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
        rejected = client.get("/api/health", headers={"Origin": "https://example.com"})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-origin" not in rejected.headers
