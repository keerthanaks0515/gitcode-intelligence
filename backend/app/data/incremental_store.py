"""Data-access module for Phase 3 snapshots, incremental runs, changes, and cached file results."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.incremental import (
    DependencyRelationship,
    FileAnalysisResult,
    FileChange,
    IncrementalAnalysisRun,
    RepositorySnapshot,
    SnapshotFile,
)


def fetch_active_incremental_run(
    db: Session, repository_id: UUID
) -> IncrementalAnalysisRun | None:
    """Return any currently pending or running incremental run for concurrency protection."""
    return db.scalar(
        select(IncrementalAnalysisRun)
        .where(
            IncrementalAnalysisRun.repository_id == repository_id,
            IncrementalAnalysisRun.status.in_(["pending", "running"]),
        )
        .limit(1)
    )


def fetch_latest_completed_snapshot(
    db: Session, repository_id: UUID
) -> RepositorySnapshot | None:
    """Return the most recent completed or partially completed snapshot for comparison."""
    return db.scalar(
        select(RepositorySnapshot)
        .where(
            RepositorySnapshot.repository_id == repository_id,
            RepositorySnapshot.status.in_(["completed", "partially_completed"]),
        )
        .order_by(RepositorySnapshot.created_at.desc(), RepositorySnapshot.id.desc())
        .limit(1)
    )


def fetch_snapshot_by_id(
    db: Session, repository_id: UUID, snapshot_id: UUID
) -> RepositorySnapshot | None:
    return db.scalar(
        select(RepositorySnapshot).where(
            RepositorySnapshot.id == snapshot_id,
            RepositorySnapshot.repository_id == repository_id,
        )
    )


def fetch_snapshots(
    db: Session,
    repository_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[RepositorySnapshot], int]:
    filters = [RepositorySnapshot.repository_id == repository_id]
    total = db.scalar(select(func.count()).select_from(RepositorySnapshot).where(*filters)) or 0
    rows = db.scalars(
        select(RepositorySnapshot)
        .where(*filters)
        .order_by(RepositorySnapshot.created_at.desc(), RepositorySnapshot.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def fetch_snapshot_files(db: Session, snapshot_id: UUID) -> list[SnapshotFile]:
    return list(
        db.scalars(
            select(SnapshotFile)
            .where(SnapshotFile.snapshot_id == snapshot_id)
            .order_by(SnapshotFile.file_path.asc())
        ).all()
    )


def fetch_cached_file_results(
    db: Session, repository_id: UUID
) -> dict[str, FileAnalysisResult]:
    rows = db.scalars(
        select(FileAnalysisResult).where(FileAnalysisResult.repository_id == repository_id)
    ).all()
    return {row.file_path: row for row in rows}


def delete_cached_file_results(
    db: Session, repository_id: UUID, file_paths: list[str]
) -> None:
    if not file_paths:
        return
    db.execute(
        delete(FileAnalysisResult).where(
            FileAnalysisResult.repository_id == repository_id,
            FileAnalysisResult.file_path.in_(file_paths),
        )
    )


def create_run_record(
    db: Session, run: IncrementalAnalysisRun
) -> IncrementalAnalysisRun:
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def mark_run_failed(
    db: Session,
    run: IncrementalAnalysisRun,
    *,
    snapshot: RepositorySnapshot | None,
    error_message: str,
    completed_at,
) -> IncrementalAnalysisRun:
    run.status = "failed"
    run.error_message = error_message
    run.completed_at = completed_at
    db.add(run)
    if snapshot is not None:
        snapshot.status = "failed"
        db.add(snapshot)
    db.commit()
    db.refresh(run)
    return run


def fetch_runs(
    db: Session,
    repository_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[IncrementalAnalysisRun], int]:
    filters = [IncrementalAnalysisRun.repository_id == repository_id]
    total = (
        db.scalar(select(func.count()).select_from(IncrementalAnalysisRun).where(*filters)) or 0
    )
    rows = db.scalars(
        select(IncrementalAnalysisRun)
        .where(*filters)
        .order_by(IncrementalAnalysisRun.created_at.desc(), IncrementalAnalysisRun.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def fetch_run_by_id(
    db: Session, repository_id: UUID, run_id: UUID
) -> IncrementalAnalysisRun | None:
    return db.scalar(
        select(IncrementalAnalysisRun).where(
            IncrementalAnalysisRun.id == run_id,
            IncrementalAnalysisRun.repository_id == repository_id,
        )
    )


def fetch_latest_completed_run(
    db: Session, repository_id: UUID
) -> IncrementalAnalysisRun | None:
    return db.scalar(
        select(IncrementalAnalysisRun)
        .where(
            IncrementalAnalysisRun.repository_id == repository_id,
            IncrementalAnalysisRun.status.in_(["completed", "partially_completed"]),
        )
        .order_by(IncrementalAnalysisRun.created_at.desc(), IncrementalAnalysisRun.id.desc())
        .limit(1)
    )


def fetch_changes(
    db: Session,
    repository_id: UUID,
    *,
    run_id: UUID | None = None,
    change_type: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> tuple[list[FileChange], int]:
    filters = [FileChange.repository_id == repository_id]
    if run_id is not None:
        filters.append(FileChange.run_id == run_id)
    if change_type and change_type.upper() in {"ADDED", "MODIFIED", "DELETED", "UNCHANGED"}:
        filters.append(FileChange.change_type == change_type.upper())

    total = db.scalar(select(func.count()).select_from(FileChange).where(*filters)) or 0
    rows = db.scalars(
        select(FileChange)
        .where(*filters)
        .order_by(FileChange.change_type.asc(), FileChange.file_path.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def fetch_dependency_relationships(
    db: Session,
    run_id: UUID,
) -> list[DependencyRelationship]:
    return list(
        db.scalars(
            select(DependencyRelationship)
            .where(DependencyRelationship.run_id == run_id)
            .order_by(DependencyRelationship.source_file.asc(), DependencyRelationship.target_module.asc())
        ).all()
    )
