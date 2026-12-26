"""HTTP router for Phase 5 advanced code intelligence dependency graph endpoints."""

from __future__ import annotations

from collections import Counter
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.data import graph_store, repository_store
from app.db.session import get_db
from app.schemas.graph import (
    GraphAnalysisRunResponse,
    GraphEdgeListResponse,
    GraphEdgeResponse,
    GraphNodeListResponse,
    GraphNodeResponse,
    GraphOverviewResponse,
    ImpactAnalysisResponse,
    ImpactedComponentResponse,
    SymbolListResponse,
    SymbolResponse,
)
from app.services.graph import graph_service

router = APIRouter(prefix="/repositories/{repository_id}", tags=["Code Intelligence Graph"])


def _require_repository(db: Session, repository_id: UUID) -> None:
    if repository_store.fetch_repository_by_id(db, repository_id) is None:
        raise NotFoundError("Repository not found.")


@router.post(
    "/graph/analyze",
    response_model=GraphAnalysisRunResponse,
    summary="Build or incrementally update the repository dependency graph",
)
def trigger_graph_analysis(
    repository_id: UUID,
    force: bool = Query(default=False, description="Force full symbol re-extraction ignoring cache"),
    db: Session = Depends(get_db),
) -> GraphAnalysisRunResponse:
    run = graph_service.analyze_repository_graph(db, repository_id, force=force)
    return GraphAnalysisRunResponse.model_validate(run)


@router.get(
    "/graph",
    response_model=GraphOverviewResponse,
    summary="Get persisted dependency graph overview with nodes and edges",
)
def get_graph_overview(
    repository_id: UUID,
    node_type: str | None = Query(default=None),
    relationship_type: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit_nodes: int = Query(default=500, ge=1, le=2000),
    limit_edges: int = Query(default=1000, ge=1, le=5000),
    db: Session = Depends(get_db),
) -> GraphOverviewResponse:
    _require_repository(db, repository_id)
    run = graph_store.fetch_latest_graph_run(db, repository_id)
    nodes, total_nodes = graph_store.fetch_graph_nodes(
        db,
        repository_id,
        node_type=node_type,
        search=search,
        limit=limit_nodes,
    )
    edges, total_edges = graph_store.fetch_graph_edges(
        db,
        repository_id,
        relationship_type=relationship_type,
        limit=limit_edges,
    )
    allowed_keys = {n.node_key for n in nodes}
    if node_type or search:
        edges = [
            e for e in edges if e.source_node_key in allowed_keys or e.target_node_key in allowed_keys
        ]
    node_counts = dict(Counter(n.node_type for n in nodes))
    edge_counts = dict(Counter(e.relationship_type for e in edges))
    return GraphOverviewResponse(
        repository_id=repository_id,
        run=GraphAnalysisRunResponse.model_validate(run) if run else None,
        nodes=[GraphNodeResponse.model_validate(n) for n in nodes],
        edges=[GraphEdgeResponse.model_validate(e) for e in edges],
        total_nodes=total_nodes,
        total_edges=total_edges,
        node_type_counts=node_counts,
        relationship_type_counts=edge_counts,
    )


@router.get(
    "/graph/nodes",
    response_model=GraphNodeListResponse,
    summary="List persisted graph nodes with filters",
)
def list_graph_nodes(
    repository_id: UUID,
    node_type: str | None = Query(default=None),
    search: str | None = Query(default=None),
    file_path: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> GraphNodeListResponse:
    _require_repository(db, repository_id)
    items, total = graph_store.fetch_graph_nodes(
        db,
        repository_id,
        node_type=node_type,
        search=search,
        file_path=file_path,
        limit=limit,
        offset=offset,
    )
    return GraphNodeListResponse(
        items=[GraphNodeResponse.model_validate(n) for n in items],
        total=total,
    )


@router.get(
    "/graph/edges",
    response_model=GraphEdgeListResponse,
    summary="List persisted graph edges with filters",
)
def list_graph_edges(
    repository_id: UUID,
    relationship_type: str | None = Query(default=None),
    node_key: str | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=2000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> GraphEdgeListResponse:
    _require_repository(db, repository_id)
    items, total = graph_store.fetch_graph_edges(
        db,
        repository_id,
        relationship_type=relationship_type,
        node_key=node_key,
        limit=limit,
        offset=offset,
    )
    return GraphEdgeListResponse(
        items=[GraphEdgeResponse.model_validate(e) for e in items],
        total=total,
    )


@router.get(
    "/symbols",
    response_model=SymbolListResponse,
    summary="List extracted code symbols with filters",
)
def list_symbols(
    repository_id: UUID,
    symbol_type: str | None = Query(default=None),
    language: str | None = Query(default=None),
    search: str | None = Query(default=None),
    file_path: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> SymbolListResponse:
    _require_repository(db, repository_id)
    items, total = graph_store.fetch_symbols(
        db,
        repository_id,
        symbol_type=symbol_type,
        language=language,
        search=search,
        file_path=file_path,
        limit=limit,
        offset=offset,
    )
    return SymbolListResponse(
        items=[SymbolResponse.model_validate(s) for s in items],
        total=total,
    )


@router.get(
    "/impact",
    response_model=ImpactAnalysisResponse,
    summary="Analyze direct and transitive static change impact",
)
def get_change_impact(
    repository_id: UUID,
    target: str = Query(..., min_length=1, max_length=500, description="File path, symbol name, or node key"),
    max_depth: int = Query(default=4, ge=1, le=8),
    db: Session = Depends(get_db),
) -> ImpactAnalysisResponse:
    result = graph_service.get_repository_impact(
        db, repository_id, target=target, max_depth=max_depth
    )
    return ImpactAnalysisResponse(
        repository_id=repository_id,
        target_query=result.target_query,
        seed_nodes=result.seed_nodes,
        direct_impacts=[
            ImpactedComponentResponse(**item.__dict__) for item in result.direct_impacts
        ],
        transitive_impacts=[
            ImpactedComponentResponse(**item.__dict__) for item in result.transitive_impacts
        ],
        affected_endpoints=[
            ImpactedComponentResponse(**item.__dict__) for item in result.affected_endpoints
        ],
        affected_models=[
            ImpactedComponentResponse(**item.__dict__) for item in result.affected_models
        ],
    )
