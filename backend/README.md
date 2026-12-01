# Devinah API

FastAPI backend for Devinah: paper ingestion, retrieval, study workflows and accounts.

## Run locally

```bash
poetry install
cp .env.example .env
poetry run uvicorn devinah.main:create_app --factory --reload
```

The API is served at http://127.0.0.1:8000 and `GET /api/health` reports liveness.

## Tests

```bash
poetry run pytest
```

## Deploy on Render

The repository root has a `render.yaml` Blueprint that builds this directory's `Dockerfile`.

1. Push the repository to GitHub.
2. In Render, choose New, then Blueprint, and select the repository.
3. Set the prompted environment variables:
   - `DEVINAH_CORS_ORIGINS`: JSON list of allowed frontend origins, e.g. `["https://your-frontend.onrender.com"]`.
   - `DEVINAH_OWNER_PASSWORD_HASH`: password hash for the library owner account.

Render supplies `PORT`; the container reads it at startup. Health check path: `/api/health`.

### Free plan limits

- The service sleeps after about 15 minutes idle; the next request takes up to a minute.
- The disk is ephemeral. Accounts, uploads and the index reset on every restart or deploy.
- `DEVINAH_DATABASE_URL` is only used by the readiness check. Without Postgres it reports as down, but the API still runs.
