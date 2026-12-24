"""Integration tests for Phase 2 analysis API endpoints and PostgreSQL/ORM persistence."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.models.analysis import RepositoryAnalysis
from app.services.github_service import GitHubRepoSnapshot


def _register_sample_repo(client: TestClient, slug: str = "sample-repo") -> dict:
    resp = client.post(
        "/api/v1/repositories",
        json={"url": f"https://github.com/acme/{slug}"},
    )
    assert resp.status_code == 201
    return resp.json()


def _mock_snapshot(monkeypatch: pytest.MonkeyPatch, *, truncated: bool = False) -> None:
    snapshot = GitHubRepoSnapshot(
        owner="acme",
        name="sample-repo",
        url="https://github.com/acme/sample-repo",
        visibility="public",
        description="Sample full-stack repository",
        primary_language="Python",
        default_branch="main",
        stars=120,
        forks=30,
        watchers=120,
        open_issues_count=4,
        size_kb=512,
        license_name="MIT",
        topics=["fastapi", "react"],
        repo_created_at=datetime(2024, 1, 10, tzinfo=timezone.utc),
        repo_updated_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        languages={"Python": 6000, "TypeScript": 4000},
        tree_entries=[
            {"path": "backend", "type": "tree"},
            {"path": "backend/main.py", "type": "blob", "size": 450},
            {"path": "backend/requirements.txt", "type": "blob", "size": 120},
            {"path": "frontend/package.json", "type": "blob", "size": 200},
            {"path": "Dockerfile", "type": "blob", "size": 150},
            {"path": "README.md", "type": "blob", "size": 300},
        ],
        tree_truncated=truncated,
        readme_text="# Sample Repo\n\n## Overview\nA clean repository intelligence demo.\n",
    )
    raw_files = {
        "backend/main.py": "from fastapi import FastAPI\napp = FastAPI()\n",
        "backend/requirements.txt": "fastapi>=0.115.0\n",
        "frontend/package.json": '{"dependencies": {"react": "^18.3.1"}}',
    }
    monkeypatch.setattr(
        "app.services.analysis_service.github_service.fetch_repository_snapshot",
        lambda _url: snapshot,
    )
    monkeypatch.setattr(
        "app.services.analysis_service.github_service.fetch_raw_file_contents",
        lambda _o, _r, _b, paths: {p: raw_files[p] for p in paths if p in raw_files},
    )


def test_analyze_repository_persists_and_serves_all_endpoints(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_snapshot(monkeypatch)
    repo = _register_sample_repo(client)
    repo_id = repo["id"]

    # Initially not started
    status_before = client.get(f"/api/v1/repositories/{repo_id}/analysis/status")
    assert status_before.status_code == 200
    assert status_before.json()["status"] == "not_started"

    # Run analysis
    analyze_resp = client.post(f"/api/v1/repositories/{repo_id}/analyze")
    assert analyze_resp.status_code == 200
    analysis = analyze_resp.json()
    assert analysis["status"] == "completed"
    assert analysis["stars"] == 120
    assert analysis["license_name"] == "MIT"
    assert analysis["total_files"] == 5
    assert analysis["total_folders"] == 1

    # Verify child endpoints
    assert client.get(f"/api/v1/repositories/{repo_id}/analysis").status_code == 200
    assert client.get(f"/api/v1/repositories/{repo_id}/analysis/status").json()["status"] == "completed"

    files_resp = client.get(f"/api/v1/repositories/{repo_id}/files")
    assert files_resp.status_code == 200
    assert files_resp.json()["total"] == 6

    langs_resp = client.get(f"/api/v1/repositories/{repo_id}/languages")
    assert langs_resp.status_code == 200
    assert langs_resp.json()["items"][0]["name"] == "Python"
    assert langs_resp.json()["items"][0]["percentage"] == 60.0

    tech_resp = client.get(f"/api/v1/repositories/{repo_id}/technologies")
    assert tech_resp.status_code == 200
    tech_names = {t["name"] for t in tech_resp.json()["items"]}
    assert {"FastAPI", "React", "Docker"} <= tech_names

    deps_resp = client.get(f"/api/v1/repositories/{repo_id}/dependencies?search=fast")
    assert deps_resp.status_code == 200
    assert deps_resp.json()["total"] == 1
    assert deps_resp.json()["items"][0]["name"] == "fastapi"

    insights_resp = client.get(f"/api/v1/repositories/{repo_id}/insights")
    assert insights_resp.status_code == 200
    assert insights_resp.json()["total"] == 1
    assert insights_resp.json()["items"][0]["file_path"] == "backend/main.py"

    # Repeated analysis without force=true reuses existing record without duplicating
    repeat_resp = client.post(f"/api/v1/repositories/{repo_id}/analyze")
    assert repeat_resp.status_code == 200
    assert repeat_resp.json()["id"] == analysis["id"]

    with session_factory() as db:
        count = (
            db.query(RepositoryAnalysis)
            .filter(RepositoryAnalysis.repository_id == uuid4() if False else True)
            .count()
        )
        assert count == 1


def test_forced_reanalysis_replaces_without_duplicate_records(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_snapshot(monkeypatch)
    repo = _register_sample_repo(client, "reanalyze-repo")
    repo_id = repo["id"]

    first = client.post(f"/api/v1/repositories/{repo_id}/analyze").json()
    second = client.post(f"/api/v1/repositories/{repo_id}/analyze?force=true").json()
    assert second["id"] != first["id"]

    with session_factory() as db:
        assert db.query(RepositoryAnalysis).count() == 1


def test_analyze_missing_or_invalid_repository_id_and_writes_disabled(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert client.post(f"/api/v1/repositories/{uuid4()}/analyze").status_code == 404
    assert client.post("/api/v1/repositories/not-a-uuid/analyze").status_code == 422

    repo = _register_sample_repo(client, "writes-off")
    monkeypatch.setenv("WRITES_ENABLED", "false")
    get_settings.cache_clear()

    resp = client.post(f"/api/v1/repositories/{repo['id']}/analyze")
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "WRITES_DISABLED"
    get_settings.cache_clear()


def test_analysis_failure_marks_status_failed(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _register_sample_repo(client, "failing-repo")
    repo_id = repo["id"]

    def fail_snapshot(_url: str):
        raise ExternalServiceError("GitHub API unavailable")

    monkeypatch.setattr(
        "app.services.analysis_service.github_service.fetch_repository_snapshot",
        fail_snapshot,
    )

    resp = client.post(f"/api/v1/repositories/{repo_id}/analyze")
    assert resp.status_code == 503

    status_resp = client.get(f"/api/v1/repositories/{repo_id}/analysis/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "failed"
    assert status_resp.json()["error_message"] == "GitHub API unavailable"
