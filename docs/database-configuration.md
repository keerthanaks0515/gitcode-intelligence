# Database Configuration & Migration Guide

## Supported Environment Variables

- `APP_ENV` (`development` | `test` | `production`)
- `DATABASE_URL` (application database)
- `TEST_DATABASE_URL` (must point to a **different** database than `DATABASE_URL`)
- `CORS_ORIGINS` (comma-separated or JSON array of explicit origins; wildcards rejected)
- `WRITES_ENABLED` (defaults to `false` in `production`, `true` otherwise)
- `LOG_LEVEL`
- `STATIC_DIR` (path to Vite `frontend/dist` in production)
- `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` (used by Docker Compose)

## Automatic `postgresql://` → `postgresql+psycopg://` Normalization

Replit and many managed PostgreSQL providers supply `postgresql://...` (or `postgres://...`) URLs. `app.core.config.normalize_database_url()` converts the scheme to `postgresql+psycopg://` while preserving host, port, path, and query parameters such as `?sslmode=require`.

Connection strings are never logged or returned in API error responses.

## Local Docker Compose

`docker-compose.yml` defines four services:
1. `db` — PostgreSQL 16 with named persistent volume `gitcode_postgres_data` and `pg_isready` healthcheck.
2. `migrate` — One-off `alembic upgrade head` job waiting for `db`.
3. `api` — FastAPI on port `8000`, non-root user, waiting for `migrate` completion.
4. `web` — Vite dev server on port `5173`, proxying `/api` to `http://api:8000`.

## Replit Development vs. Production Databases

1. Keep separate development and production PostgreSQL databases.
2. Store `DATABASE_URL`, `CORS_ORIGINS`, and `WRITES_ENABLED` in **Tools → Secrets** (never in Git or `VITE_*` variables).
3. Do **not** run `alembic upgrade head` automatically on production startup or build.
4. Generate and inspect migration SQL before applying to production:
   ```bash
   cd backend
   alembic upgrade head --sql
   ```
5. After reviewing the SQL, apply the migration intentionally against the target database.
