from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr, field_validator

from devinah.api.deps import User, current_user, model_client
from devinah.generation.providers import (
    DEFAULT_MODELS,
    PROVIDERS,
    ModelChoice,
    ProviderError,
    list_models,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])


def normalize_key(value: object) -> object:
    if not isinstance(value, str):
        return value
    key = value.strip()
    if not 8 <= len(key) <= 400 or any(not "!" <= char <= "~" for char in key):
        raise ValueError("Enter an API key with 8–400 characters and no internal whitespace.")
    return key


class ModelSettings(BaseModel):
    provider: str = Field(pattern=r"^(none|ollama|anthropic|openai)$")
    ollama_model: str | None = Field(default=None, max_length=120)
    anthropic_model: str | None = Field(default=None, max_length=120)
    openai_model: str | None = Field(default=None, max_length=120)
    # A new key replaces the stored one; omit to keep it, or set clear_* to remove it.
    anthropic_key: SecretStr | None = None
    openai_key: SecretStr | None = None
    clear_anthropic_key: bool = False
    clear_openai_key: bool = False

    validate_keys = field_validator("anthropic_key", "openai_key", mode="before")(normalize_key)


class ModelQuery(BaseModel):
    provider: str = Field(pattern=r"^(ollama|anthropic|openai)$")
    api_key: SecretStr | None = None

    validate_key = field_validator("api_key", mode="before")(normalize_key)


def _hint(key: str | None) -> str | None:
    return f"…{key[-4:]}" if key else None


@router.get("/model")
def get_model_settings(request: Request, user: User = Depends(current_user)) -> dict:
    with request.app.state.store.transaction() as conn:
        row = conn.execute("SELECT * FROM model_settings WHERE user_id = ?", (user.id,)).fetchone()
    secrets = request.app.state.secrets
    settings = request.app.state.settings
    row = dict(row) if row else {}
    return {
        "provider": row.get("provider", "none"),
        "ollama_model": row.get("ollama_model") or settings.ollama_model,
        "anthropic_model": row.get("anthropic_model") or DEFAULT_MODELS["anthropic"],
        "openai_model": row.get("openai_model"),
        "anthropic_key": _hint(secrets.decrypt(row.get("anthropic_key"))),
        "openai_key": _hint(secrets.decrypt(row.get("openai_key"))),
        "ollama_url": str(settings.ollama_base_url),
        "providers": list(PROVIDERS),
    }


@router.put("/model")
def save_model_settings(
    body: ModelSettings, request: Request, user: User = Depends(current_user)
) -> dict:
    secrets = request.app.state.secrets
    with request.app.state.store.transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT anthropic_key, openai_key FROM model_settings WHERE user_id = ?", (user.id,)
        ).fetchone()
        anthropic_key = existing["anthropic_key"] if existing else None
        openai_key = existing["openai_key"] if existing else None
        if body.anthropic_key:
            anthropic_key = secrets.encrypt(body.anthropic_key.get_secret_value())
        if body.clear_anthropic_key:
            anthropic_key = None
        if body.openai_key:
            openai_key = secrets.encrypt(body.openai_key.get_secret_value())
        if body.clear_openai_key:
            openai_key = None
        if body.provider == "anthropic" and not secrets.decrypt(anthropic_key):
            raise HTTPException(422, "Add a Claude API key to use Claude.")
        if body.provider == "openai" and not secrets.decrypt(openai_key):
            raise HTTPException(422, "Add an OpenAI API key to use ChatGPT.")
        if body.provider == "openai" and not body.openai_model:
            raise HTTPException(422, "Choose an OpenAI model.")
        if body.provider == "ollama" and not body.ollama_model:
            raise HTTPException(422, "Choose an Ollama model.")
        conn.execute(
            "INSERT INTO model_settings (user_id, provider, ollama_model, anthropic_model, "
            "anthropic_key, openai_model, openai_key) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (user_id) DO UPDATE SET provider = excluded.provider, "
            "ollama_model = excluded.ollama_model, anthropic_model = excluded.anthropic_model, "
            "anthropic_key = excluded.anthropic_key, openai_model = excluded.openai_model, "
            "openai_key = excluded.openai_key, updated_at = datetime('now')",
            (
                user.id,
                body.provider,
                body.ollama_model,
                body.anthropic_model,
                anthropic_key,
                body.openai_model,
                openai_key,
            ),
        )
    return get_model_settings(request, user)


@router.delete("/model/keys/{provider}")
def remove_model_key(
    provider: Literal["anthropic", "openai"], request: Request, user: User = Depends(current_user)
) -> dict:
    column = "anthropic_key" if provider == "anthropic" else "openai_key"
    with request.app.state.store.transaction() as conn:
        conn.execute(
            f"UPDATE model_settings SET {column} = NULL, "
            "provider = CASE WHEN provider = ? THEN 'none' ELSE provider END, "
            "updated_at = datetime('now') WHERE user_id = ?",
            (provider, user.id),
        )
    return get_model_settings(request, user)


@router.post("/model/models")
async def available_models(
    body: ModelQuery,
    request: Request,
    user: User = Depends(current_user),
) -> dict:
    """List models; also checks that the key works. Uses the stored key if none is sent."""
    key = body.api_key.get_secret_value() if body.api_key else None
    if not key and body.provider != "ollama":
        with request.app.state.store.transaction() as conn:
            row = conn.execute(
                "SELECT anthropic_key, openai_key FROM model_settings WHERE user_id = ?", (user.id,)
            ).fetchone()
        column = "anthropic_key" if body.provider == "anthropic" else "openai_key"
        key = request.app.state.secrets.decrypt(row[column]) if row else None
    choice = ModelChoice(body.provider, None, key, str(request.app.state.settings.ollama_base_url))
    async with model_client(request, choice) as client:
        client.timeout = 20
        try:
            models = await list_models(choice, client)
        except ProviderError as error:
            raise HTTPException(502, str(error)) from None
    return {"models": models}
