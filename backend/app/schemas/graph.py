"""Pydantic schemas for Phase 5 code intelligence graph, symbols, and impact analysis."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class GraphAnalysisRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    snapshot_id: UUID | None = None
    status: str
    node_count: int = 0
    edge_count: int = 0
    symbol_count: int = 0
    reused_files_count: int = 0
    reanalyzed_files_count: int = 0
    is_partial: bool = False
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class GraphNodeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    snapshot_id: UUID | None = None
    node_key: str
    node_type: str
    label: str
    qualified_name: str | None = None
    file_path: str | None = None
    line_start: int | None = None
    line_end: int | None = None
    language: str | None = None
    metadata_json: dict = Field(default_factory=dict)
    updated_at: datetime


class GraphEdgeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    source_node_key: str
    target_node_key: str
    relationship_type: str
    source_file: str | None = None
    line_number: int | None = None
    detection_method: str
    confidence: str
    evidence: str
    updated_at: datetime


class SymbolResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    file_path: str
    name: str
    qualified_name: str
    symbol_type: str
    language: str
    line_start: int
    line_end: int
    parent_symbol: str | None = None
    metadata_json: dict = Field(default_factory=dict)
    updated_at: datetime


class GraphOverviewResponse(BaseModel):
    repository_id: UUID
    run: GraphAnalysisRunResponse | None = None
    nodes: list[GraphNodeResponse] = Field(default_factory=list)
    edges: list[GraphEdgeResponse] = Field(default_factory=list)
    total_nodes: int = 0
    total_edges: int = 0
    node_type_counts: dict[str, int] = Field(default_factory=dict)
    relationship_type_counts: dict[str, int] = Field(default_factory=dict)


class GraphNodeListResponse(BaseModel):
    items: list[GraphNodeResponse] = Field(default_factory=list)
    total: int = 0


class GraphEdgeListResponse(BaseModel):
    items: list[GraphEdgeResponse] = Field(default_factory=list)
    total: int = 0


class SymbolListResponse(BaseModel):
    items: list[SymbolResponse] = Field(default_factory=list)
    total: int = 0


class ImpactedComponentResponse(BaseModel):
    node_key: str
    node_type: str
    label: str
    file_path: str | None = None
    line_start: int | None = None
    impact_kind: str
    distance: int
    relationship_path: list[str] = Field(default_factory=list)
    confidence: str
    evidence: str


class ImpactAnalysisResponse(BaseModel):
    repository_id: UUID
    target_query: str
    seed_nodes: list[str] = Field(default_factory=list)
    direct_impacts: list[ImpactedComponentResponse] = Field(default_factory=list)
    transitive_impacts: list[ImpactedComponentResponse] = Field(default_factory=list)
    affected_endpoints: list[ImpactedComponentResponse] = Field(default_factory=list)
    affected_models: list[ImpactedComponentResponse] = Field(default_factory=list)
    disclaimer: str = (
        "Impact results are based on static dependency graph evidence and indicate "
        "potentially affected components, not confirmed runtime failures."
    )
