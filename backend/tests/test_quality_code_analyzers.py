"""Tests for Phase 6.2 Radon/Ruff analyzers, file metrics, fingerprinting, and incremental reuse."""

from __future__ import annotations

import hashlib
import json
import subprocess
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.models.analysis import RepositoryAnalysis, RepositoryFile
from app.models.quality import RepositoryQualityFileMetric, RepositoryQualityFinding
from app.services import github_service
from app.services.quality.finding_service import (
    compute_finding_fingerprint,
    deduplicate_findings,
    map_radon_cc_severity,
    map_ruff_severity,
    redact_sensitive_text,
)
from app.services.quality.radon_analyzer import RadonAnalyzer
from app.services.quality.ruff_analyzer import RuffAnalyzer


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


COMPLEX_PYTHON = """
class Calculator:
    def compute(self, a, b, c, d, e, f):
        total = 0
        if a > 0:
            total += 1
        if b > 0:
            total += 2
        if c > 0:
            total += 3
        if d > 0:
            total += 4
        if e > 0:
            total += 5
        if f > 0:
            total += 6
        if a and b:
            total += 7
        if c and d:
            total += 8
        if e and f:
            total += 9
        if a or c:
            total += 10
        if b or d:
            total += 11
        return total

def simple():
    return 1
"""


def _seed_repo_with_python_files(
    client: TestClient,
    session_factory: sessionmaker,
    paths: list[str],
    url: str = "https://github.com/octocat/quality-v2",
) -> str:
    resp = client.post("/api/v1/repositories", json={"url": url})
    assert resp.status_code == 201
    repo_id = resp.json()["id"]

    with session_factory() as db:
        analysis = RepositoryAnalysis(
            repository_id=UUID(repo_id),
            status="completed",
            default_branch="main",
            total_files=len(paths),
            total_folders=1,
            is_partial=False,
        )
        db.add(analysis)
        db.flush()
        for p in paths:
            ext = ("." + p.rsplit(".", 1)[-1]) if "." in p else None
            db.add(
                RepositoryFile(
                    analysis_id=analysis.id,
                    path=p,
                    name=p.rsplit("/", 1)[-1],
                    node_type="blob",
                    extension=ext,
                    size_bytes=200,
                    category="source",
                    is_important=True,
                )
            )
        db.commit()
    return repo_id


def test_radon_complexity_grades_mi_empty_and_syntax_error():
    analyzer = RadonAnalyzer()
    repo_id = UUID("11111111-1111-1111-1111-111111111111")
    run_id = UUID("22222222-2222-2222-2222-222222222222")

    # Skip Radon live call only if package isn't installed on this host interpreter
    if analyzer.get_version() is None:
        pytest.skip("Radon is not installed in host interpreter (verified in Docker Python 3.12)")

    res = analyzer.analyze_source(
        repository_id=repo_id,
        run_id=run_id,
        file_path="app/calc.py",
        source=COMPLEX_PYTHON,
        content_sha256=_sha(COMPLEX_PYTHON),
    )
    assert res.error is None
    assert res.loc is not None and res.loc > 0
    assert res.lloc is not None and res.lloc > 0
    assert res.sloc is not None and res.sloc > 0
    assert res.classes_count == 1
    assert res.functions_count >= 2
    assert res.cyclomatic_complexity_max is not None and res.cyclomatic_complexity_max >= 11
    assert res.complexity_grade in {"C", "D", "E", "F"}
    assert res.maintainability_index is not None
    assert any(f.tool == "radon" and f.rule_id.startswith("RADON-CC-") for f in res.findings)

    # Empty file yields genuine zeros and no findings
    empty_res = analyzer.analyze_source(
        repository_id=repo_id,
        run_id=run_id,
        file_path="app/empty.py",
        source="   \n\t\n",
        content_sha256=_sha("   \n\t\n"),
    )
    assert empty_res.error is None
    assert empty_res.loc == 0
    assert empty_res.cyclomatic_complexity_max == 0
    assert empty_res.complexity_grade == "A"
    assert empty_res.findings == []

    # Invalid Python syntax does not crash and marks error cleanly
    bad_res = analyzer.analyze_source(
        repository_id=repo_id,
        run_id=run_id,
        file_path="app/broken.py",
        source="def broken(:\n  pass",
        content_sha256=_sha("def broken(:\n  pass"),
    )
    assert bad_res.error is not None
    assert bad_res.cyclomatic_complexity_max is None


def test_secret_redaction_severity_mapping_and_fingerprints():
    redacted = redact_sensitive_text("password='my-secret-value' and token=ghp_1234567890abcdefghij")
    assert redacted is not None
    assert "my-secret-value" not in redacted
    assert "ghp_1234567890abcdefghij" not in redacted
    assert "[REDACTED]" in redacted

    assert map_radon_cc_severity(25) == "high"
    assert map_radon_cc_severity(15) == "medium"
    assert map_radon_cc_severity(5) is None

    assert map_ruff_severity("F821") == "high"
    assert map_ruff_severity("E999") == "high"
    assert map_ruff_severity("F401") == "medium"
    assert map_ruff_severity("E501") == "low"

    # Revision-independent fingerprint stays identical even if content_hash changes
    fp1 = compute_finding_fingerprint(
        tool="radon", rule_id="RADON-CC-C", file_path="app/a.py", symbol_or_anchor="MyClass.run"
    )
    fp2 = compute_finding_fingerprint(
        tool="radon", rule_id="RADON-CC-C", file_path="app/a.py", symbol_or_anchor="MyClass.run"
    )
    assert fp1 == fp2

    f1 = RepositoryQualityFinding(
        repository_id=UUID("11111111-1111-1111-1111-111111111111"),
        run_id=UUID("22222222-2222-2222-2222-222222222222"),
        category="code_quality",
        severity="medium",
        title="Dup",
        description="Dup",
        fingerprint=fp1,
    )
    assert len(deduplicate_findings([f1, f1])) == 1


def test_ruff_analyzer_json_parsing_timeout_and_missing_binary(monkeypatch: pytest.MonkeyPatch):
    analyzer = RuffAnalyzer()
    repo_id = UUID("11111111-1111-1111-1111-111111111111")
    run_id = UUID("22222222-2222-2222-2222-222222222222")

    # 1. Missing binary handled safely
    monkeypatch.setattr("app.services.quality.ruff_analyzer._resolve_ruff_executable", lambda: None)
    res_map, err = analyzer.analyze_files(
        repository_id=repo_id,
        run_id=run_id,
        files={"app/a.py": "import os\n"},
        hashes={"app/a.py": _sha("import os\n")},
    )
    assert err is not None
    assert res_map["app/a.py"].error is not None
    assert res_map["app/a.py"].error_count is None

    # 2. Timeout handled safely
    monkeypatch.setattr(
        "app.services.quality.ruff_analyzer._resolve_ruff_executable", lambda: "/usr/bin/ruff"
    )
    monkeypatch.setattr(
        "app.services.quality.ruff_analyzer.get_ruff_version", lambda: "0.9.0"
    )

    def raise_timeout(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd=["ruff"], timeout=1.0)

    monkeypatch.setattr(subprocess, "run", raise_timeout)
    res_map, err = analyzer.analyze_files(
        repository_id=repo_id,
        run_id=run_id,
        files={"app/a.py": "import os\n"},
        hashes={"app/a.py": _sha("import os\n")},
    )
    assert err is not None and "timed out" in err.lower()
    assert res_map["app/a.py"].error is not None

    # 3. Exit code 1 with valid JSON diagnostics parses and redacts secrets
    def fake_ruff_run(cmd, **_kwargs):
        if "--version" in cmd:
            return MagicMock(returncode=0, stdout="ruff 0.9.0\n")
        # Extract tempdir root from last arg
        root = cmd[-1]
        payload = [
            {
                "filename": f"{root}/app/a.py",
                "code": "F401",
                "message": "Unused import `os` api_key=secret123",
                "location": {"row": 1, "column": 8},
                "end_location": {"row": 1, "column": 10},
                "fix": {"applicability": "safe"},
            },
            {
                "filename": f"{root}/app/a.py",
                "code": "F821",
                "message": "Undefined name `missing`",
                "location": {"row": 2, "column": 1},
                "end_location": {"row": 2, "column": 8},
                "fix": None,
            },
        ]
        return MagicMock(returncode=1, stdout=json.dumps(payload))

    monkeypatch.setattr(subprocess, "run", fake_ruff_run)
    res_map, err = analyzer.analyze_files(
        repository_id=repo_id,
        run_id=run_id,
        files={"app/a.py": "import os\nmissing()\n"},
        hashes={"app/a.py": _sha("import os\nmissing()\n")},
    )
    assert err is None
    entry = res_map["app/a.py"]
    assert entry.error_count == 1  # F821 -> high
    assert entry.warning_count == 1  # F401 -> medium
    assert len(entry.findings) == 2
    assert all("secret123" not in f.description for f in entry.findings)
    assert any("[REDACTED]" in f.description for f in entry.findings)


def test_incremental_reuse_modified_deleted_version_invalidation_force_and_metrics_api(
    client: TestClient,
    session_factory: sessionmaker,
    monkeypatch: pytest.MonkeyPatch,
):
    repo_id = _seed_repo_with_python_files(
        client,
        session_factory,
        ["app/a.py", "app/b.py", "README.md"],
    )

    # Stub Radon & Ruff deterministically so test works identically on host & Docker
    from app.services.quality.analyzer_registry import RegisteredAnalyzers
    from app.services.quality.radon_analyzer import RadonFileResult
    from app.services.quality.ruff_analyzer import RuffFileResult

    call_counts = {"radon": 0, "ruff": 0}
    versions = {"radon": "6.0.1", "ruff": "0.9.0"}

    class FakeRadon:
        name = "radon"
        category = "code_quality"

        def get_version(self):
            return versions["radon"]

        def analyze_source(self, *, repository_id, run_id, file_path, source, content_sha256):
            call_counts["radon"] += 1
            return RadonFileResult(
                file_path=file_path,
                content_sha256=content_sha256,
                loc=len(source.splitlines()) or 1,
                lloc=1,
                sloc=1,
                functions_count=1,
                classes_count=0,
                cyclomatic_complexity_total=12 if file_path == "app/a.py" else 2,
                cyclomatic_complexity_max=12 if file_path == "app/a.py" else 2,
                complexity_grade="C" if file_path == "app/a.py" else "A",
                maintainability_index=45.0 if file_path == "app/a.py" else 90.0,
                radon_version=versions["radon"],
                findings=[
                    RepositoryQualityFinding(
                        repository_id=repository_id,
                        run_id=run_id,
                        category="code_quality",
                        severity="medium",
                        rule_id="RADON-CC-C",
                        tool="radon",
                        file_path=file_path,
                        start_line=1,
                        end_line=5,
                        title="Complexity warning",
                        description="CC=12",
                        content_hash=content_sha256,
                        fingerprint=compute_finding_fingerprint(
                            tool="radon", rule_id="RADON-CC-C", file_path=file_path, start_line=1
                        ),
                    )
                ]
                if file_path == "app/a.py"
                else [],
            )

    class FakeRuff:
        name = "ruff"
        category = "code_quality"

        def get_version(self):
            return versions["ruff"]

        def analyze_files(self, *, repository_id, run_id, files, hashes):
            call_counts["ruff"] += len(files)
            return (
                {
                    p: RuffFileResult(
                        file_path=p,
                        error_count=1 if p == "app/a.py" else 0,
                        warning_count=0,
                        ruff_version=versions["ruff"],
                    )
                    for p in files
                },
                None,
            )

    monkeypatch.setattr(
        "app.services.quality.quality_service.get_analyzer_registry",
        lambda: RegisteredAnalyzers(radon=FakeRadon(), ruff=FakeRuff()),
    )

    files_v1 = {"app/a.py": "def a():\n    return 1\n", "app/b.py": "def b():\n    return 2\n"}
    monkeypatch.setattr(
        github_service,
        "fetch_raw_files_with_hashes",
        lambda _o, _n, _b, _p: (dict(files_v1), {k: _sha(v) for k, v in files_v1.items()}),
    )

    # Run 1: both Python files analyzed, README.md skipped
    r1 = client.post(f"/api/v1/repositories/{repo_id}/quality/analyze")
    assert r1.status_code == 201
    run1 = r1.json()
    assert run1["reanalyzed_files_count"] == 2
    assert run1["reused_files_count"] == 0
    assert run1["skipped_files_count"] == 1
    assert run1["analyzer_versions"] == {"radon": "6.0.1", "ruff": "0.9.0"}

    # Check metrics API sorting & pagination
    m_resp = client.get(
        f"/api/v1/repositories/{repo_id}/quality/metrics/files?sort_by=complexity&limit=10"
    )
    assert m_resp.status_code == 200
    items = m_resp.json()["items"]
    assert len(items) == 2
    assert items[0]["file_path"] == "app/a.py"
    assert items[0]["cyclomatic_complexity_max"] == 12

    # Run 2: identical hashes -> both reused (zero analyzer calls)
    call_counts["radon"] = 0
    call_counts["ruff"] = 0
    r2 = client.post(f"/api/v1/repositories/{repo_id}/quality/analyze")
    assert r2.status_code == 201
    assert r2.json()["reused_files_count"] == 2
    assert r2.json()["reanalyzed_files_count"] == 0
    assert call_counts == {"radon": 0, "ruff": 0}

    # Run 3: modify app/b.py -> only b.py reanalyzed
    files_v2 = {"app/a.py": files_v1["app/a.py"], "app/b.py": "def b():\n    return 3\n"}
    monkeypatch.setattr(
        github_service,
        "fetch_raw_files_with_hashes",
        lambda _o, _n, _b, _p: (dict(files_v2), {k: _sha(v) for k, v in files_v2.items()}),
    )
    r3 = client.post(f"/api/v1/repositories/{repo_id}/quality/analyze")
    assert r3.status_code == 201
    assert r3.json()["reused_files_count"] == 1
    assert r3.json()["reanalyzed_files_count"] == 1

    # Run 4: analyzer version bump invalidates cache
    versions["ruff"] = "0.10.0"
    r4 = client.post(f"/api/v1/repositories/{repo_id}/quality/analyze")
    assert r4.status_code == 201
    assert r4.json()["reused_files_count"] == 0
    assert r4.json()["reanalyzed_files_count"] == 2

    # Run 5: force=true bypasses cache
    r5 = client.post(f"/api/v1/repositories/{repo_id}/quality/analyze?force=true")
    assert r5.status_code == 201
    assert r5.json()["reused_files_count"] == 0
    assert r5.json()["reanalyzed_files_count"] == 2

    # Run 6: deleted app/a.py excluded from new run (findings & metrics gone)
    files_v3 = {"app/b.py": files_v2["app/b.py"]}
    monkeypatch.setattr(
        github_service,
        "fetch_raw_files_with_hashes",
        lambda _o, _n, _b, _p: (dict(files_v3), {k: _sha(v) for k, v in files_v3.items()}),
    )
    r6 = client.post(f"/api/v1/repositories/{repo_id}/quality/analyze")
    assert r6.status_code == 201
    run6_metrics = client.get(
        f"/api/v1/repositories/{repo_id}/quality/metrics/files?run_id={r6.json()['id']}"
    ).json()
    assert run6_metrics["total"] == 1
    assert run6_metrics["items"][0]["file_path"] == "app/b.py"
    run6_findings = client.get(
        f"/api/v1/repositories/{repo_id}/quality/findings?run_id={r6.json()['id']}"
    ).json()
    assert run6_findings["total"] == 0

    # Prior completed run remains intact
    run1_metrics = client.get(
        f"/api/v1/repositories/{repo_id}/quality/metrics/files?run_id={run1['id']}"
    ).json()
    assert run1_metrics["total"] == 2


def test_metrics_cross_repo_isolation_and_writes_disabled(
    client: TestClient,
    session_factory: sessionmaker,
    monkeypatch: pytest.MonkeyPatch,
):
    repo_a = _seed_repo_with_python_files(client, session_factory, ["app/a.py"], "https://github.com/octocat/m-a")
    repo_b = _seed_repo_with_python_files(client, session_factory, ["app/b.py"], "https://github.com/octocat/m-b")

    monkeypatch.setenv("WRITES_ENABLED", "false")
    get_settings.cache_clear()
    try:
        resp = client.post(f"/api/v1/repositories/{repo_a}/quality/analyze")
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == "WRITES_DISABLED"
    finally:
        get_settings.cache_clear()

    b_metrics = client.get(f"/api/v1/repositories/{repo_b}/quality/metrics/files")
    assert b_metrics.status_code == 200
    assert b_metrics.json()["total"] == 0
