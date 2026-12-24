"""ORM models for Phase 3 incremental repository snapshots and change tracking."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RepositorySnapshot(Base):
    """Point-in-time GitHub repository snapshot tied to a commit SHA and branch."""

    __tablename__ = "repository_snapshots"
    __table_args__ = (
        Index("ix_repository_snapshots_repo_created", "repository_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    repository_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    branch_name: Mapped[str] = mapped_column(String(120), nullable=False)
    file_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    analysis_version: Mapped[str] = mapped_column(String(32), nullable=False, default="3.0.0")
    is_partial: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    truncated_tree: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, server_default=func.now()
    )

    files: Mapped[list[SnapshotFile]] = relationship(
        back_populates="snapshot", cascade="all, delete-orphan"
    )


class SnapshotFile(Base):
    """File-level metadata and deterministic SHA-256 content hash for a snapshot."""

    __tablename__ = "snapshot_files"
    __table_args__ = (
        UniqueConstraint("snapshot_id", "file_path", name="uq_snapshot_files_snapshot_path"),
        Index("ix_snapshot_files_snapshot_hash", "snapshot_id", "content_sha256"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repository_snapshots.id", ondelete="CASCADE"),
        nullable=False,
    )
    file_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    file_extension: Mapped[str | None] = mapped_column(String(50), nullable=True)
    file_category: Mapped[str] = mapped_column(String(32), nullable=False, default="other")
    file_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    last_commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_binary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    skipped_reason: Mapped[str | None] = mapped_column(String(120), nullable=True)

    snapshot: Mapped[RepositorySnapshot] = relationship(back_populates="files")


class IncrementalAnalysisRun(Base):
    """Tracks an incremental analysis execution comparing two snapshots."""

    __tablename__ = "incremental_analysis_runs"
    __table_args__ = (
        Index("ix_incremental_runs_repo_created", "repository_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    repository_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repository_snapshots.id", ondelete="SET NULL"),
        nullable=True,
    )
    previous_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repository_snapshots.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    added_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    modified_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    deleted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unchanged_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    renamed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reused_files_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reanalyzed_files_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    manifests_changed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_partial: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, server_default=func.now()
    )

    changes: Mapped[list[FileChange]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    dependency_relationships: Mapped[list[DependencyRelationship]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class FileChange(Base):
    """Per-file change record detected between two repository snapshots."""

    __tablename__ = "file_changes"
    __table_args__ = (
        Index("ix_file_changes_run_type", "run_id", "change_type"),
        Index("ix_file_changes_repo_created", "repository_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("incremental_analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    repository_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    file_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    previous_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    change_type: Mapped[str] = mapped_column(String(16), nullable=False)  # ADDED | MODIFIED | DELETED | UNCHANGED
    is_renamed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    old_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    new_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    affected_components: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, server_default=func.now()
    )

    run: Mapped[IncrementalAnalysisRun] = relationship(back_populates="changes")


class FileAnalysisResult(Base):
    """Cached per-file structural analysis keyed by repository and file path for reuse."""

    __tablename__ = "file_analysis_results"
    __table_args__ = (
        UniqueConstraint("repository_id", "file_path", name="uq_file_analysis_repo_path"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    repository_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repository_snapshots.id", ondelete="CASCADE"),
        nullable=False,
    )
    file_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    language: Mapped[str] = mapped_column(String(60), nullable=False)
    imports: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    classes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    functions: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    methods: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    entry_points: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    constructs: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    relationships: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
        server_default=func.now(),
    )


class DependencyRelationship(Base):
    """Static and inferred dependency relationships tracked during incremental analysis."""

    __tablename__ = "dependency_relationships"
    __table_args__ = (
        Index("ix_dep_rel_run_source", "run_id", "source_file"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    repository_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("incremental_analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_file: Mapped[str] = mapped_column(String(1000), nullable=False)
    target_module: Mapped[str] = mapped_column(String(500), nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence_strength: Mapped[str] = mapped_column(String(32), nullable=False)  # detected | inferred
    source_manifest: Mapped[str | None] = mapped_column(String(500), nullable=True)
    detected_technology: Mapped[str | None] = mapped_column(String(100), nullable=True)

    run: Mapped[IncrementalAnalysisRun] = relationship(back_populates="dependency_relationships")
