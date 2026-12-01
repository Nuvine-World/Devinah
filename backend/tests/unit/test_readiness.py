import asyncio
from unittest.mock import AsyncMock, MagicMock

import httpx
import psycopg
import pytest

from devinah.core.config import Settings
from devinah.core.readiness import check_database, check_ollama


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"models": [{"name": "qwen3:4b"}]}, "ready"),
        ({"models": [{"name": "qwen3:8b"}]}, "missing_model"),
        ({"models": []}, "missing_model"),
        ({"models": "invalid"}, "unavailable"),
        ({}, "unavailable"),
    ],
)
def test_ollama_checks_configured_model(payload, expected):
    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
        async with httpx.AsyncClient(transport=transport) as client:
            return await check_ollama(Settings(_env_file=None), client)

    assert asyncio.run(run()).status == expected


@pytest.mark.parametrize("mode", ["connection", "http", "json"])
def test_ollama_failures_are_reported(mode):
    def handler(request):
        if mode == "connection":
            raise httpx.ConnectError("offline", request=request)
        if mode == "http":
            return httpx.Response(500)
        return httpx.Response(200, text="invalid JSON")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await check_ollama(Settings(_env_file=None), client)

    assert asyncio.run(run()).status == "unavailable"


@pytest.mark.parametrize(("row", "expected"), [(("0.8.0",), "ready"), (None, "missing_extension")])
def test_database_checks_extension(monkeypatch, row, expected):
    cursor = AsyncMock()
    cursor.__aenter__.return_value = cursor
    cursor.fetchone.return_value = row
    connection = AsyncMock()
    connection.__aenter__.return_value = connection
    connection.cursor = MagicMock(return_value=cursor)
    monkeypatch.setattr(psycopg.AsyncConnection, "connect", AsyncMock(return_value=connection))
    result = asyncio.run(check_database(Settings(_env_file=None)))
    assert result.status == expected
    cursor.execute.assert_awaited_once()
    connection.__aexit__.assert_awaited_once()


def test_database_failure_does_not_expose_credentials(monkeypatch):
    monkeypatch.setattr(
        psycopg.AsyncConnection,
        "connect",
        AsyncMock(side_effect=psycopg.OperationalError("password=private connection failed")),
    )
    result = asyncio.run(check_database(Settings(_env_file=None)))
    assert result.status == "unavailable"
    assert "private" not in result.detail


def test_database_timeout_is_bounded(monkeypatch):
    async def slow_connect(*args, **kwargs):
        await asyncio.sleep(1)

    monkeypatch.setattr(psycopg.AsyncConnection, "connect", slow_connect)
    result = asyncio.run(check_database(Settings(_env_file=None, dependency_timeout_seconds=0.01)))
    assert result.status == "unavailable"
