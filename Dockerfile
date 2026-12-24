# =============================================================================
# GitCode Intelligence — Multi-Stage Production Dockerfile
# =============================================================================
# Builds the React frontend with Vite and packages its static output into the
# Python 3.12 FastAPI runtime image. Served on a single port (0.0.0.0:$PORT).
#
# NOTE: Docker is for local development and CI verification. Do not assume
# Replit deployments use Dockerfiles, and do NOT run Alembic automatically on
# production container startup.

# --- Stage 1: Build React SPA with Vite ---
FROM node:22-alpine AS frontend-builder

WORKDIR /frontend

COPY frontend/package*.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# --- Stage 2: Python 3.12 FastAPI runtime ---
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=production \
    WRITES_ENABLED=false \
    STATIC_DIR=/app/static

WORKDIR /app

COPY backend/requirements.txt /app/requirements.txt
RUN pip install --upgrade pip && pip install -r /app/requirements.txt

COPY backend/alembic.ini /app/alembic.ini
COPY backend/alembic /app/alembic
COPY backend/app /app/app
COPY --from=frontend-builder /frontend/dist /app/static

# Non-root runtime user
RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser \
    && chown -R appuser:appgroup /app
USER appuser

EXPOSE 8000

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
