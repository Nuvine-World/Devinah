"""Opt-in checks against real services; no database records or model output are created."""

import os

import pytest
from fastapi.testclient import TestClient

from devinah.main import create_app

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("DEVINAH_RUN_INTEGRATION") != "1",
        reason="Set DEVINAH_RUN_INTEGRATION=1 with PostgreSQL/pgvector and Ollama running.",
    ),
]


def test_local_dependencies_are_ready():
    with TestClient(create_app()) as client:
        assert client.get("/api/health").status_code == 200
        response = client.get("/api/ready")
    assert response.status_code == 200, response.json()
    report = response.json()
    assert report["status"] == "ready"
    assert report["dependencies"]["database"]["status"] == "ready"
    assert report["dependencies"]["ollama"]["status"] == "ready"
