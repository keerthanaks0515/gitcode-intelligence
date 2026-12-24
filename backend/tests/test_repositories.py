"""Tests for repository creation, normalization, duplicates, concurrency, and errors."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.models.repository import Repository


def test_list_repositories_initially_empty(client: TestClient) -> None:
    resp = client.get("/api/v1/repositories")
    assert resp.status_code == 200
    assert resp.json() == {"items": [], "total": 0}


def test_create_and_retrieve_across_separate_sessions(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    resp = client.post(
        "/api/v1/repositories",
        json={"url": "https://github.com/OctoCat/Hello-World.git/"},
    )
    assert resp.status_code == 201
    created = resp.json()

    assert created["provider"] == "github"
    assert created["owner"] == "OctoCat"
    assert created["name"] == "Hello-World"
    assert created["url"] == "https://github.com/OctoCat/Hello-World"
    assert created["normalized_url"] == "https://github.com/octocat/hello-world"
    assert created["created_at"]
    assert set(created.keys()) == {
        "id",
        "url",
        "normalized_url",
        "provider",
        "owner",
        "name",
        "created_at",
    }

    # Verify via a brand-new database session.
    with session_factory() as fresh_db:
        stored = fresh_db.query(Repository).filter(Repository.normalized_url == created["normalized_url"]).one()
        assert str(stored.id) == created["id"]

    # Verify via API list and get-by-id endpoints.
    listed = client.get("/api/v1/repositories")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == created["id"]

    detail = client.get(f"/api/v1/repositories/{created['id']}")
    assert detail.status_code == 200
    assert detail.json()["normalized_url"] == "https://github.com/octocat/hello-world"


@pytest.mark.parametrize(
    "variant_url",
    [
        "https://github.com/octocat/hello-world",
        "https://github.com/octocat/hello-world/",
        "https://github.com/octocat/hello-world.git",
        "https://github.com/OCTOCAT/HELLO-WORLD.GIT/",
        "https://GITHUB.COM/OctoCat/Hello-World",
    ],
)
def test_duplicate_url_variants_return_409(client: TestClient, variant_url: str) -> None:
    first = client.post(
        "/api/v1/repositories",
        json={"url": "https://github.com/OctoCat/Hello-World"},
    )
    assert first.status_code == 201

    dup = client.post("/api/v1/repositories", json={"url": variant_url})
    assert dup.status_code == 409
    body = dup.json()
    assert body["error"]["code"] == "DUPLICATE_REPOSITORY"
    assert isinstance(body["error"]["message"], str)


def test_concurrent_duplicate_submissions_allow_only_one(client: TestClient) -> None:
    worker_count = 5
    barrier = Barrier(worker_count)
    urls = [
        "https://github.com/acme/concurrent-repo",
        "https://github.com/acme/concurrent-repo/",
        "https://github.com/acme/concurrent-repo.git",
        "https://github.com/ACME/Concurrent-Repo",
        "https://github.com/acme/CONCURRENT-REPO.git/",
    ]

    def submit(target_url: str) -> int:
        barrier.wait(timeout=5)
        resp = client.post("/api/v1/repositories", json={"url": target_url})
        return resp.status_code

    with ThreadPoolExecutor(max_workers=worker_count) as pool:
        statuses = list(pool.map(submit, urls))

    assert statuses.count(201) == 1
    assert statuses.count(409) == worker_count - 1


@pytest.mark.parametrize(
    "invalid_url",
    [
        "",
        "   ",
        "http://github.com/acme/repo",
        "ftp://github.com/acme/repo",
        "https://gitlab.com/acme/repo",
        "https://www.github.com/acme/repo",
        "https://github.com:443/acme/repo",
        "https://user:secret@github.com/acme/repo",
        "https://github.com/acme/repo?tab=readme",
        "https://github.com/acme/repo#section",
        "https://github.com/acme/repo/tree/main",
        "https://github.com/acme",
        "https://github.com/",
        "https://github.com/acme/../other",
        "https://github.com/acme/repo/" + ("a" * 500),
        "https://github.com/" + ("a" * 101) + "/repo",
        "https://github.com/acme/" + ("b" * 101),
    ],
)
def test_invalid_urls_return_uniform_422_error(client: TestClient, invalid_url: str) -> None:
    resp = client.post("/api/v1/repositories", json={"url": invalid_url})
    assert resp.status_code == 422
    body = resp.json()
    assert set(body.keys()) == {"error"}
    assert set(body["error"].keys()) == {"code", "message"}
    assert body["error"]["code"] == "VALIDATION_ERROR"


def test_missing_url_field_returns_uniform_422_error(client: TestClient) -> None:
    resp = client.post("/api/v1/repositories", json={})
    assert resp.status_code == 422
    body = resp.json()
    assert set(body.keys()) == {"error"}
    assert body["error"]["code"] == "VALIDATION_ERROR"


def test_writes_disabled_returns_403(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("WRITES_ENABLED", "false")
    get_settings.cache_clear()

    resp = client.post(
        "/api/v1/repositories",
        json={"url": "https://github.com/acme/blocked-repo"},
    )
    assert resp.status_code == 403
    body = resp.json()
    assert body["error"]["code"] == "WRITES_DISABLED"

    get_settings.cache_clear()


def test_production_defaults_writes_enabled_to_false(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("WRITES_ENABLED", raising=False)
    get_settings.cache_clear()

    settings = get_settings()
    assert settings.writes_enabled is False

    get_settings.cache_clear()


def test_get_missing_repository_returns_404(client: TestClient) -> None:
    resp = client.get(f"/api/v1/repositories/{uuid4()}")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"
