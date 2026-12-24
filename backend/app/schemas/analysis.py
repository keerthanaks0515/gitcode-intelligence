"""Pydantic schemas for Phase 2 repository analysis endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

AnalysisStatus = Literal[
    "pending",
    "running",
    "completed",
    "partially_completed",
    "failed",
]


class AnalysisStatusResponse(BaseModel):
    """Lightweight status response for polling or checking analysis state."""

    analysis_id: UUID | None = None
    repository_id: UUID
    status: AnalysisStatus | Literal["not_started"]
    is_partial: bool = False
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class RepositoryAnalysisResponse(BaseModel):
    """Full repository analysis summary and metadata snapshot."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    status: str
    error_message: str | None = None
    visibility: str | None = None
    description: str | None = None
    primary_language: str | None = None
    default_branch: str | None = None
    stars: int
    forks: int
    watchers: int
    open_issues_count: int
    size_kb: int
    license_name: str | None = None
    topics: list[str]
    repo_created_at: datetime | None = None
    repo_updated_at: datetime | None = None
    total_files: int
    total_folders: int
    truncated_tree: bool
    is_partial: bool
    limitations: list[str]
    readme_summary: dict[str, Any] | None = None
    architecture_summary: dict[str, Any] | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class RepositoryFileResponse(BaseModel):
    """Single file or folder node."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    path: str
    name: str
    node_type: str
    extension: str | None = None
    size_bytes: int | None = None
    category: str
    is_important: bool
    skipped_reason: str | None = None


class RepositoryFileListResponse(BaseModel):
    """Paginated repository file nodes."""

    items: list[RepositoryFileResponse]
    total: int


class RepositoryLanguageResponse(BaseModel):
    """Detected language distribution item."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    bytes_count: int
    percentage: float
    file_count: int


class RepositoryLanguageListResponse(BaseModel):
    """List of detected languages."""

    items: list[RepositoryLanguageResponse]
    total: int


class RepositoryTechnologyResponse(BaseModel):
    """Detected technology item backed by file evidence."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    category: str
    evidence_file: str
    detection_method: str
    confidence: str


class RepositoryTechnologyListResponse(BaseModel):
    """List of detected technologies."""

    items: list[RepositoryTechnologyResponse]
    total: int


class RepositoryDependencyResponse(BaseModel):
    """Parsed dependency item."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    version_requirement: str | None = None
    scope: str
    ecosystem: str
    source_manifest: str


class RepositoryDependencyListResponse(BaseModel):
    """Paginated dependency list."""

    items: list[RepositoryDependencyResponse]
    total: int


class RepositoryInsightResponse(BaseModel):
    """Static source-file structural insight."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    file_path: str
    language: str
    imports: list[str]
    classes: list[str]
    functions: list[str]
    methods: list[str]
    entry_points: list[str]
    constructs: list[str]
    relationships: list[str]


class RepositoryInsightListResponse(BaseModel):
    """Paginated source insights."""

    items: list[RepositoryInsightResponse]
    total: int
