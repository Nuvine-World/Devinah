from contextlib import asynccontextmanager
from threading import Lock

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from devinah.api.auth import router as auth_router
from devinah.api.health import router as health_router
from devinah.api.papers import router as papers_router
from devinah.api.settings import router as settings_router
from devinah.api.study import router as study_router
from devinah.core.config import Settings
from devinah.core.security import SecretBox
from devinah.core.store import Store
from devinah.retrieval.index import LibraryIndex


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with httpx.AsyncClient(
            timeout=config.dependency_timeout_seconds, trust_env=False
        ) as client:
            app.state.http_client = client
            if config.index_on_startup:
                app.state.index.start()
            yield

    app = FastAPI(title="Devinah API", version="0.2.0", lifespan=lifespan)
    app.state.settings = config
    app.state.store = Store(config.state_dir / "devinah.sqlite3")
    if config.owner_password_hash is not None:
        with app.state.store.transaction() as conn:
            conn.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?) "
                "ON CONFLICT (username) DO NOTHING",
                (config.library_owner, config.owner_password_hash.get_secret_value()),
            )
    app.state.secrets = SecretBox(config.state_dir / "secret.key")
    app.state.index = LibraryIndex(config.library_dir, config.state_dir, config.index_workers)
    app.state.user_indexes = {}
    app.state.user_indexes_lock = Lock()
    app.state.login_failures = {}

    @app.middleware("http")
    async def private_api_responses(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/") and request.url.path not in {
            "/api/health",
            "/api/ready",
        }:
            response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, error: RequestValidationError):
        # The default handler includes submitted values, which can be passwords or API keys.
        details = [{key: issue[key] for key in ("loc", "msg", "type")} for issue in error.errors()]
        return JSONResponse(status_code=422, content={"detail": details})

    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type"],
    )
    for router in (health_router, auth_router, papers_router, study_router, settings_router):
        app.include_router(router)
    return app
