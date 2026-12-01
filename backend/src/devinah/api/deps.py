from dataclasses import dataclass

import httpx
from fastapi import Depends, HTTPException, Request

from devinah.core.security import token_digest
from devinah.generation.providers import DEFAULT_MODELS, ModelChoice
from devinah.retrieval.index import LibraryIndex

SESSION_COOKIE = "devinah_session"


@dataclass
class User:
    id: int
    username: str


def current_user(request: Request) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(401, "Sign in to continue.")
    with request.app.state.store.transaction() as conn:
        row = conn.execute(
            "SELECT users.id, users.username FROM sessions "
            "JOIN users ON users.id = sessions.user_id "
            "WHERE sessions.token_hash = ? AND sessions.expires_at > datetime('now')",
            (token_digest(token),),
        ).fetchone()
    if row is None:
        raise HTTPException(401, "Your session has ended. Sign in again.")
    return User(row["id"], row["username"])


def get_index(request: Request, user: User = Depends(current_user)) -> LibraryIndex:
    state = request.app.state
    settings = state.settings
    if user.username.lower() == settings.library_owner.lower():
        return state.index
    with state.user_indexes_lock:
        if user.id not in state.user_indexes:
            directory = settings.state_dir / "libraries" / str(user.id)
            index = LibraryIndex(directory / "papers", directory, settings.index_workers)
            state.user_indexes[user.id] = index
            if settings.index_on_startup:
                index.start()
        return state.user_indexes[user.id]


def document_or_404(index: LibraryIndex, key: str) -> dict:
    try:
        return index.document(key)
    except KeyError:
        raise HTTPException(404, "Paper not found.") from None
    except Exception as error:  # noqa: BLE001 - unreadable PDFs should not crash the API
        raise HTTPException(422, "This PDF could not be read.") from error


def model_choice(request: Request, user: User = Depends(current_user)) -> ModelChoice:
    with request.app.state.store.transaction() as conn:
        row = conn.execute("SELECT * FROM model_settings WHERE user_id = ?", (user.id,)).fetchone()
    settings = request.app.state.settings
    ollama_url = str(settings.ollama_base_url)
    if row is None or row["provider"] == "none":
        return ModelChoice("none", ollama_url=ollama_url)
    secrets = request.app.state.secrets
    provider = row["provider"]
    if provider == "ollama":
        return ModelChoice("ollama", row["ollama_model"] or settings.ollama_model, None, ollama_url)
    if provider == "anthropic":
        model = row["anthropic_model"] or DEFAULT_MODELS["anthropic"]
        return ModelChoice("anthropic", model, secrets.decrypt(row["anthropic_key"]), ollama_url)
    return ModelChoice(
        "openai", row["openai_model"], secrets.decrypt(row["openai_key"]), ollama_url
    )


def model_client(request: Request, choice: ModelChoice) -> httpx.AsyncClient:
    """A client with a long timeout for generation. Tests may inject a transport."""
    settings = request.app.state.settings
    transport = getattr(request.app.state, "model_transport", None)
    return httpx.AsyncClient(
        timeout=httpx.Timeout(settings.llm_timeout_seconds, connect=10),
        transport=transport,
        # Cloud APIs may need the system proxy; local Ollama should never use it.
        trust_env=choice.provider != "ollama",
    )
