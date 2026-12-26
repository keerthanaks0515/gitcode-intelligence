"""Automated tests for Phase 5 symbol extraction, dependency graph, impact analysis, APIs, and RAG integration."""

from __future__ import annotations

import hashlib
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.models.analysis import RepositoryAnalysis, RepositoryDependency, RepositoryFile
from app.models.graph import RepositoryGraphNode
from app.services import github_service
from app.services.ai.retriever import _build_intelligence_summary
from app.services.graph.graph_builder import build_repository_graph
from app.services.graph.symbol_extractor import extract_file_symbols


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _seed_repo_with_analysis(client: TestClient, session_factory: sessionmaker, url: str = "https://github.com/octocat/graph-demo") -> str:
    resp = client.post("/api/v1/repositories", json={"url": url})
    assert resp.status_code == 201
    repo_id = resp.json()["id"]

    with session_factory() as db:
        analysis = RepositoryAnalysis(
            repository_id=UUID(repo_id),
            status="completed",
            default_branch="main",
            total_files=4,
            total_folders=1,
            is_partial=False,
        )
        db.add(analysis)
        db.flush()

        db.add_all(
            [
                RepositoryFile(
                    analysis_id=analysis.id,
                    path="app/models.py",
                    name="models.py",
                    node_type="blob",
                    extension=".py",
                    size_bytes=200,
                    category="source",
                    is_important=True,
                ),
                RepositoryFile(
                    analysis_id=analysis.id,
                    path="app/service.py",
                    name="service.py",
                    node_type="blob",
                    extension=".py",
                    size_bytes=200,
                    category="source",
                    is_important=True,
                ),
                RepositoryFile(
                    analysis_id=analysis.id,
                    path="app/api.py",
                    name="api.py",
                    node_type="blob",
                    extension=".py",
                    size_bytes=200,
                    category="source",
                    is_important=True,
                ),
                RepositoryFile(
                    analysis_id=analysis.id,
                    path="frontend/routes.ts",
                    name="routes.ts",
                    node_type="blob",
                    extension=".ts",
                    size_bytes=200,
                    category="source",
                    is_important=True,
                ),
                RepositoryDependency(
                    analysis_id=analysis.id,
                    name="fastapi",
                    version_requirement=">=0.115",
                    scope="production",
                    ecosystem="pypi",
                    source_manifest="requirements.txt",
                ),
            ]
        )
        db.commit()

    return repo_id


SAMPLE_MODELS_PY = """
from sqlalchemy import ForeignKey
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)

class Repo(Base):
    __tablename__ = "repos"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    owner: Mapped[User] = relationship("User")
"""

SAMPLE_SERVICE_PY = """
from app.models import Repo

def get_repo_summary(repo_id: int) -> dict:
    return {"id": repo_id}

class RepoService:
    def fetch(self, repo_id: int) -> dict:
        return get_repo_summary(repo_id)
"""

SAMPLE_API_PY = """
from fastapi import APIRouter
from app.service import get_repo_summary

router = APIRouter()

@router.get("/repos/{repo_id}")
def read_repo(repo_id: int):
    return get_repo_summary(repo_id)
"""

SAMPLE_ROUTES_TS = """
import express from 'express';
import { BaseHandler } from './base';

export class RepoController extends BaseHandler {}
export function listRepos() { return []; }
export const healthCheck = () => ({ ok: true });

app.get('/api/repos', listRepos);
"""


def test_python_symbol_route_model_and_relationship_extraction():
    models_res = extract_file_symbols("app/models.py", SAMPLE_MODELS_PY)
    assert models_res is not None
    assert models_res.language == "Python"
    sym_types = {(s.name, s.symbol_type) for s in models_res.symbols}
    assert ("User", "database_model") in sym_types
    assert ("Repo", "database_model") in sym_types
    rel_types = {(r.relationship_type, r.target_name) for r in models_res.relations}
    assert ("RELATES_TO", "users") in rel_types
    assert ("RELATES_TO", "User") in rel_types
    assert ("INHERITS", "Base") in rel_types

    api_res = extract_file_symbols("app/api.py", SAMPLE_API_PY)
    assert api_res is not None
    assert any(s.symbol_type == "api_endpoint" and s.name == "GET /repos/{repo_id}" for s in api_res.symbols)
    assert any(r.relationship_type == "EXPOSES" and r.target_name == "GET /repos/{repo_id}" for r in api_res.relations)
    assert any(r.relationship_type == "USES" and r.target_name == "read_repo" for r in api_res.relations)
    assert any(r.relationship_type == "CALLS" and r.target_name == "get_repo_summary" for r in api_res.relations)


def test_python_syntax_error_does_not_crash():
    res = extract_file_symbols("broken.py", "def broken(:\n  pass")
    assert res is not None
    assert res.parse_error is not None
    assert res.symbols == []


def test_js_ts_symbol_export_inheritance_and_express_route_extraction():
    ts_res = extract_file_symbols("frontend/routes.ts", SAMPLE_ROUTES_TS)
    assert ts_res is not None
    assert ts_res.language == "TypeScript"
    sym_types = {(s.name, s.symbol_type) for s in ts_res.symbols}
    assert ("RepoController", "class") in sym_types
    assert ("listRepos", "function") in sym_types
    assert ("healthCheck", "function") in sym_types
    assert ("GET /api/repos", "api_endpoint") in sym_types
    assert any(r.relationship_type == "INHERITS" and r.target_name == "BaseHandler" for r in ts_res.relations)
    assert any(r.relationship_type == "IMPORTS" and r.target_name == "express" for r in ts_res.relations)
    assert any(r.relationship_type == "EXPOSES" and r.target_name == "GET /api/repos" for r in ts_res.relations)


def test_graph_builder_deduplicates_nodes_and_edges():
    ext = extract_file_symbols("app/api.py", SAMPLE_API_PY)
    assert ext is not None
    built = build_repository_graph(
        repository_id=UUID("11111111-1111-1111-1111-111111111111"),
        repo_label="octocat/demo",
        file_paths=["app/api.py", "app/api.py"],
        extractions=[ext, ext],
        file_hashes={"app/api.py": _sha(SAMPLE_API_PY)},
        external_dependencies=[("fastapi", "pypi", "requirements.txt")],
    )
    node_keys = [n.node_key for n in built.nodes]
    edge_keys = [(e.source_node_key, e.target_node_key, e.relationship_type) for e in built.edges]
    assert len(node_keys) == len(set(node_keys))
    assert len(edge_keys) == len(set(edge_keys))


def test_graph_analyze_incremental_reuse_impact_and_api_endpoints(
    client: TestClient,
    session_factory: sessionmaker,
    monkeypatch: pytest.MonkeyPatch,
):
    repo_id = _seed_repo_with_analysis(client, session_factory)

    initial_files = {
        "app/models.py": SAMPLE_MODELS_PY,
        "app/service.py": SAMPLE_SERVICE_PY,
        "app/api.py": SAMPLE_API_PY,
        "frontend/routes.ts": SAMPLE_ROUTES_TS,
    }
    monkeypatch.setattr(
        github_service,
        "fetch_raw_files_with_hashes",
        lambda _owner, _name, _branch, _paths: (
            dict(initial_files),
            {k: _sha(v) for k, v in initial_files.items()},
        ),
    )

    # First run builds everything freshly
    r1 = client.post(f"/api/v1/repositories/{repo_id}/graph/analyze")
    assert r1.status_code == 200
    run1 = r1.json()
    assert run1["status"] == "completed"
    assert run1["reanalyzed_files_count"] == 4
    assert run1["reused_files_count"] == 0
    assert run1["node_count"] > 0
    assert run1["edge_count"] > 0
    assert run1["symbol_count"] > 0

    # Second run with identical hashes reuses all 4 files
    r2 = client.post(f"/api/v1/repositories/{repo_id}/graph/analyze")
    assert r2.status_code == 200
    run2 = r2.json()
    assert run2["reused_files_count"] == 4
    assert run2["reanalyzed_files_count"] == 0

    # Modify one file -> only that file is reanalyzed
    modified_files = dict(initial_files)
    modified_files["app/service.py"] = SAMPLE_SERVICE_PY + "\ndef helper():\n    return 1\n"
    monkeypatch.setattr(
        github_service,
        "fetch_raw_files_with_hashes",
        lambda _owner, _name, _branch, _paths: (
            dict(modified_files),
            {k: _sha(v) for k, v in modified_files.items()},
        ),
    )
    r3 = client.post(f"/api/v1/repositories/{repo_id}/graph/analyze")
    assert r3.status_code == 200
    run3 = r3.json()
    assert run3["reused_files_count"] == 3
    assert run3["reanalyzed_files_count"] == 1

    # Query graph overview, nodes, edges, symbols
    ov = client.get(f"/api/v1/repositories/{repo_id}/graph")
    assert ov.status_code == 200
    assert ov.json()["total_nodes"] > 0

    nodes_resp = client.get(f"/api/v1/repositories/{repo_id}/graph/nodes?node_type=database_model")
    assert nodes_resp.status_code == 200
    assert any(n["label"] == "Repo" for n in nodes_resp.json()["items"])

    edges_resp = client.get(f"/api/v1/repositories/{repo_id}/graph/edges?relationship_type=EXPOSES")
    assert edges_resp.status_code == 200
    assert edges_resp.json()["total"] >= 2

    syms_resp = client.get(f"/api/v1/repositories/{repo_id}/symbols?search=get_repo_summary")
    assert syms_resp.status_code == 200
    assert syms_resp.json()["total"] >= 1

    # Direct & transitive impact analysis on app/models.py
    impact_resp = client.get(f"/api/v1/repositories/{repo_id}/impact?target=app/models.py")
    assert impact_resp.status_code == 200
    impact = impact_resp.json()
    assert "file:app/models.py" in impact["seed_nodes"]
    assert any(i["file_path"] == "app/service.py" for i in impact["direct_impacts"])
    assert any(i["file_path"] == "app/api.py" for i in impact["transitive_impacts"])

    # AI retriever includes Phase 5 graph evidence & impact
    with session_factory() as db:
        summary = _build_intelligence_summary(
            db,
            UUID(repo_id),
            question="What files are affected if app/models.py changes?",
        )
        assert "Code Intelligence Graph:" in summary
        assert "Graph Relationships:" in summary


def test_deleted_file_cleanup_and_repository_isolation(
    client: TestClient,
    session_factory: sessionmaker,
    monkeypatch: pytest.MonkeyPatch,
):
    repo_a = _seed_repo_with_analysis(client, session_factory, "https://github.com/octocat/repo-a")
    repo_b = _seed_repo_with_analysis(client, session_factory, "https://github.com/octocat/repo-b")

    files = {"app/models.py": SAMPLE_MODELS_PY, "app/service.py": SAMPLE_SERVICE_PY}
    monkeypatch.setattr(
        github_service,
        "fetch_raw_files_with_hashes",
        lambda _o, _n, _b, _p: (dict(files), {k: _sha(v) for k, v in files.items()}),
    )
    assert client.post(f"/api/v1/repositories/{repo_a}/graph/analyze").status_code == 200

    # Repository B must remain isolated and empty
    b_nodes = client.get(f"/api/v1/repositories/{repo_b}/graph/nodes")
    assert b_nodes.status_code == 200
    assert b_nodes.json()["total"] == 0

    # Re-analyze repo A without app/service.py -> symbols for deleted file removed
    files_after_delete = {"app/models.py": SAMPLE_MODELS_PY}
    monkeypatch.setattr(
        github_service,
        "fetch_raw_files_with_hashes",
        lambda _o, _n, _b, _p: (
            dict(files_after_delete),
            {k: _sha(v) for k, v in files_after_delete.items()},
        ),
    )
    assert client.post(f"/api/v1/repositories/{repo_a}/graph/analyze").status_code == 200

    with session_factory() as db:
        service_nodes = (
            db.query(RepositoryGraphNode)
            .filter(
                RepositoryGraphNode.repository_id == UUID(repo_a),
                RepositoryGraphNode.node_type == "function",
                RepositoryGraphNode.file_path == "app/service.py",
            )
            .all()
        )
        assert service_nodes == []


def test_graph_api_invalid_requests(client: TestClient):
    missing_id = "00000000-0000-0000-0000-000000000099"
    assert client.get(f"/api/v1/repositories/{missing_id}/graph").status_code == 404
    assert client.get(f"/api/v1/repositories/{missing_id}/impact?target=app.py").status_code == 404
    assert client.post(f"/api/v1/repositories/{missing_id}/graph/analyze").status_code == 404
    # Empty target rejected with 422
    assert client.get(f"/api/v1/repositories/{missing_id}/impact?target=").status_code == 422
