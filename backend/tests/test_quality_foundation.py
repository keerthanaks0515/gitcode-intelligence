"""Comprehensive backend tests for Phase 6.1 quality analysis foundation."""

from __future__ import annotations

from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.data import quality_store
from app.models.analysis import RepositoryAnalysis
from app.models.quality import RepositoryQualityFinding
from app.services import github_service
from app.services.quality.quality_service import sanitize_error_message


def _create_repo(
    client: TestClient,
    url: str = "https://github.com/octocat/quality-demo",
) -> str:
    resp = client.post("/api/v1/repositories", json={"url": url})
    assert resp.status_code == 201
    return resp.json()["id"]


def _seed_completed_analysis(session_factory: sessionmaker, repo_id: str) -> None:
    with session_factory() as db:
        db.add(
            RepositoryAnalysis(
                repository_id=UUID(repo_id),
                status="completed",
                default_branch="main",
                total_files=0,
                total_folders=0,
                is_partial=False,
            )
        )
        db.commit()


def _seed_findings(
    session_factory: sessionmaker,
    repo_id: str,
    run_id: str,
) -> None:
    repo_uuid = UUID(repo_id)
    run_uuid = UUID(run_id)
    findings = [
        RepositoryQualityFinding(
            repository_id=repo_uuid,
            run_id=run_uuid,
            category="security",
            severity="critical",
            rule_id="SEC-001",
            tool="test-fixture",
            file_path="app/auth.py",
            start_line=10,
            end_line=12,
            title="Hardcoded secret pattern",
            description="Test security finding",
            evidence="token=[REDACTED]",
            remediation="Use environment variables.",
            confidence="high",
            content_hash="a" * 64,
            fingerprint="fp-sec-1",
        ),
        RepositoryQualityFinding(
            repository_id=repo_uuid,
            run_id=run_uuid,
            category="code_quality",
            severity="medium",
            rule_id="CQ-001",
            tool="test-fixture",
            file_path="app/service.py",
            start_line=40,
            end_line=80,
            title="Long function",
            description="Test code quality finding",
            evidence=None,
            remediation="Split into smaller helpers.",
            confidence="medium",
            content_hash="b" * 64,
            fingerprint="fp-cq-1",
        ),
        RepositoryQualityFinding(
            repository_id=repo_uuid,
            run_id=run_uuid,
            category="technical_debt",
            severity="low",
            rule_id="TD-001",
            tool="test-fixture",
            file_path="app/utils.py",
            start_line=5,
            end_line=5,
            title="TODO marker",
            description="Test technical debt finding",
            evidence=None,
            remediation="Resolve or track in issue tracker.",
            confidence="high",
            content_hash="c" * 64,
            fingerprint="fp-td-1",
        ),
        RepositoryQualityFinding(
            repository_id=repo_uuid,
            run_id=run_uuid,
            category="architecture",
            severity="high",
            rule_id="ARCH-001",
            tool="test-fixture",
            file_path="app/api.py",
            start_line=1,
            end_line=1,
            title="High coupling",
            description="Test architecture finding",
            evidence=None,
            remediation="Reduce module dependencies.",
            confidence="inferred",
            content_hash="d" * 64,
            fingerprint="fp-arch-1",
        ),
    ]
    with session_factory() as db:
        quality_store.save_quality_findings(db, repo_uuid, run_uuid, findings)


def test_empty_quality_and_findings_state(client: TestClient):
    repo_id = _create_repo(client)

    status_resp = client.get(f"/api/v1/repositories/{repo_id}/quality")
    assert status_resp.status_code == 200
    body = status_resp.json()
    assert body["repository_id"] == repo_id
    assert body["has_runs"] is False
    assert body["latest_run"] is None
    assert body["analyzers_registered"] == 2
    assert "score" not in body

    findings_resp = client.get(f"/api/v1/repositories/{repo_id}/quality/findings")
    assert findings_resp.status_code == 200
    assert findings_resp.json() == {"items": [], "total": 0, "limit": 50, "offset": 0}

    runs_resp = client.get(f"/api/v1/repositories/{repo_id}/quality/runs")
    assert runs_resp.status_code == 200
    assert runs_resp.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


def test_create_retrieve_and_no_fabricated_findings_or_scores(
    client: TestClient,
    session_factory: sessionmaker,
    monkeypatch: pytest.MonkeyPatch,
):
    repo_id = _create_repo(client)
    _seed_completed_analysis(session_factory, repo_id)
    monkeypatch.setattr(
        github_service,
        "fetch_raw_files_with_hashes",
        lambda _o, _n, _b, _p: ({}, {}),
    )

    create_resp = client.post(f"/api/v1/repositories/{repo_id}/quality/analyze")
    assert create_resp.status_code == 201
    run = create_resp.json()
    assert run["repository_id"] == repo_id
    assert run["status"] == "completed"
    assert run["partial"] is False
    assert run["reanalyzed_files_count"] == 0
    assert run["reused_files_count"] == 0
    assert run["started_at"] is not None
    assert run["completed_at"] is not None
    assert run["duration_ms"] is not None and run["duration_ms"] >= 0
    assert "score" not in run
    assert "overall_score" not in run

    latest_resp = client.get(f"/api/v1/repositories/{repo_id}/quality")
    assert latest_resp.status_code == 200
    latest = latest_resp.json()
    assert latest["has_runs"] is True
    assert latest["latest_run"]["run"]["id"] == run["id"]
    assert latest["latest_run"]["total_findings"] == 0
    assert "overall_score" not in latest["latest_run"]

    single_resp = client.get(f"/api/v1/repositories/{repo_id}/quality/runs/{run['id']}")
    assert single_resp.status_code == 200
    assert single_resp.json()["id"] == run["id"]


def test_quality_run_history_and_pagination(
    client: TestClient,
    session_factory: sessionmaker,
    monkeypatch: pytest.MonkeyPatch,
):
    repo_id = _create_repo(client)
    _seed_completed_analysis(session_factory, repo_id)
    monkeypatch.setattr(
        github_service,
        "fetch_raw_files_with_hashes",
        lambda _o, _n, _b, _p: ({}, {}),
    )

    created_ids = []
    for _ in range(3):
        resp = client.post(f"/api/v1/repositories/{repo_id}/quality/analyze")
        assert resp.status_code == 201
        created_ids.append(resp.json()["id"])

    page1 = client.get(f"/api/v1/repositories/{repo_id}/quality/runs?limit=2&offset=0")
    assert page1.status_code == 200
    b1 = page1.json()
    assert b1["total"] == 3
    assert len(b1["items"]) == 2
    assert b1["limit"] == 2
    assert b1["offset"] == 0

    page2 = client.get(f"/api/v1/repositories/{repo_id}/quality/runs?limit=2&offset=2")
    assert page2.status_code == 200
    b2 = page2.json()
    assert b2["total"] == 3
    assert len(b2["items"]) == 1
    assert set(created_ids) == {i["id"] for i in b1["items"] + b2["items"]}


def test_findings_pagination_and_filters(
    client: TestClient,
    session_factory: sessionmaker,
    monkeypatch: pytest.MonkeyPatch,
):
    repo_id = _create_repo(client)
    _seed_completed_analysis(session_factory, repo_id)
    monkeypatch.setattr(
        github_service,
        "fetch_raw_files_with_hashes",
        lambda _o, _n, _b, _p: ({}, {}),
    )
    run_id = client.post(f"/api/v1/repositories/{repo_id}/quality/analyze").json()["id"]
    _seed_findings(session_factory, repo_id, run_id)

    p1 = client.get(f"/api/v1/repositories/{repo_id}/quality/findings?limit=2&offset=0")
    assert p1.status_code == 200
    assert p1.json()["total"] == 4
    assert len(p1.json()["items"]) == 2

    sec = client.get(f"/api/v1/repositories/{repo_id}/quality/findings?category=security")
    assert sec.status_code == 200
    assert sec.json()["total"] == 1
    assert sec.json()["items"][0]["rule_id"] == "SEC-001"

    high = client.get(f"/api/v1/repositories/{repo_id}/quality/findings?severity=high")
    assert high.status_code == 200
    assert high.json()["total"] == 1
    assert high.json()["items"][0]["category"] == "architecture"

    summary = client.get(f"/api/v1/repositories/{repo_id}/quality").json()["latest_run"]
    assert summary["total_findings"] == 4
    assert summary["counts_by_severity"]["critical"] == 1
    assert summary["counts_by_severity"]["high"] == 1
    assert summary["counts_by_severity"]["medium"] == 1
    assert summary["counts_by_severity"]["low"] == 1
    assert summary["counts_by_severity"]["info"] == 0
    assert summary["counts_by_category"]["security"] == 1
    assert summary["counts_by_category"]["code_quality"] == 1
    assert summary["counts_by_category"]["technical_debt"] == 1
    assert summary["counts_by_category"]["architecture"] == 1


def test_invalid_category_and_severity_return_uniform_422(client: TestClient):
    repo_id = _create_repo(client)

    bad_cat = client.get(f"/api/v1/repositories/{repo_id}/quality/findings?category=unknown_cat")
    assert bad_cat.status_code == 422
    assert bad_cat.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_sev = client.get(f"/api/v1/repositories/{repo_id}/quality/findings?severity=extreme")
    assert bad_sev.status_code == 422
    assert bad_sev.json()["error"]["code"] == "VALIDATION_ERROR"


def test_missing_repository_missing_run_and_cross_repo_isolation(
    client: TestClient,
    session_factory: sessionmaker,
    monkeypatch: pytest.MonkeyPatch,
):
    missing_id = "00000000-0000-0000-0000-000000000099"
    for method, path in (
        ("POST", f"/api/v1/repositories/{missing_id}/quality/analyze"),
        ("GET", f"/api/v1/repositories/{missing_id}/quality"),
        ("GET", f"/api/v1/repositories/{missing_id}/quality/findings"),
        ("GET", f"/api/v1/repositories/{missing_id}/quality/runs"),
        ("GET", f"/api/v1/repositories/{missing_id}/quality/runs/{missing_id}"),
        ("GET", f"/api/v1/repositories/{missing_id}/quality/metrics/files"),
    ):
        resp = client.request(method, path)
        assert resp.status_code == 404
        assert resp.json()["error"]["code"] == "NOT_FOUND"

    repo_a = _create_repo(client, "https://github.com/octocat/quality-a")
    repo_b = _create_repo(client, "https://github.com/octocat/quality-b")
    _seed_completed_analysis(session_factory, repo_a)
    monkeypatch.setattr(
        github_service,
        "fetch_raw_files_with_hashes",
        lambda _o, _n, _b, _p: ({}, {}),
    )
    run_a = client.post(f"/api/v1/repositories/{repo_a}/quality/analyze").json()["id"]

    miss_run = client.get(f"/api/v1/repositories/{repo_a}/quality/runs/{missing_id}")
    assert miss_run.status_code == 404
    assert miss_run.json()["error"]["code"] == "NOT_FOUND"

    cross = client.get(f"/api/v1/repositories/{repo_b}/quality/runs/{run_a}")
    assert cross.status_code == 404
    assert cross.json()["error"]["code"] == "NOT_FOUND"

    cross_findings = client.get(f"/api/v1/repositories/{repo_b}/quality/findings?run_id={run_a}")
    assert cross_findings.status_code == 404
    assert cross_findings.json()["error"]["code"] == "NOT_FOUND"


def test_writes_disabled_blocks_quality_analyze(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
):
    repo_id = _create_repo(client)
    monkeypatch.setenv("WRITES_ENABLED", "false")
    get_settings.cache_clear()
    try:
        resp = client.post(f"/api/v1/repositories/{repo_id}/quality/analyze")
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "WRITES_DISABLED"
    finally:
        get_settings.cache_clear()


def test_run_status_transitions_and_safe_error_handling(
    client: TestClient,
    session_factory: sessionmaker,
):
    repo_id = _create_repo(client)
    repo_uuid = UUID(repo_id)

    with session_factory() as db:
        run = quality_store.create_quality_run(db, repo_uuid, status="pending")
        assert run.status == "pending"

        running = quality_store.update_quality_run_status(
            db, repo_uuid, run.id, status="running"
        )
        assert running is not None and running.status == "running"

        failed = quality_store.fail_quality_run(
            db,
            repo_uuid,
            run.id,
            error_code="SCANNER_ERROR",
            error_message=sanitize_error_message("Failed with api_key=supersecret123"),
        )
        assert failed is not None
        assert failed.status == "failed"
        assert failed.partial is True
        assert "supersecret123" not in (failed.error_message or "")
        assert "[REDACTED]" in (failed.error_message or "")


def test_db_check_constraints_reject_invalid_category_and_severity(
    client: TestClient,
    session_factory: sessionmaker,
):
    repo_id = _create_repo(client)
    with session_factory() as db:
        run = quality_store.create_quality_run(db, UUID(repo_id), status="pending")
        bad_finding = RepositoryQualityFinding(
            repository_id=UUID(repo_id),
            run_id=run.id,
            category="not_a_category",
            severity="high",
            title="Invalid",
            description="Invalid category test",
            fingerprint="bad-cat-fp",
        )
        db.add(bad_finding)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
