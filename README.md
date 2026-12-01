# Devinah

A local, evidence-grounded research assistant for understanding papers and planning their reproduction.

## What works now

Sign in to work with your private library. The existing collection in `data/knowledge_base/` belongs to `monika` by default. Other accounts start with empty libraries and can upload PDFs up to 64 MiB. Everything below runs with Python NLP alone. A language model is optional and only writes prose over passages that have already been found.

| Feature | How it works |
| --- | --- |
| Accounts | Username/password sign-in for provisioned accounts, HttpOnly session cookies, and an email waitlist for new visitors. |
| Document structure | PyMuPDF reads title, first author, year, abstract, author keywords, numbered/IEEE headings, figure and table captions, table cells (on demand), and references. Every chunk keeps its section and 1-based physical page. |
| Ask | A trained intent classifier routes the question; BM25 finds passages; the answer is quoted with page links. If nothing in the paper covers the question, the answer is **Insufficient evidence**. With a model, every sentence must cite a passage; invalid citations are removed and unsupported sentences are marked. |
| Explain | Glossary match plus defining passages; a model may add general background, which is labelled as not from the paper. |
| Compare | 2–4 papers; evidence for each aspect (problem, method, data, results, limitations) and each reported setting is gathered from each paper separately. |
| Flashcards | From reported settings, abbreviations, definitions and key sentences (or model-written cards whose sources are checked). CSV export. |
| Reproducibility audit | Datasets, splits, architecture, backbone, model size, input, augmentation, preprocessing, optimizer, learning rate, schedule, batch size, weight decay, training length, hardware, framework, seeds, code, metrics, protocol, baselines. Each is labelled verified, ambiguous, contradictory or not found, with the sentence and page it came from. A model can review the labels using only those sentences. |
| Checklist | Editable per user and saved automatically. Values reported by the authors are kept apart from suggested defaults, which are marked as assumptions. Markdown export. |

### The five NLP features (no language model)

1. **Library search** — plain-language queries such as `lidar camera calibration by Geiger since 2012` are parsed into keywords, a fuzzy-matched first author (RapidFuzz) and a year range, then ranked with BM25 over NLTK-stemmed text. Title, keywords and abstract count more than the body, so focused papers beat surveys that merely mention a term. Sort by relevance, keywords matched then first author, first author, year, title, or primary keyword.
2. **Topics** — an NMF topic model trained on the library's TF-IDF matrix. Near-identical PDFs are detected and left out of training, and flagged in the library.
3. **Related papers** — LSA (TruncatedSVD) similarity with the shared terms that explain it, plus "cites / cited by" links found by fuzzy-matching each paper's reference list against the library's titles.
4. **Key sentences** — TextRank (NetworkX PageRank over sentence similarity) with near-duplicate removal; each sentence is quoted with its page.
5. **Glossary** — Schwartz–Hearst abbreviation detection and definitional sentences whose subject spaCy parses as a noun phrase.

Supporting models: YAKE key phrases, a TF-IDF + logistic-regression question classifier trained on labelled examples in `nlp/intent.py`, and spaCy PhraseMatcher gazetteers for datasets and metrics.

### Language models (optional)

Open **Profile settings** and choose Claude or ChatGPT. Paste your Anthropic or OpenAI API key, choose **Check key and list models**, select a model, and save. You can replace or remove a saved key from the same screen. The backend encrypts keys per account and returns only a four-character hint. Claude and ChatGPT receive passages relevant to each request. If a model call fails, the NLP result is shown with a note. You can also use a local Ollama model or keep the default NLP-only mode.

### Indexing and storage

On startup the API parses the owner's library in a background process pool (about 30 s for 200 PDFs on a laptop) and caches each parse under `data/.devinah/cache/`. Each other account has its own PDFs and cache under `data/.devinah/libraries/`. Accounts, sessions, waitlist entries, model settings, and checklists live in SQLite at `data/.devinah/devinah.sqlite3`, so the app does not need Docker. PostgreSQL/pgvector stays the target for the evidence catalog described below. Scanned PDFs without a text layer can only match by filename.

## Prerequisites

- Python 3.11–3.14.
- Node.js 22.12 or newer and npm.
- Optional: Docker Desktop (PostgreSQL with pgvector) for the readiness check and the planned evidence catalog.
- Optional: Ollama, for a local language model.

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

Poetry itself is isolated in `.tools/poetry/`. Commands use its explicit path so no Poetry PATH setup is required. Dependency versions are recorded in `backend/poetry.lock` and `frontend/package-lock.json`. Keep both lockfiles in version control; keep environments and dependencies ignored. The lockfile includes the spaCy English model (`en_core_web_sm`), downloaded from the spaCy GitHub releases during install.

If `.venv/bin/python` or `.tools/poetry/bin/poetry` fails with "permission denied", the virtual environments were copied without their symlinks (for example, by a sync tool). Delete `backend/.venv` and `.tools/poetry`, then repeat this step.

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

### 4. Optional: start Ollama and download a model

Skip this step if you will use no model, Claude, or ChatGPT. Check whether Ollama is running:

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

**Expected:** a sign-in page with a **Create an account** link that opens the waitlist form. Each submission saves an email and timestamp in SQLite. Existing accounts keep their credentials. On a fresh local install, create the owner from the repository root using the command below and enter the password at the prompts.

```sh
cd backend
.venv/bin/python -m devinah.core.accounts --create monika
```

After signing in, the **Library** shows your PDFs. A progress line appears while the index is built. For remote setup and data persistence, see the [deployment guide](docs/DEPLOY_FREE.md).

The readiness check below confirms that PostgreSQL and the configured Ollama model are available. The app itself works without either; `/api/ready` reporting 503 does not stop the interface.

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
| `DEVINAH_LIBRARY_DIR` | `data/knowledge_base`; the owner's existing PDFs and uploads. |
| `DEVINAH_LIBRARY_OWNER` | `monika`; the existing or provisioned account that can access the knowledge base. |
| `DEVINAH_OWNER_PASSWORD_HASH` | Optional server secret to create the owner on first boot. Existing passwords take precedence. |
| `DEVINAH_STATE_DIR` | `data/.devinah`; SQLite database, API-key encryption key, other users' PDFs, and parse caches. Ignored by git. |
| `DEVINAH_INDEX_ON_STARTUP` | `true`; parse the library in the background when the API starts. |
| `DEVINAH_INDEX_WORKERS` | `4`; parallel PDF parsing processes for the first index. |
| `DEVINAH_ALLOW_REGISTRATION` | `true`; set `false` to close public waitlist submissions. |
| `DEVINAH_SESSION_DAYS` | `14`; how long a sign-in lasts. |
| `DEVINAH_LLM_TIMEOUT_SECONDS` | `180`; timeout for one language-model request (local models can be slow). |

Back up the state directory and the owner's PDF directory together. The state directory holds the waitlist, other users' PDFs, and the encryption file needed to read saved keys. The default Ollama model in Profile settings comes from `DEVINAH_OLLAMA_MODEL`.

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
| A paper's title or first author is wrong | Titles come from the largest text on page 1, then PDF metadata, then the filename. Rename the file to `Surname_Given_Year_Title.pdf`; the index refreshes when files change. |
| Claude/ChatGPT key rejected | Use **Check key and list models** in Profile settings. |
| Port already in use | Check for an existing application instance before starting another. |
| Permission denied / `EPERM` in an agent session | Run the commands in your own terminal or configure appropriate execution permissions. |

For a prerequisite report, run `python3 scripts/check_environment.py` from the repository root.

## Repository layout

```text
backend/
  src/devinah/
    api/          # HTTP routes: auth, papers, study workflows, settings, health
    core/         # Settings, SQLite store, password hashing and key encryption, readiness
    schemas/      # Typed records and API contracts
    storage/      # Planned PostgreSQL evidence catalog
    ingestion/    # PyMuPDF parsing: structure, captions, tables, references, chunks
    nlp/          # Tokenizing, topics (NMF), TextRank, glossary, intent classifier
    retrieval/    # Library index and cache, BM25 search, LSA similarity, citation links
    generation/   # Ollama/Claude/OpenAI clients; grounded prompts and citation checks
    workflows/    # Ask, explain, compare, flashcards, reproducibility audit, checklist
  migrations/     # Planned database schema migrations
  tests/          # Unit/integration tests; conftest.py builds synthetic PDFs
frontend/
  src/
    components/   # Shared interface pieces (citations, status marks)
    features/     # Screens: auth, library, paper (tabs), compare, topics, settings
    lib/          # API client, hash routing, text/export helpers
    types/        # Frontend contracts
  tests/          # Routing, export and API-client tests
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

PyMuPDF ingestion with sections, tables and pages, and section-aware chunking, already exist in `ingestion/pdf.py` (parse cache keyed by file name, size, modification time and `PARSER_VERSION`). The catalog work should store those records rather than re-implement parsing.

## Later milestones

First versions of Q&A with checked citations, summaries, explanations, comparisons, flashcards, reproducibility audits and editable checklists are implemented (see **What works now**). Remaining:

1. Dense retrieval (local BGE embeddings in pgvector) alongside BM25, with local reranking and comparable baseline settings.
2. Move the parse cache and checklists into the PostgreSQL evidence catalog.
3. Evaluation of retrieval, answers, citations, extracted fields, missing-detail flags, latency, and checklist usefulness. Keep prompt development separate from held-out reporting. The audit's rule-based labels are a baseline for that evaluation.

Claude and ChatGPT are optional, bring-your-own-key providers; the default runs with no model and no network calls. Cloud deployment, foundation-model training, automated reproduction experiments, and execution of third-party repository code are outside the initial scope.

## Contribution workflow

Use Poetry from `backend/` to add dependencies and update the lockfile:

```sh
../.tools/poetry/bin/poetry add PACKAGE_NAME
../.tools/poetry/bin/poetry add --group dev PACKAGE_NAME
```

Replace `PACKAGE_NAME` with the dependency being added; choose runtime or development as appropriate. Python uses Ruff and pytest; frontend checks use strict TypeScript and Node's test runner.

The repository owner performs all commits and pushes. **Agents must never commit or push.** Review changes with `git status --short` and `git diff`; inspect new files separately because ordinary `git diff` does not show untracked content.
