"""HTTP router for Phase 3 incremental snapshots, change tracking, and history."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.data import incremental_store, repository_store
from app.db.session import get_db
from app.schemas.incremental import (
    AnalysisHistoryItem,
    AnalysisHistoryResponse,
    ChangeSummaryResponse,
    FileChangeListResponse,
    FileChangeResponse,
    IncrementalAnalysisRunResponse,
    IncrementalRunListResponse,
    RepositorySnapshotDetailResponse,
    RepositorySnapshotResponse,
    SnapshotFileResponse,
    SnapshotListResponse,
)
from app.services.incremental import incremental_service

router = APIRouter(prefix="/repositories/{repository_id}", tags=["Incremental Analysis"])


def _require_repository(db: Session, repository_id: UUID) -> None:
    if repository_store.fetch_repository_by_id(db, repository_id) is None:
        raise NotFoundError("Repository not found.")


@router.post(
    "/incremental-analyze",
    response_model=IncrementalAnalysisRunResponse,
    summary="Run incremental repository analysis",
)
def trigger_incremental_analysis(
    repository_id: UUID,
    db: Session = Depends(get_db),
) -> IncrementalAnalysisRunResponse:
    """Fetch latest snapshot, compare SHA-256 hashes, reuse unchanged files, and update results."""
    run = incremental_service.run_incremental_analysis(db, repository_id)
    return IncrementalAnalysisRunResponse.model_validate(run)


@router.get(
    "/snapshots",
    response_model=SnapshotListResponse,
    summary="List repository snapshots",
)
def list_snapshots(
    repository_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> SnapshotListResponse:
    _require_repository(db, repository_id)
    items, total = incremental_store.fetch_snapshots(
        db, repository_id, limit=limit, offset=offset
    )
    return SnapshotListResponse(
        items=[RepositorySnapshotResponse.model_validate(item) for item in items],
        total=total,
    )


@router.get(
    "/snapshots/{snapshot_id}",
    response_model=RepositorySnapshotDetailResponse,
    summary="Get snapshot details and file hashes",
)
def get_snapshot(
    repository_id: UUID,
    snapshot_id: UUID,
    db: Session = Depends(get_db),
) -> RepositorySnapshotDetailResponse:
    _require_repository(db, repository_id)
    snapshot = incremental_store.fetch_snapshot_by_id(db, repository_id, snapshot_id)
    if snapshot is None:
        raise NotFoundError("Snapshot not found.")
    files = incremental_store.fetch_snapshot_files(db, snapshot.id)
    base = RepositorySnapshotResponse.model_validate(snapshot)
    return RepositorySnapshotDetailResponse(
        **base.model_dump(),
        files=[SnapshotFileResponse.model_validate(f) for f in files],
    )


@router.get(
    "/changes",
    response_model=FileChangeListResponse,
    summary="List detected file changes",
)
def list_changes(
    repository_id: UUID,
    run_id: UUID | None = Query(default=None),
    change_type: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> FileChangeListResponse:
    _require_repository(db, repository_id)
    target_run_id = run_id
    if target_run_id is None:
        latest = incremental_store.fetch_latest_completed_run(db, repository_id)
        if latest is None:
            return FileChangeListResponse(items=[], total=0)
        target_run_id = latest.id

    items, total = incremental_store.fetch_changes(
        db,
        repository_id,
        run_id=target_run_id,
        change_type=change_type,
        limit=limit,
        offset=offset,
    )
    return FileChangeListResponse(
        items=[FileChangeResponse.model_validate(item) for item in items],
        total=total,
    )


@router.get(
    "/changes/summary",
    response_model=ChangeSummaryResponse,
    summary="Get latest incremental change summary",
)
def get_changes_summary(
    repository_id: UUID,
    db: Session = Depends(get_db),
) -> ChangeSummaryResponse:
    _require_repository(db, repository_id)
    latest = incremental_store.fetch_latest_completed_run(db, repository_id)
    if latest is None:
        return ChangeSummaryResponse(
            repository_id=repository_id,
            status="not_started",
        )
    return ChangeSummaryResponse(
        repository_id=repository_id,
        latest_run_id=latest.id,
        snapshot_id=latest.snapshot_id,
        previous_snapshot_id=latest.previous_snapshot_id,
        status=latest.status,
        added_count=latest.added_count,
        modified_count=latest.modified_count,
        deleted_count=latest.deleted_count,
        unchanged_count=latest.unchanged_count,
        renamed_count=latest.renamed_count,
        reused_files_count=latest.reused_files_count,
        reanalyzed_files_count=latest.reanalyzed_files_count,
        manifests_changed=latest.manifests_changed,
        is_partial=latest.is_partial,
        completed_at=latest.completed_at,
    )


@router.get(
    "/analysis/history",
    response_model=AnalysisHistoryResponse,
    summary="Get incremental analysis history with linked snapshots",
)
def get_analysis_history(
    repository_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> AnalysisHistoryResponse:
    _require_repository(db, repository_id)
    runs, total = incremental_store.fetch_runs(
        db, repository_id, limit=limit, offset=offset
    )
    history_items: list[AnalysisHistoryItem] = []
    for run in runs:
        snap = (
            incremental_store.fetch_snapshot_by_id(db, repository_id, run.snapshot_id)
            if run.snapshot_id
            else None
        )
        prev_snap = (
            incremental_store.fetch_snapshot_by_id(
                db, repository_id, run.previous_snapshot_id
            )
            if run.previous_snapshot_id
            else None
        )
        history_items.append(
            AnalysisHistoryItem(
                run=IncrementalAnalysisRunResponse.model_validate(run),
                snapshot=(
                    RepositorySnapshotResponse.model_validate(snap) if snap else None
                ),
                previous_snapshot=(
                    RepositorySnapshotResponse.model_validate(prev_snap)
                    if prev_snap
                    else None
                ),
            )
        )
    return AnalysisHistoryResponse(items=history_items, total=total)


@router.get(
    "/analysis/runs",
    response_model=IncrementalRunListResponse,
    summary="List incremental analysis runs",
)
def list_analysis_runs(
    repository_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> IncrementalRunListResponse:
    _require_repository(db, repository_id)
    items, total = incremental_store.fetch_runs(
        db, repository_id, limit=limit, offset=offset
    )
    return IncrementalRunListResponse(
        items=[IncrementalAnalysisRunResponse.model_validate(item) for item in items],
        total=total,
    )


@router.get(
    "/analysis/runs/{run_id}",
    response_model=IncrementalAnalysisRunResponse,
    summary="Get a single incremental analysis run",
)
def get_analysis_run(
    repository_id: UUID,
    run_id: UUID,
    db: Session = Depends(get_db),
) -> IncrementalAnalysisRunResponse:
    _require_repository(db, repository_id)
    run = incremental_store.fetch_run_by_id(db, repository_id, run_id)
    if run is None:
        raise NotFoundError("Incremental analysis run not found.")
    return IncrementalAnalysisRunResponse.model_validate(run)
