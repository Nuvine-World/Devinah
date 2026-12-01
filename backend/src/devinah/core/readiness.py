import asyncio
import math

import httpx
import psycopg
from pydantic import BaseModel

from devinah.core.config import Settings
from devinah.schemas.health import DependencyStatus, ReadinessResponse


class OllamaModel(BaseModel):
    name: str


class OllamaModels(BaseModel):
    models: list[OllamaModel]


async def check_database(settings: Settings) -> DependencyStatus:
    try:
        async with asyncio.timeout(settings.dependency_timeout_seconds):
            connection = await psycopg.AsyncConnection.connect(
                settings.database_url.get_secret_value(),
                connect_timeout=math.ceil(settings.dependency_timeout_seconds),
                autocommit=True,
            )
            async with connection:
                async with connection.cursor() as cursor:
                    await cursor.execute(
                        "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
                    )
                    row = await cursor.fetchone()
        if row is None:
            return DependencyStatus(
                status="missing_extension",
                detail="PostgreSQL is reachable; enable the vector extension in this database.",
            )
        return DependencyStatus(
            status="ready", detail=f"PostgreSQL and pgvector {row[0]} are ready."
        )
    except (psycopg.Error, TimeoutError, OSError):
        # Do not expose connection strings, credentials, or raw driver exceptions.
        return DependencyStatus(
            status="unavailable",
            detail="Cannot reach PostgreSQL. Check the service and database configuration.",
        )


async def check_ollama(settings: Settings, client: httpx.AsyncClient) -> DependencyStatus:
    try:
        async with asyncio.timeout(settings.dependency_timeout_seconds):
            response = await client.get(f"{str(settings.ollama_base_url).rstrip('/')}/api/tags")
            response.raise_for_status()
            payload = OllamaModels.model_validate(response.json())
        configured = settings.ollama_model
        # Ollama reports untagged models using the :latest tag.
        canonical = configured if ":" in configured else f"{configured}:latest"
        if not any(model.name == canonical for model in payload.models):
            return DependencyStatus(
                status="missing_model",
                detail=f"Ollama is reachable; download the configured model ({configured}).",
            )
        return DependencyStatus(
            status="ready", detail=f"Ollama has the configured model ({configured})."
        )
    except (httpx.HTTPError, TimeoutError, ValueError):
        return DependencyStatus(
            status="unavailable",
            detail="Cannot read Ollama's model list. Check the local service and URL.",
        )


async def check_readiness(settings: Settings, client: httpx.AsyncClient) -> ReadinessResponse:
    database, ollama = await asyncio.gather(
        check_database(settings), check_ollama(settings, client)
    )
    dependencies = {"database": database, "ollama": ollama}
    return ReadinessResponse(
        status=(
            "ready"
            if all(item.status == "ready" for item in dependencies.values())
            else "not_ready"
        ),
        dependencies=dependencies,
    )
