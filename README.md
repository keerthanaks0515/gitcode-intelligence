# GitCode Intelligence — Phases 1–5

AI-Powered Git Repository Analysis and Incremental Code Intelligence Platform.

- **Phase 1:** Modular monolith foundation (React 18 + TypeScript + Vite + Tailwind CSS, FastAPI + SQLAlchemy 2 + PostgreSQL 16 + Alembic, Docker Compose, Replit, GitHub Actions CI).
- **Phase 2:** Complete GitHub Public Repository Integration & Intelligence Engine (unauthenticated GitHub REST API, recursive file-tree analysis, language byte/file analytics, evidence-based technology detection, dependency manifest parsing, deterministic README extraction, safe static source-file inspection, and PostgreSQL persistence).
- **Phase 3:** Incremental Repository Intelligence (commit-SHA snapshots, deterministic SHA-256 file hashing, `ADDED` / `MODIFIED` / `DELETED` / `UNCHANGED` + rename detection, selective re-analysis & unchanged result reuse, dependency impact relationships, analysis run history, and Change Explorer UI).
- **Phase 4:** AI-Powered Repository Intelligence (provider abstraction with Google `google-genai` `GeminiProvider`, semantic AST/Markdown chunking, rate-limited resumable embeddings, hybrid vector + keyword + symbol + dependency retrieval, prompt-injection-safe RAG Q&A with file/line citations, and per-repository conversations).
- **Phase 5:** Advanced Code Intelligence & Dependency Graph (Python AST + JS/TS symbol extraction, FastAPI/Flask/Express/Django route & SQLAlchemy model detection, NetworkX-backed PostgreSQL dependency graph with evidence & confidence, incremental hash-based graph updates, direct/transitive change impact analysis, React Flow interactive graph UI, and graph-grounded RAG retrieval).

> **Scope & Security Boundaries:**
> - **Public GitHub repositories only (`https://github.com/{owner}/{repo}`).** Private repository authentication / Personal Access Tokens are **not** implemented yet.
> - **No submitted repository code is ever executed**, and no `npm install` / `pip install` is ever run against submitted repositories.
> - No GitHub OAuth, repository cloning, embeddings/RAG, chatbot, or webhooks in Phase 2.

---

## Architecture

- **Local Dev:** `Browser → Vite (:5173) → /api proxy → FastAPI (:8000) → PostgreSQL 16`
- **Production:** `Browser → FastAPI (0.0.0.0:$PORT) → /api/v1/* & built React SPA (STATIC_DIR) → PostgreSQL 16`
- Unknown `/api` and `/api/*` paths always return JSON `404` (`{"error":{"code":"NOT_FOUND","message":"..."}}`), never `index.html`.

### Phase 2 Analysis Capabilities

1. **GitHub Public REST API Integration** (`api.github.com` & `raw.githubusercontent.com` only, configurable timeouts, no PAT):
   - Metadata (`GET /repos/{owner}/{repo}`)
   - Language byte counts (`GET /repos/{owner}/{repo}/languages`)
   - Recursive Git tree (`GET /repos/{owner}/{repo}/git/trees/{branch}?recursive=1`)
   - README (`GET /repos/{owner}/{repo}/readme`)
2. **File & Folder Structure Analysis:** Excludes generated/vendor directories (`node_modules`, `dist`, `build`, `.git`, `__pycache__`, etc.), binary files, and oversized files (`ANALYSIS_MAX_FILE_BYTES`), enforces `ANALYSIS_MAX_FILES`, and reports truncated/partial trees clearly.
3. **Programming Language Detection:** Combines GitHub byte percentages with file-tree extension counts.
4. **Deterministic Technology Detection:** Evidence-backed detection from manifests & configs (`package.json`, `requirements.txt`, `pyproject.toml`, `pom.xml`, `go.mod`, `Cargo.toml`, `Dockerfile`, `docker-compose.yml`, `tsconfig.json`, `vite.config.*`, `next.config.*`, `angular.json`).
5. **Dependency Analysis:** Parses `package.json`, `requirements.txt`, `pyproject.toml`, `pom.xml`, `go.mod`, and `Cargo.toml` without installing packages; reports unsupported manifests (`Pipfile`, `build.gradle`, `composer.json`, `Gemfile`).
6. **README & Architecture Report:** Deterministic Markdown extraction separating **detected facts** from **inferred observations**.
7. **Static Source-File Intelligence:** Python `ast` inspection for `.py` and lightweight structural parsing for `.js`, `.jsx`, `.ts`, `.tsx`, `.java`, `.go`, `.cpp`, `.c` (capped at `ANALYSIS_MAX_INSPECTED_FILES`).

---

## API Endpoints

### Phase 1
- `GET /api/v1/health/live` — Liveness probe (no DB required)
- `GET /api/v1/health/ready` — Readiness probe (checks `repositories` table)
- `POST /api/v1/repositories` — Validate, normalize, and register `https://github.com/{owner}/{repo}`
- `GET /api/v1/repositories` — List registered repositories
- `GET /api/v1/repositories/{id}` — Get repository by UUID

### Phase 2
- `POST /api/v1/github/metadata` — Quick public GitHub metadata inspection
- `POST /api/v1/repositories/{repository_id}/analyze` — Run (or reuse) full intelligence analysis (`?force=true` to re-run)
- `GET /api/v1/repositories/{repository_id}/analysis` — Latest analysis snapshot & report
- `GET /api/v1/repositories/{repository_id}/analysis/status` — Current status (`not_started`, `pending`, `running`, `completed`, `partially_completed`, `failed`)
- `GET /api/v1/repositories/{repository_id}/files` — Paginated file/folder tree (`category`, `extension`)
- `GET /api/v1/repositories/{repository_id}/languages` — Language byte & file counts
- `GET /api/v1/repositories/{repository_id}/technologies` — Detected technologies with file evidence
- `GET /api/v1/repositories/{repository_id}/dependencies` — Searchable/paginated dependencies (`search`, `ecosystem`)
- `GET /api/v1/repositories/{repository_id}/insights` — Paginated static source-code insights

### Phase 3 (Incremental Intelligence)
- `POST /api/v1/repositories/{repository_id}/incremental-analyze` — Fetch latest snapshot, compare SHA-256 hashes, reuse unchanged analysis, selectively re-analyze changed files
- `GET /api/v1/repositories/{repository_id}/snapshots` — List repository snapshots
- `GET /api/v1/repositories/{repository_id}/snapshots/{snapshot_id}` — Snapshot metadata and per-file SHA-256 hashes
- `GET /api/v1/repositories/{repository_id}/changes` — List detected file changes (`run_id`, `change_type`, pagination)
- `GET /api/v1/repositories/{repository_id}/changes/summary` — Latest incremental diff summary
- `GET /api/v1/repositories/{repository_id}/analysis/history` — Analysis runs linked to current & previous snapshots
- `GET /api/v1/repositories/{repository_id}/analysis/runs` — List incremental analysis runs
- `GET /api/v1/repositories/{repository_id}/analysis/runs/{run_id}` — Get a single incremental analysis run

### Phase 4 (AI Repository Assistant & RAG)
- `GET /api/v1/ai/status` — AI provider & embedding configuration status (no secrets exposed)
- `POST /api/v1/repositories/{repository_id}/ai/index` — Build or refresh semantic chunks & embeddings (`?force=true` supported)
- `GET /api/v1/repositories/{repository_id}/ai/index` — Knowledge index status
- `GET /api/v1/repositories/{repository_id}/ai/conversations` — List conversations for a repository
- `GET /api/v1/repositories/{repository_id}/ai/conversations/{conversation_id}/messages` — List messages in a conversation
- `POST /api/v1/repositories/{repository_id}/ai/chat` — Ask natural-language questions grounded in retrieved repository evidence

### Phase 5 (Code Intelligence Graph & Impact Analysis)
- `POST /api/v1/repositories/{repository_id}/graph/analyze` — Build or incrementally update the dependency graph (`?force=true` to bypass hash reuse)
- `GET /api/v1/repositories/{repository_id}/graph` — Graph overview with nodes, edges, and type counts (`node_type`, `relationship_type`, `search`)
- `GET /api/v1/repositories/{repository_id}/graph/nodes` — Paginated graph nodes (`node_type`, `search`, `file_path`)
- `GET /api/v1/repositories/{repository_id}/graph/edges` — Paginated graph edges (`relationship_type`, `node_key`)
- `GET /api/v1/repositories/{repository_id}/symbols` — Paginated extracted symbols (`symbol_type`, `language`, `search`, `file_path`)
- `GET /api/v1/repositories/{repository_id}/impact` — Direct & transitive static reverse-dependency impact analysis (`target`, `max_depth`)

**Supported Node Types:** `repository`, `directory`, `file`, `module`, `class`, `function`, `method`, `api_endpoint`, `database_model`, `external_dependency`.
**Supported Relationship Types:** `CONTAINS`, `DEFINES`, `IMPORTS`, `CALLS`, `INHERITS`, `EXPOSES`, `USES`, `DEPENDS_ON`, `RELATES_TO`.
**Supported Languages:** Python (AST), JavaScript, and TypeScript.
**Confidence Levels:** `detected`, `inferred`, `unresolved`.

#### Phase 5 Environment Variables
- `GRAPH_MAX_FILES` (default `80`)
- `GRAPH_MAX_NODES` (default `1000`)
- `GRAPH_MAX_EDGES` (default `2500`)

---

## Environment Setup & Docker Startup (Windows PowerShell)

```powershell
Copy-Item .env.example .env
notepad .env   # set POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD (never commit .env)

docker compose up --build -d
docker compose ps
```

Services:
- `db`: PostgreSQL 16 (named volume `gitcode_postgres_data`, `pg_isready` health check)
- `migrate`: One-off `alembic upgrade head` job (`20261223_0001` + `20261223_0002`)
- `api`: FastAPI on `http://localhost:8000` (non-root user)
- `web`: Vite dev server on `http://localhost:5173` (proxies `/api` → `http://api:8000`)

### Phase 2 Environment Variables
- `GITHUB_API_TIMEOUT_SECONDS` (default `15.0`)
- `ANALYSIS_MAX_FILES` (default `500`)
- `ANALYSIS_MAX_FILE_BYTES` (default `200000`)
- `ANALYSIS_MAX_INSPECTED_FILES` (default `25`)

---

## Running Tests

### Backend (`pytest`)
```powershell
cd backend
$env:DATABASE_URL="postgresql+psycopg://<user>:<password>@localhost:5432/gitcode_main"
$env:TEST_DATABASE_URL="postgresql+psycopg://<user>:<password>@localhost:5432/gitcode_test"
alembic upgrade head
pytest
```
Tests **refuse to run** if `TEST_DATABASE_URL` points to the same database as `DATABASE_URL`. For offline unit smoke testing without PostgreSQL, set `$env:ALLOW_SQLITE_TESTS="1"`.

### Frontend (`Vitest` & Build)
```powershell
cd frontend
npm test
npm run build
```
Phase 3 Incremental Analysis Verification.
