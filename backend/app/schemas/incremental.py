"""Pydantic schemas for Phase 3 snapshots, incremental runs, changes, and impact."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class SnapshotFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    file_path: str
    file_extension: str | None = None
    file_category: str
    file_size: int | None = None
    content_sha256: str
    last_commit_sha: str | None = None
    is_binary: bool
    skipped_reason: str | None = None


class RepositorySnapshotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    commit_sha: str | None = None
    branch_name: str
    file_count: int
    status: str
    analysis_version: str
    is_partial: bool
    truncated_tree: bool
    created_at: datetime


class RepositorySnapshotDetailResponse(RepositorySnapshotResponse):
    files: list[SnapshotFileResponse]


class SnapshotListResponse(BaseModel):
    items: list[RepositorySnapshotResponse]
    total: int


class IncrementalAnalysisRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    snapshot_id: UUID | None = None
    previous_snapshot_id: UUID | None = None
    status: str
    added_count: int
    modified_count: int
    deleted_count: int
    unchanged_count: int
    renamed_count: int
    reused_files_count: int
    reanalyzed_files_count: int
    manifests_changed: bool
    is_partial: bool
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class IncrementalRunListResponse(BaseModel):
    items: list[IncrementalAnalysisRunResponse]
    total: int


class FileChangeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    run_id: UUID
    repository_id: UUID
    file_path: str
    previous_path: str | None = None
    change_type: str
    is_renamed: bool
    old_sha256: str | None = None
    new_sha256: str | None = None
    affected_components: list[str]
    created_at: datetime


class FileChangeListResponse(BaseModel):
    items: list[FileChangeResponse]
    total: int


class ChangeSummaryResponse(BaseModel):
    repository_id: UUID
    latest_run_id: UUID | None = None
    snapshot_id: UUID | None = None
    previous_snapshot_id: UUID | None = None
    status: str
    added_count: int = 0
    modified_count: int = 0
    deleted_count: int = 0
    unchanged_count: int = 0
    renamed_count: int = 0
    reused_files_count: int = 0
    reanalyzed_files_count: int = 0
    manifests_changed: bool = False
    is_partial: bool = False
    completed_at: datetime | None = None


class DependencyRelationshipResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_file: str
    target_module: str
    relationship_type: str
    evidence_strength: str
    source_manifest: str | None = None
    detected_technology: str | None = None


class AnalysisHistoryItem(BaseModel):
    run: IncrementalAnalysisRunResponse
    snapshot: RepositorySnapshotResponse | None = None
    previous_snapshot: RepositorySnapshotResponse | None = None


class AnalysisHistoryResponse(BaseModel):
    items: list[AnalysisHistoryItem]
    total: int
