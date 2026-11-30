# Devinah

A local, evidence-grounded research assistant for understanding papers and planning their reproduction.

## What works now

The first demo connects a React/TypeScript interface to a FastAPI backend and checks PostgreSQL/pgvector and Ollama model availability. It includes typed configuration, health endpoints, unit tests, and an opt-in integration test. Paper uploads, PDF parsing, Q&A, and reproducibility audits are not implemented yet.

## Prerequisites

- Python 3.11–3.14.
- Node.js 22.12 or newer and npm.
- Docker Desktop, installed and running, for PostgreSQL with pgvector.
- Ollama, installed on the host.

The commands below use macOS/Linux shell syntax. On Windows, virtual-environment executables are under `Scripts/` instead of `bin/`, and environment-variable commands differ. Initial package, container-image, and model downloads need internet access.

## First-time setup

### 1. Open a terminal in the repository

Use the directory containing this README, `backend/`, `frontend/`, and `infra/`. Start each new terminal in this same directory. Replace the example path with your checkout location:

```sh
cd /path/to/Devinah
ls
```

On macOS, if `docker` is not found, run this in each terminal where you use Docker:

```sh
export PATH="/Applications/Docker.app/Contents/Resources/bin:$PATH"
```

### 2. Install Poetry and application dependencies

From the repository root:

```sh
python3 -m venv .tools/poetry
.tools/poetry/bin/python -m pip install --upgrade pip
.tools/poetry/bin/python -m pip install 'poetry>=2.2,<3'

cd backend
../.tools/poetry/bin/poetry env use python3
../.tools/poetry/bin/poetry install --with dev

# Preserve an existing local configuration.
test -f .env || cp .env.example .env

cd ..
npm --prefix frontend ci
```

**Expected:** installation completes without errors. Poetry installs the backend into `backend/.venv/`; npm installs frontend dependencies into `frontend/node_modules/`.

Poetry itself is isolated in `.tools/poetry/`. Commands use its explicit path so no Poetry PATH setup is required. Dependency versions are recorded in `backend/poetry.lock` and `frontend/package-lock.json`. Keep both lockfiles in version control; keep environments and dependencies ignored.

### 3. Start PostgreSQL with pgvector

Open Docker Desktop and wait until its engine is running. From the repository root:

```sh
docker info
docker compose -f infra/compose.yaml up -d
docker compose -f infra/compose.yaml ps
```

**Expected:** the `database` service is running and becomes healthy. This container supplies PostgreSQL; a separate host PostgreSQL installation is not required.

Verify pgvector:

```sh
docker compose -f infra/compose.yaml exec database \
  psql -U devinah -d devinah \
  -c "SELECT extversion FROM pg_extension WHERE extname = 'vector';"
```

**Expected:** one row containing the extension version. If it returns zero rows, enable the extension:

```sh
docker compose -f infra/compose.yaml exec database \
  psql -U devinah -d devinah \
  -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

The database binds to `127.0.0.1:5432` and stores its contents in a named Docker volume. Initialization SQL runs automatically only when that volume is first created.

### 4. Start Ollama and download the model

Check whether Ollama is running:

```sh
ollama list
```

If it reports a connection error, open a separate terminal and run:

```sh
ollama serve
```

Leave that terminal running. If the desktop service already runs Ollama, do not start another copy. Back in your setup terminal:

```sh
ollama pull qwen3:4b
ollama list
```

**Expected:** `qwen3:4b` appears in the list. The initial download can take several minutes and use several gigabytes. The app does not download models automatically.

## Run the application

### 5. Start the backend in its own terminal

Start from the repository root:

```sh
cd backend
../.tools/poetry/bin/poetry run uvicorn \
  devinah.main:create_app \
  --factory \
  --reload \
  --reload-dir src \
  --host 127.0.0.1 \
  --port 8000
```

Leave this terminal running. **Expected:** Uvicorn reports that the server is running at `http://127.0.0.1:8000`. API documentation is at <http://127.0.0.1:8000/docs>.

### 6. Start the frontend in another terminal

Start from the repository root:

```sh
npm --prefix frontend run dev
```

Leave this terminal running and open <http://127.0.0.1:5173>.

**Expected:** the interface shows **Local services ready**, with both **Paper storage** and **Local language model** marked **Ready**. Click **Check again** to verify that refresh works.

The current readiness check confirms that the configured model is available in Ollama. It does not run inference or establish generation quality or memory requirements.

## Test the application

### 7. Run automated checks

Use a separate terminal, starting from the repository root:

```sh
cd backend
../.tools/poetry/bin/poetry check
../.tools/poetry/bin/poetry run pytest tests/unit -v
../.tools/poetry/bin/poetry run ruff check .
../.tools/poetry/bin/poetry run ruff format --check .

cd ..
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

**Expected:** tests pass, lint/format/type checks report no errors, and the frontend build completes. Unit tests mock dependencies and do not require running services. Build output goes into ignored `frontend/dist/`.

With PostgreSQL/pgvector and Ollama running, test real service connections:

```sh
cd backend
DEVINAH_RUN_INTEGRATION=1 \
  ../.tools/poetry/bin/poetry run pytest tests/integration -v
cd ..
```

**Expected:** the integration test passes. It exercises the API against real dependencies using an in-process test client; the Uvicorn and Vite servers are checked separately below. Without `DEVINAH_RUN_INTEGRATION=1`, integration tests are intentionally skipped.

### 8. Verify both servers and the frontend proxy

Keep the backend and frontend terminals running. In your test terminal:

```sh
curl --fail-with-body http://127.0.0.1:8000/api/health
curl --fail-with-body http://127.0.0.1:8000/api/ready
curl --fail-with-body http://127.0.0.1:5173/api/ready
```

| Request | Expected result |
| --- | --- |
| Backend `/api/health` | HTTP 200, `"status":"ok"`; does not check dependencies. |
| Backend `/api/ready` | HTTP 200, `"status":"ready"`, with both dependencies ready. |
| Frontend `/api/ready` | The same readiness report, forwarded through Vite to FastAPI. |

HTTP 503 from readiness means the API responded but a dependency needs attention. Read the returned `detail` fields. Complete the browser check in Step 6 as well; passing unit tests alone does not verify the live demo.

## Daily startup and shutdown

After first-time setup, repeat Steps 3, 5, and 6, and ensure Ollama is running. You do not need to reinstall packages or download the model on every start.

After dependency changes, run these from the repository root:

```sh
cd backend
../.tools/poetry/bin/poetry sync --with dev
cd ..
npm --prefix frontend ci
```

Press **Ctrl+C** in the backend and frontend terminals to stop them. Stop a manually started Ollama server the same way. From the repository root, stop PostgreSQL while preserving its data:

```sh
docker compose -f infra/compose.yaml down
```

Do not add `-v` unless you intentionally want to delete the database volume.

## Configuration and troubleshooting

Backend settings live in ignored `backend/.env`; environment variables override them. Restart the backend after configuration changes.

| Setting | Default / purpose |
| --- | --- |
| `DEVINAH_DATABASE_URL` | `postgresql://devinah:devinah_local@127.0.0.1:5432/devinah` |
| `DEVINAH_OLLAMA_BASE_URL` | `http://127.0.0.1:11434` |
| `DEVINAH_OLLAMA_MODEL` | `qwen3:4b`; must match an installed model tag. |
| `DEVINAH_DEPENDENCY_TIMEOUT_SECONDS` | `3`; timeout for dependency checks. |
| `DEVINAH_CORS_ORIGINS` | JSON list of allowed frontend origins; see `backend/.env.example`. |

The database credentials supplied here are for local development. Keep Compose and backend settings consistent if changing them. Never place credentials in frontend configuration.

Vite forwards `/api` requests to `http://127.0.0.1:8000`. To change that target, copy `frontend/.env.example` to `frontend/.env`, edit `DEVINAH_API_PROXY_TARGET`, and restart Vite.

| Symptom | What to check |
| --- | --- |
| Docker cannot connect | Open Docker Desktop and run `docker info` again. |
| Database is unavailable | Run `docker compose -f infra/compose.yaml ps` and `docker compose -f infra/compose.yaml logs database`; check the database URL. |
| Missing vector extension | Run the extension creation command in Step 3. |
| Ollama is unavailable | Run `ollama list`; start `ollama serve` if needed. |
| Missing model | Pull the exact model named in `DEVINAH_OLLAMA_MODEL`. |
| UI reports API unavailable | Check the backend terminal and `/api/health`; verify the proxy target. |
| Port already in use | Check for an existing application instance before starting another. |
| Permission denied / `EPERM` in an agent session | Run the commands in your own terminal or configure appropriate execution permissions. |

For a prerequisite report, run `python3 scripts/check_environment.py` from the repository root.

## Repository layout

```text
backend/
  src/devinah/
    api/          # HTTP routes
    core/         # Settings, lifecycle, dependency checks
    schemas/      # Typed records and API contracts
    storage/      # Planned database and file persistence
    ingestion/    # Planned parsing, normalization, chunking
    retrieval/    # Planned dense/hybrid retrieval and reranking
    generation/   # Planned local generation and citation checks
    workflows/    # Planned research and audit workflows
  migrations/     # Planned database schema migrations
  tests/          # Unit/integration tests and fixtures
frontend/
  src/
    components/   # Reusable interface elements
    features/     # Workflow screens
    lib/          # API client
    types/        # Frontend contracts
  tests/          # API-client tests
  public/         # Static assets
evaluation/       # Planned corpus metadata, annotations, metrics, results
scripts/          # Development utilities
infra/            # PostgreSQL Compose configuration and initialization SQL
data/
  knowledge_base/ # Local reference PDFs; ignored
```

Empty module directories use `.gitkeep`. Local PDFs, generated data, secrets, environments, and installed dependencies remain ignored.

## Next implementation: evidence contracts and corpus preparation

The next milestone is a **traceable paper catalog and evidence data model**. This prepares ingestion without adding Q&A or model generation yet. Start with 3–5 development PDFs, then curate the planned 15–20-paper evaluation corpus.

### Collaborator tasks, in order

1. **Define the core records in `backend/src/devinah/schemas/`.** Add Pydantic models for `Paper`, `DocumentVersion`, `ParsedBlock`, `Chunk`, and `Citation`. Separate a publication's identity from a particular PDF version. Include document hashes, source references, section paths, physical page locations, and parser/chunker versions. Specify page numbering and text-span conventions explicitly; for example, 1-based physical pages and end-exclusive offsets into a named text record.
2. **Add persistence in `backend/src/devinah/storage/` and `backend/migrations/`.** Choose and document a migration approach in this README. Add versioned schema changes, relationships, and uniqueness constraints. Keep pgvector initialization separate from application-table migrations. Use document hashes to detect exact duplicate files while retaining publication/version relationships.
3. **Implement local catalog registration.** Add a small command under `scripts/` that registers permitted PDFs from `data/knowledge_base/`, records metadata and SHA-256 hashes, and reports duplicates without deleting or modifying originals. Store repository-relative source paths. Registering a document must not claim it has been parsed or indexed. Add read-only catalog list/detail routes under `api/`; the exact route contract should be documented before frontend integration.
4. **Prepare corpus metadata under `evaluation/`.** Record stable paper/document IDs, source links, reuse status, selection rationale, and development/evaluation assignment. Keep alternate versions of the same publication in the same split. Define question/evidence annotation fields and an audit-field labeling guide. Mark unannotated entries clearly; do not invent reference answers or completed evaluation counts.
5. **Add tests and update this README.** Cover invalid records, page/span conventions, hash deduplication, distinct document versions, migration application, catalog persistence, and split leakage. Use synthetic or redistribution-permitted fixtures. Document the new migration and registration commands once they exist.

### Acceptance criteria

- A fresh database can apply the application migrations using a documented command.
- Registering the same PDF twice does not create duplicate document-version records; originals remain unchanged.
- Catalog records survive application restarts and can be listed through the API.
- Evidence records resolve to a specific document version and source location; invalid references are rejected.
- Development/evaluation membership is explicit, with no publication family shared across splits.
- Existing health endpoints, the current UI, and current tests still work; new unit and real-database integration tests pass.
- Commands and design decisions remain in this README. Source PDFs stay ignored.

The milestone after this is **PDF ingestion and indexing**: add Docling/PyMuPDF, preserve sections/tables/pages, implement fixed-size and section-aware chunking, and compute local BGE embeddings. Once ingestion is validated, connect vector retrieval and Ollama for the first cited Q&A workflow.

## Later milestones

1. Baseline Q&A with fixed-size chunks, vector retrieval, and inspectable citations.
2. Section-aware hybrid retrieval with local reranking and comparable baseline settings.
3. Summaries, explanations, paper comparisons, and flashcards.
4. Reproducibility audits with `verified`, `ambiguous`, `contradictory`, and `not_found` fields, plus editable checklists separating reported settings from proposed defaults.
5. Evaluation of retrieval, answers, citations, extracted fields, missing-detail flags, latency, and checklist usefulness. Keep prompt development separate from held-out reporting.

The planned stack adds Docling/PyMuPDF and local BGE embedding/reranking models to the current FastAPI, Pydantic, PostgreSQL/pgvector, Ollama/Qwen3, React/Vite, and TypeScript foundation. Cloud deployment, paid APIs, foundation-model training, automated reproduction experiments, and execution of third-party repository code are outside the initial scope.

## Contribution workflow

Use Poetry from `backend/` to add dependencies and update the lockfile:

```sh
../.tools/poetry/bin/poetry add PACKAGE_NAME
../.tools/poetry/bin/poetry add --group dev PACKAGE_NAME
```

Replace `PACKAGE_NAME` with the dependency being added; choose runtime or development as appropriate. Python uses Ruff and pytest; frontend checks use strict TypeScript and Node's test runner.

The repository owner performs all commits and pushes. **Agents must never commit or push.** Review changes with `git status --short` and `git diff`; inspect new files separately because ordinary `git diff` does not show untracked content.
