# Devinah

A local, evidence-grounded research assistant for understanding papers and planning their reproduction.

## Current status

Application code, dependency manifests, database migrations, and runnable services have not been implemented. There are no installation, build, or test commands yet.

## Planned capabilities

- Local PDF ingestion with traceable sections, tables, chunks, and page locations.
- Cited Q&A, explanations, summaries, paper comparisons, and flashcards.
- Reproducibility specifications and editable checklists with explicit evidence gaps.
- Evaluation of retrieval, answers, extraction, citation support, and latency.

## Repository layout

```text
backend/
  src/devinah/
    api/          # HTTP routes and request handling
    core/         # Settings and application lifecycle
    schemas/      # Shared typed records and API contracts
    storage/      # Database repositories and local file storage
    ingestion/    # PDF parsing, normalization, chunking, indexing
    retrieval/    # Dense/keyword search, fusion, reranking
    generation/   # Local model adapter, prompts, citation checks
    workflows/    # Research assistance and reproducibility audits
  migrations/     # Database schema changes
  tests/          # Unit/integration tests and synthetic fixtures
frontend/
  src/
    components/   # Reusable interface elements
    features/     # Library, reader, Q&A, audit, checklist screens
    lib/          # API client and shared utilities
    types/        # Frontend types and generated API contracts
  public/         # Static interface assets
evaluation/       # Dataset adapters, annotations, metrics, run configs/results
scripts/          # Local development and experiment entry points
infra/            # Optional Docker Compose and service configuration
data/             # Ignored local uploads and generated artifacts
  knowledge_base/ # Existing ignored reference PDF collection
```

This layout defines the intended module boundaries. Empty directories contain `.gitkeep` files so Git retains the project structure. Local data remains ignored except for these placeholders.

## Planned stack

Python, FastAPI, and Pydantic; React/Vite and TypeScript; Docling and PyMuPDF; BGE embedding and reranking models; PostgreSQL with pgvector; Ollama with Qwen3; pytest. Exact versions and model sizes will be selected during environment setup after checking compatibility and available hardware.

## Implementation sequence

1. **Local foundation:** configure FastAPI, React/Vite, PostgreSQL/pgvector, and Ollama. Add dependency manifests, typed settings, health checks, and test tooling. Verify that the frontend can reach the API.
2. **Evidence contracts and corpus:** define paper, document, chunk, citation, answer, audit-field, and checklist records. Preserve document hashes and page locations. Select and annotate 15–20 papers, separating development and held-out evaluation examples.
3. **Ingestion and indexing:** parse PDFs with Docling/PyMuPDF, preserve sections and tables, and implement fixed-size and section-aware chunking. Store local BGE embeddings. Ensure repeat ingestion avoids duplicate records and reports parsing failures.
4. **Baseline Q&A:** connect vector retrieval to local generation and a minimal library/question interface. Return inspectable citations and explicitly report insufficient evidence. This is the first functional milestone.
5. **Hybrid retrieval:** combine keyword and vector results, then rerank locally. Keep baseline and proposed configurations selectable for controlled comparisons.
6. **Research workflows:** add summaries, explanations, comparisons, and flashcards. Retrieve separately for each compared paper. Check citation identifiers and claim support separately; a valid identifier alone does not establish support.
7. **Reproducibility audits:** extract datasets, preprocessing, architecture, training settings, and evaluation protocols. Label fields `verified`, `ambiguous`, `contradictory`, or `not_found`. Generate editable, evidence-linked checklists that distinguish author-reported settings from proposed defaults and require human review.
8. **Evaluation and integration:** evaluate QASPER separately from domain-specific audit annotations. Measure retrieval Recall@k/MRR, answer correctness, citation support, extraction precision/recall/F1, missing-detail detection, and latency. Record configurations and failures; test the full workflow and document reproducible startup commands.

Build small tests alongside each stage. Use synthetic or redistribution-permitted fixtures, and keep model-dependent integration tests separate from unit tests. Freeze evaluation splits before prompt tuning. Exact model variants and retrieval settings remain development decisions based on hardware and measured results.

## Local data and development

Keep source PDFs in the existing ignored `data/knowledge_base/` directory. Put uploads, extracted text, and other generated content in ignored `data/`. Commit only permitted evaluation metadata and annotations; never assume a locally available PDF can be redistributed. Keep model weights and secrets out of version control.

Cloud deployment, paid APIs, model training, execution of third-party repository code, and automated reproduction experiments are outside the initial scope.

## Git workflow

The remote `origin` points to the GitHub repository `Devinah`. The repository owner performs all commits and pushes. **Agents must never commit or push.**

Review changes from this directory with `git status --short` and `git diff`. New untracked files must also be opened for review; they are not shown in ordinary `git diff`.
