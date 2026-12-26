"""HTTP router for Phase 6.1 quality analysis foundation endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.quality import (
    QualityCategory,
    QualityFileMetricResponse,
    QualityFileMetricSort,
    QualityFileMetricsResponse,
    QualityFindingResponse,
    QualityFindingsResponse,
    QualityRunCreate,
    QualityRunListResponse,
    QualityRunResponse,
    QualitySeverity,
    QualityStatusResponse,
)
from app.services.quality import quality_service

router = APIRouter(prefix="/repositories/{repository_id}", tags=["Quality Analysis"])


@router.post(
    "/quality/analyze",
    response_model=QualityRunResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Run code quality analysis (Radon + Ruff) with incremental reuse",
)
def trigger_quality_analysis(
    repository_id: UUID,
    force: bool = Query(default=False, description="Bypass SHA-256 cache and reanalyze all files"),
    _payload: QualityRunCreate | None = None,
    db: Session = Depends(get_db),
) -> QualityRunResponse:
    """Validate repository, enforce WRITES_ENABLED, and execute Radon + Ruff analysis."""
    run = quality_service.trigger_quality_analysis(db, repository_id, force=force)
    return QualityRunResponse.model_validate(run)


@router.get(
    "/quality",
    response_model=QualityStatusResponse,
    summary="Get latest quality analysis status and summary",
)
def get_quality_status(
    repository_id: UUID,
    db: Session = Depends(get_db),
) -> QualityStatusResponse:
    """Return latest quality run summary or an empty state if no run exists."""
    return quality_service.get_latest_quality_status(db, repository_id)


@router.get(
    "/quality/findings",
    response_model=QualityFindingsResponse,
    summary="List paginated quality findings with category and severity filters",
)
def list_quality_findings(
    repository_id: UUID,
    run_id: UUID | None = Query(default=None),
    category: QualityCategory | None = Query(default=None),
    severity: QualitySeverity | None = Query(default=None),
    file_path: str | None = Query(default=None, max_length=1000),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> QualityFindingsResponse:
    items, total = quality_service.get_quality_findings(
        db,
        repository_id,
        run_id=run_id,
        category=category,
        severity=severity,
        file_path=file_path,
        limit=limit,
        offset=offset,
    )
    return QualityFindingsResponse(
        items=[QualityFindingResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/quality/runs",
    response_model=QualityRunListResponse,
    summary="List paginated quality analysis run history",
)
def list_quality_runs(
    repository_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> QualityRunListResponse:
    items, total = quality_service.get_quality_runs(
        db,
        repository_id,
        limit=limit,
        offset=offset,
    )
    return QualityRunListResponse(
        items=[QualityRunResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/quality/runs/{run_id}",
    response_model=QualityRunResponse,
    summary="Get a specific quality analysis run belonging to the repository",
)
def get_quality_run(
    repository_id: UUID,
    run_id: UUID,
    db: Session = Depends(get_db),
) -> QualityRunResponse:
    run = quality_service.get_quality_run(db, repository_id, run_id)
    return QualityRunResponse.model_validate(run)


@router.get(
    "/quality/metrics/files",
    response_model=QualityFileMetricsResponse,
    summary="List paginated per-file quality metrics",
)
def list_quality_file_metrics(
    repository_id: UUID,
    run_id: UUID | None = Query(default=None),
    file_path: str | None = Query(default=None, max_length=1000),
    sort_by: QualityFileMetricSort = Query(default="file_path"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> QualityFileMetricsResponse:
    items, total = quality_service.get_quality_file_metrics(
        db,
        repository_id,
        run_id=run_id,
        file_path=file_path,
        sort_by=sort_by,
        limit=limit,
        offset=offset,
    )
    return QualityFileMetricsResponse(
        items=[QualityFileMetricResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
