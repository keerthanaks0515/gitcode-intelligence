# GitCode Intelligence — Phase 1 Approved Architecture

## Modular Monolith

### Local Development Topology

```mermaid
flowchart LR
    Browser["Browser"] --> Vite["Vite Dev Server (:5173)"]
    Vite -->|"/api proxy"| FastAPI["FastAPI (:8000)"]
    FastAPI -->|"psycopg 3"| Postgres["PostgreSQL 16"]
```

### Production Topology

```mermaid
flowchart LR
    Browser["Browser"] --> FastAPI["FastAPI (0.0.0.0:$PORT)"]
    FastAPI -->|"/api/v1/*"| API["REST API & Services"]
    FastAPI -->|"/* (SPA fallback)"| Static["Built React SPA (STATIC_DIR)"]
    API -->|"psycopg 3"| Postgres["PostgreSQL 16"]
```

Unknown `/api` and `/api/*` routes always return a JSON `404` error envelope rather than `index.html`.

## Backend Layered Modules

- `app/api/v1/` — HTTP routers (`health.py`, `repositories.py`)
- `app/services/` — Business rules, write gate (`WRITES_ENABLED`), GitHub URL validation & normalization, `IntegrityError` → HTTP `409` translation
- `app/data/` — Synchronous SQLAlchemy 2 query helpers (`repository_store.py`)
- `app/models/` — ORM table definition (`repositories`)
- `app/schemas/` — Pydantic request/response schemas
- `app/core/` — Environment configuration, database URL normalization, safe error handling

## Phase 1 Database Schema (`repositories`)

| Column | Type | Constraints |
| :--- | :--- | :--- |
| `id` | `UUID` | Primary key (application-generated) |
| `url` | `VARCHAR(500)` | `NOT NULL` |
| `normalized_url` | `VARCHAR(500)` | `NOT NULL`, `UNIQUE` |
| `provider` | `VARCHAR(20)` | `NOT NULL` (`github`) |
| `owner` | `VARCHAR(100)` | `NOT NULL` |
| `name` | `VARCHAR(100)` | `NOT NULL` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default current time |

Index: `ix_repositories_created_at_id` on `(created_at DESC, id)`.

---

## Phase 3 Incremental Intelligence Workflow

```mermaid
flowchart TD
    Trigger["POST /api/v1/repositories/{id}/incremental-analyze"] --> Lock{"Active run in progress?"}
    Lock -- Yes --> Conflict["409 ANALYSIS_IN_PROGRESS"]
    Lock -- No --> Fetch["Fetch GitHub commit SHA, tree, languages, README & bounded raw SHA-256s"]
    Fetch --> Diff["Compare SnapshotFile SHA-256 hashes vs previous completed snapshot"]
    Diff --> Unchanged["UNCHANGED: Reuse FileAnalysisResult"]
    Diff --> Changed["ADDED / MODIFIED: Re-analyze source AST & affected manifests"]
    Diff --> Deleted["DELETED: Remove from FileAnalysisResult"]
    Unchanged --> Persist["Atomic DB Transaction: RepositorySnapshot, IncrementalAnalysisRun, FileChange, DependencyRelationship & updated Phase 2 summary"]
    Changed --> Persist
    Deleted --> Persist
```

---

## Phase 4 Hybrid RAG Architecture

```mermaid
flowchart LR
    Q["User Question"] --> API["FastAPI /ai/chat"]
    API --> Ret["Hybrid Retriever (Vector Cosine + Keyword + Path + Symbol + Phase 2/3 Intelligence)"]
    Ret --> Prompt["Bounded Prompt (Untrusted Repo Data Guard)"]
    Prompt --> Provider["AIProvider Abstraction (GeminiProvider / google-genai)"]
    Provider --> Resp["Grounded Answer + File/Line Citations + Saved Conversation"]
```


