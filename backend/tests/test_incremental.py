"""Comprehensive tests for Phase 3 incremental snapshots, change detection, and reuse."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.exceptions import ExternalServiceError, RateLimitError
from app.models.incremental import (
    DependencyRelationship,
    FileAnalysisResult,
    IncrementalAnalysisRun,
    RepositorySnapshot,
)
from app.services.github_service import GitHubRepoSnapshot, compute_sha256
from app.services.incremental.change_detector import detect_file_changes
from app.services.incremental.snapshot_service import SnapshotFileRecord


def _register_repo(client: TestClient, slug: str = "inc-repo") -> dict:
    resp = client.post(
        "/api/v1/repositories",
        json={"url": f"https://github.com/acme/{slug}"},
    )
    assert resp.status_code == 201
    return resp.json()


def _make_snapshot(
    *,
    commit_sha: str,
    files: dict[str, str],
    truncated: bool = False,
) -> tuple[GitHubRepoSnapshot, dict[str, str]]:
    tree_entries = [
        {
            "path": path,
            "type": "blob",
            "size": len(content.encode("utf-8")),
            "sha": hashlib.sha1(content.encode("utf-8")).hexdigest(),
        }
        for path, content in sorted(files.items())
    ]
    snap = GitHubRepoSnapshot(
        owner="acme",
        name="inc-repo",
        url="https://github.com/acme/inc-repo",
        visibility="public",
        description="Incremental test repo",
        primary_language="Python",
        default_branch="main",
        stars=10,
        forks=2,
        watchers=10,
        open_issues_count=0,
        size_kb=64,
        license_name="MIT",
        topics=["python"],
        repo_created_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        repo_updated_at=datetime(2026, 12, 24, tzinfo=timezone.utc),
        languages={"Python": 1000},
        tree_entries=tree_entries,
        tree_truncated=truncated,
        readme_text="# Inc Repo\n\n## Overview\nTest incremental analysis.\n",
        commit_sha=commit_sha,
    )
    return snap, files


def _install_github_mocks(
    monkeypatch: pytest.MonkeyPatch,
    snap: GitHubRepoSnapshot,
    raw_files: dict[str, str],
) -> None:
    monkeypatch.setattr(
        "app.services.incremental.incremental_service.github_service.fetch_repository_snapshot",
        lambda _url: snap,
    )

    def fake_fetch(_owner, _repo, _branch, paths):
        contents = {p: raw_files[p] for p in paths if p in raw_files}
        hashes = {p: compute_sha256(raw_files[p].encode("utf-8")) for p in contents}
        return contents, hashes

    monkeypatch.setattr(
        "app.services.incremental.incremental_service.github_service.fetch_raw_files_with_hashes",
        fake_fetch,
    )


def test_hash_consistency_and_rename_detection_unit() -> None:
    content = b"def hello():\n    return 'world'\n"
    h1 = compute_sha256(content)
    h2 = compute_sha256(content)
    assert h1 == h2
    assert len(h1) == 64

    prev = {
        "old_name.py": SnapshotFileRecord("old_name.py", ".py", "source", 30, h1, "c1"),
        "same.py": SnapshotFileRecord("same.py", ".py", "source", 10, "a" * 64, "c1"),
    }
    curr = {
        "new_name.py": SnapshotFileRecord("new_name.py", ".py", "source", 30, h1, "c2"),
        "same.py": SnapshotFileRecord("same.py", ".py", "source", 10, "a" * 64, "c2"),
    }
    diff = detect_file_changes(prev, curr)
    assert diff.added_count == 1
    assert diff.deleted_count == 1
    assert diff.unchanged_count == 1
    assert diff.renamed_count == 1

    added_entry = next(c for c in diff.changes if c.change_type == "ADDED")
    assert added_entry.file_path == "new_name.py"
    assert added_entry.previous_path == "old_name.py"
    assert added_entry.is_renamed is True


def test_first_time_snapshot_and_unchanged_second_run(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _register_repo(client, "first-and-unchanged")
    repo_id = repo["id"]

    files_v1 = {
        "app.py": "import os\ndef main():\n    return 1\n",
        "utils.py": "def helper():\n    return 2\n",
        "requirements.txt": "fastapi>=0.115.0\n",
    }
    snap1, raw1 = _make_snapshot(commit_sha="sha_commit_1", files=files_v1)
    _install_github_mocks(monkeypatch, snap1, raw1)

    # 1. First-time snapshot creation
    r1 = client.post(f"/api/v1/repositories/{repo_id}/incremental-analyze")
    assert r1.status_code == 200
    run1 = r1.json()
    assert run1["status"] == "completed"
    assert run1["added_count"] == 3
    assert run1["modified_count"] == 0
    assert run1["deleted_count"] == 0
    assert run1["unchanged_count"] == 0
    assert run1["reanalyzed_files_count"] == 2
    assert run1["reused_files_count"] == 0

    # 2. Second analysis with no changes -> reuses cached file analysis
    analyze_calls: list[dict] = []
    from app.services.analysis import source_analyzer

    orig_analyze = source_analyzer.analyze_source_files

    def spy_analyze(file_contents):
        analyze_calls.append(dict(file_contents))
        return orig_analyze(file_contents)

    monkeypatch.setattr(
        "app.services.incremental.incremental_service.analyze_source_files",
        spy_analyze,
    )

    snap2, raw2 = _make_snapshot(commit_sha="sha_commit_1", files=files_v1)
    _install_github_mocks(monkeypatch, snap2, raw2)

    r2 = client.post(f"/api/v1/repositories/{repo_id}/incremental-analyze")
    assert r2.status_code == 200
    run2 = r2.json()
    assert run2["unchanged_count"] == 3
    assert run2["added_count"] == 0
    assert run2["modified_count"] == 0
    assert run2["deleted_count"] == 0
    assert run2["reused_files_count"] == 2
    assert run2["reanalyzed_files_count"] == 0
    assert analyze_calls == [{}]


def test_added_modified_deleted_simultaneous_and_selective_reanalysis(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _register_repo(client, "multi-change")
    repo_id = repo["id"]

    files_v1 = {
        "keep.py": "def stable():\n    return 'ok'\n",
        "mod.py": "def calc():\n    return 1\n",
        "drop.py": "def legacy():\n    return 0\n",
        "requirements.txt": "fastapi>=0.115.0\n",
    }
    snap1, raw1 = _make_snapshot(commit_sha="commit_v1", files=files_v1)
    _install_github_mocks(monkeypatch, snap1, raw1)
    assert client.post(f"/api/v1/repositories/{repo_id}/incremental-analyze").status_code == 200

    # v2: keep.py UNCHANGED, mod.py MODIFIED, drop.py DELETED, add.py ADDED, requirements.txt MODIFIED
    files_v2 = {
        "keep.py": "def stable():\n    return 'ok'\n",
        "mod.py": "import json\ndef calc():\n    return 42\n",
        "add.py": "class NewService:\n    pass\n",
        "requirements.txt": "fastapi>=0.115.0\nsqlalchemy>=2.0.0\n",
    }
    snap2, raw2 = _make_snapshot(commit_sha="commit_v2", files=files_v2)
    _install_github_mocks(monkeypatch, snap2, raw2)

    analyzed_paths: list[str] = []
    from app.services.analysis import source_analyzer

    orig_analyze = source_analyzer.analyze_source_files

    def spy_analyze(file_contents):
        analyzed_paths.extend(sorted(file_contents.keys()))
        return orig_analyze(file_contents)

    monkeypatch.setattr(
        "app.services.incremental.incremental_service.analyze_source_files",
        spy_analyze,
    )

    r2 = client.post(f"/api/v1/repositories/{repo_id}/incremental-analyze")
    assert r2.status_code == 200
    run2 = r2.json()

    assert run2["added_count"] == 1
    assert run2["modified_count"] == 2  # mod.py + requirements.txt
    assert run2["deleted_count"] == 1
    assert run2["unchanged_count"] == 1
    assert run2["manifests_changed"] is True
    assert run2["reused_files_count"] == 1  # keep.py
    assert run2["reanalyzed_files_count"] == 2  # add.py + mod.py
    assert analyzed_paths == ["add.py", "mod.py"]

    # Verify deleted file removed from FileAnalysisResult and Phase 2 dependencies updated
    with session_factory() as db:
        cached_paths = {
            row.file_path
            for row in db.query(FileAnalysisResult).all()
        }
        assert cached_paths == {"keep.py", "mod.py", "add.py"}
        rel_count = db.query(DependencyRelationship).count()
        assert rel_count >= 1

    deps = client.get(f"/api/v1/repositories/{repo_id}/dependencies").json()
    assert {d["name"] for d in deps["items"]} == {"fastapi", "sqlalchemy"}

    # Verify endpoints: snapshots, snapshot detail, changes filter, summary, history, runs
    snaps = client.get(f"/api/v1/repositories/{repo_id}/snapshots").json()
    assert snaps["total"] == 2
    snap_detail = client.get(
        f"/api/v1/repositories/{repo_id}/snapshots/{run2['snapshot_id']}"
    ).json()
    assert len(snap_detail["files"]) == 4

    mod_changes = client.get(
        f"/api/v1/repositories/{repo_id}/changes?change_type=MODIFIED"
    ).json()
    assert mod_changes["total"] == 2

    summary = client.get(f"/api/v1/repositories/{repo_id}/changes/summary").json()
    assert summary["added_count"] == 1
    assert summary["deleted_count"] == 1

    history = client.get(f"/api/v1/repositories/{repo_id}/analysis/history").json()
    assert history["total"] == 2

    runs = client.get(f"/api/v1/repositories/{repo_id}/analysis/runs").json()
    assert runs["total"] == 2
    assert (
        client.get(
            f"/api/v1/repositories/{repo_id}/analysis/runs/{run2['id']}"
        ).status_code
        == 200
    )


def test_truncated_tree_marks_partial_and_never_claims_complete(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _register_repo(client, "truncated-repo")
    snap, raw = _make_snapshot(
        commit_sha="trunc_sha",
        files={"main.py": "print('hi')\n"},
        truncated=True,
    )
    _install_github_mocks(monkeypatch, snap, raw)

    resp = client.post(f"/api/v1/repositories/{repo['id']}/incremental-analyze")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "partially_completed"
    assert body["is_partial"] is True


def test_github_failure_rate_limit_and_interrupted_analysis(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = _register_repo(client, "error-repo")
    repo_id = repo["id"]

    # Rate limit -> 429 and run marked failed
    def raise_rate_limit(_url: str):
        raise RateLimitError("GitHub public API rate limit exceeded.")

    monkeypatch.setattr(
        "app.services.incremental.incremental_service.github_service.fetch_repository_snapshot",
        raise_rate_limit,
    )
    r_429 = client.post(f"/api/v1/repositories/{repo_id}/incremental-analyze")
    assert r_429.status_code == 429

    # Upstream failure -> 503 and run marked failed
    def raise_503(_url: str):
        raise ExternalServiceError("GitHub API unavailable.")

    monkeypatch.setattr(
        "app.services.incremental.incremental_service.github_service.fetch_repository_snapshot",
        raise_503,
    )
    r_503 = client.post(f"/api/v1/repositories/{repo_id}/incremental-analyze")
    assert r_503.status_code == 503

    with session_factory() as db:
        runs = db.query(IncrementalAnalysisRun).all()
        assert len(runs) == 2
        assert all(r.status == "failed" for r in runs)
        assert db.query(RepositorySnapshot).filter(RepositorySnapshot.status == "completed").count() == 0


def test_concurrent_incremental_analysis_blocked_with_409(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    repo = _register_repo(client, "concurrent-inc")
    repo_id = repo["id"]

    with session_factory() as db:
        db.add(
            IncrementalAnalysisRun(
                repository_id=__import__("uuid").UUID(repo_id),
                status="running",
            )
        )
        db.commit()

    resp = client.post(f"/api/v1/repositories/{repo_id}/incremental-analyze")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "ANALYSIS_IN_PROGRESS"
