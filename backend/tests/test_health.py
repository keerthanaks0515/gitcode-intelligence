"""Tests for liveness, readiness, CORS, SPA fallback, and unknown /api JSON 404s."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import database_identity, get_settings, normalize_database_url
from app.db import session as db_session
from app.db.base import Base
from app.main import create_app


def test_liveness_succeeds_without_database_configured(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "")
    get_settings.cache_clear()
    db_session.reset_engine()

    app = create_app()
    with TestClient(app) as unconfigured_client:
        resp = unconfigured_client.get("/api/v1/health/live")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "service" in body
    assert "environment" in body
    assert "timestamp" in body

    get_settings.cache_clear()
    db_session.reset_engine()


def test_readiness_returns_ready_when_repositories_table_queryable(client: TestClient) -> None:
    resp = client.get("/api/v1/health/ready")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ready"
    assert body["database"] == "connected"


def test_readiness_returns_503_when_repositories_table_missing(
    client: TestClient, db_engine
) -> None:
    Base.metadata.drop_all(bind=db_engine)
    resp = client.get("/api/v1/health/ready")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "not_ready"
    assert body["database"] == "unavailable"


def test_readiness_returns_503_without_leaking_url_when_unconfigured(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "")
    get_settings.cache_clear()
    db_session.reset_engine()

    app = create_app()
    with TestClient(app) as unconfigured_client:
        resp = unconfigured_client.get("/api/v1/health/ready")

    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "not_ready"
    assert body["database"] == "unavailable"
    assert "postgresql" not in resp.text.lower()

    get_settings.cache_clear()
    db_session.reset_engine()


def test_unknown_api_paths_return_json_404_even_with_spa_enabled(
    tmp_path: Path, monkeypatch
) -> None:
    static_dir = tmp_path / "dist"
    static_dir.mkdir()
    index_html = static_dir / "index.html"
    index_html.write_text("<html><body>SPA_INDEX</body></html>", encoding="utf-8")

    monkeypatch.setenv("STATIC_DIR", str(static_dir))
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as spa_client:
        # Unknown /api path MUST return JSON 404, not index.html.
        api_resp = spa_client.get("/api/v1/does-not-exist")
        assert api_resp.status_code == 404
        assert api_resp.headers["content-type"].startswith("application/json")
        assert api_resp.json()["error"]["code"] == "NOT_FOUND"
        assert "SPA_INDEX" not in api_resp.text

        # Bare /api path also returns JSON 404.
        bare_api = spa_client.get("/api")
        assert bare_api.status_code == 404
        assert bare_api.json()["error"]["code"] == "NOT_FOUND"

        # Non-/api frontend route falls back to index.html.
        spa_resp = spa_client.get("/dashboard/overview")
        assert spa_resp.status_code == 200
        assert "SPA_INDEX" in spa_resp.text

    get_settings.cache_clear()


def test_cors_allows_explicit_origin_and_blocks_disallowed(monkeypatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173")
    get_settings.cache_clear()
    app = create_app()

    with TestClient(app) as cors_client:
        allowed = cors_client.get(
            "/api/v1/health/live",
            headers={"Origin": "http://localhost:5173"},
        )
        assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

        disallowed = cors_client.get(
            "/api/v1/health/live",
            headers={"Origin": "https://evil.example.com"},
        )
        assert disallowed.headers.get("access-control-allow-origin") is None

    get_settings.cache_clear()


def test_database_url_normalization_preserves_query_params() -> None:
    raw = "postgresql://user:pass@ep-cool-host.neon.tech/neondb?sslmode=require&channel_binding=require"
    normalized = normalize_database_url(raw)
    assert normalized.startswith("postgresql+psycopg://user:pass@ep-cool-host.neon.tech/neondb?")
    assert "sslmode=require" in normalized
    assert "channel_binding=require" in normalized


def test_database_identity_matches_equivalent_postgres_urls() -> None:
    u1 = "postgresql://u:p@localhost/gitcode?sslmode=require"
    u2 = "postgresql+psycopg://other:secret@localhost:5432/gitcode"
    u3 = "postgresql+psycopg://u:p@localhost:5432/gitcode_test"
    assert database_identity(u1) == database_identity(u2)
    assert database_identity(u1) != database_identity(u3)
