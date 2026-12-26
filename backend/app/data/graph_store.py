"""Data-access layer for Phase 5 code intelligence graph nodes, edges, symbols, and runs."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.models.graph import (
    RepositoryGraphAnalysisRun,
    RepositoryGraphEdge,
    RepositoryGraphNode,
    RepositorySymbol,
)


def fetch_latest_graph_run(
    db: Session, repository_id: UUID
) -> RepositoryGraphAnalysisRun | None:
    return db.scalar(
        select(RepositoryGraphAnalysisRun)
        .where(RepositoryGraphAnalysisRun.repository_id == repository_id)
        .order_by(
            RepositoryGraphAnalysisRun.created_at.desc(),
            RepositoryGraphAnalysisRun.id.desc(),
        )
        .limit(1)
    )


def fetch_graph_nodes(
    db: Session,
    repository_id: UUID,
    *,
    node_type: str | None = None,
    search: str | None = None,
    file_path: str | None = None,
    limit: int = 500,
    offset: int = 0,
) -> tuple[list[RepositoryGraphNode], int]:
    filters = [RepositoryGraphNode.repository_id == repository_id]
    if node_type:
        filters.append(RepositoryGraphNode.node_type == node_type.lower())
    if file_path:
        filters.append(RepositoryGraphNode.file_path == file_path)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        filters.append(
            or_(
                RepositoryGraphNode.label.ilike(pat),
                RepositoryGraphNode.qualified_name.ilike(pat),
                RepositoryGraphNode.file_path.ilike(pat),
            )
        )

    total = db.scalar(select(func.count()).select_from(RepositoryGraphNode).where(*filters)) or 0
    rows = db.scalars(
        select(RepositoryGraphNode)
        .where(*filters)
        .order_by(RepositoryGraphNode.node_type.asc(), RepositoryGraphNode.label.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def fetch_graph_edges(
    db: Session,
    repository_id: UUID,
    *,
    relationship_type: str | None = None,
    node_key: str | None = None,
    limit: int = 1000,
    offset: int = 0,
) -> tuple[list[RepositoryGraphEdge], int]:
    filters = [RepositoryGraphEdge.repository_id == repository_id]
    if relationship_type:
        filters.append(RepositoryGraphEdge.relationship_type == relationship_type.upper())
    if node_key:
        filters.append(
            or_(
                RepositoryGraphEdge.source_node_key == node_key,
                RepositoryGraphEdge.target_node_key == node_key,
            )
        )

    total = db.scalar(select(func.count()).select_from(RepositoryGraphEdge).where(*filters)) or 0
    rows = db.scalars(
        select(RepositoryGraphEdge)
        .where(*filters)
        .order_by(RepositoryGraphEdge.relationship_type.asc(), RepositoryGraphEdge.source_node_key.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def fetch_symbols(
    db: Session,
    repository_id: UUID,
    *,
    symbol_type: str | None = None,
    language: str | None = None,
    search: str | None = None,
    file_path: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> tuple[list[RepositorySymbol], int]:
    filters = [RepositorySymbol.repository_id == repository_id]
    if symbol_type:
        filters.append(RepositorySymbol.symbol_type == symbol_type.lower())
    if language:
        filters.append(RepositorySymbol.language.ilike(language))
    if file_path:
        filters.append(RepositorySymbol.file_path == file_path)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        filters.append(
            or_(
                RepositorySymbol.name.ilike(pat),
                RepositorySymbol.qualified_name.ilike(pat),
                RepositorySymbol.file_path.ilike(pat),
            )
        )

    total = db.scalar(select(func.count()).select_from(RepositorySymbol).where(*filters)) or 0
    rows = db.scalars(
        select(RepositorySymbol)
        .where(*filters)
        .order_by(RepositorySymbol.file_path.asc(), RepositorySymbol.line_start.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def replace_repository_graph(
    db: Session,
    repository_id: UUID,
    *,
    run: RepositoryGraphAnalysisRun,
    nodes: list[RepositoryGraphNode],
    edges: list[RepositoryGraphEdge],
    symbols: list[RepositorySymbol],
) -> RepositoryGraphAnalysisRun:
    """Atomically replace persisted graph nodes, edges, and symbols for a repository."""
    db.execute(delete(RepositoryGraphEdge).where(RepositoryGraphEdge.repository_id == repository_id))
    db.execute(delete(RepositoryGraphNode).where(RepositoryGraphNode.repository_id == repository_id))
    db.execute(delete(RepositorySymbol).where(RepositorySymbol.repository_id == repository_id))
    db.add_all(nodes)
    db.add_all(edges)
    db.add_all(symbols)
    db.add(run)
    db.commit()
    db.refresh(run)
    return run
