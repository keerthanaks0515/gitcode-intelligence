"""HTTP router for Phase 2 repository analysis and intelligence endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.analysis import (
    AnalysisStatusResponse,
    RepositoryAnalysisResponse,
    RepositoryDependencyListResponse,
    RepositoryDependencyResponse,
    RepositoryFileListResponse,
    RepositoryFileResponse,
    RepositoryInsightListResponse,
    RepositoryInsightResponse,
    RepositoryLanguageListResponse,
    RepositoryLanguageResponse,
    RepositoryTechnologyListResponse,
    RepositoryTechnologyResponse,
)
from app.services import analysis_service

router = APIRouter(prefix="/repositories/{repository_id}", tags=["Analysis"])


@router.post(
    "/analyze",
    response_model=RepositoryAnalysisResponse,
    summary="Run or retrieve repository intelligence analysis",
)
def analyze_repository(
    repository_id: UUID,
    force: bool = Query(
        default=False,
        description="Re-run analysis and replace prior results if one already exists.",
    ),
    db: Session = Depends(get_db),
) -> RepositoryAnalysisResponse:
    """Analyze a registered public GitHub repository and persist results in PostgreSQL."""
    analysis = analysis_service.run_repository_analysis(db, repository_id, force=force)
    return RepositoryAnalysisResponse.model_validate(analysis)


@router.get(
    "/analysis/status",
    response_model=AnalysisStatusResponse,
    summary="Get repository analysis status",
)
def get_analysis_status(
    repository_id: UUID,
    db: Session = Depends(get_db),
) -> AnalysisStatusResponse:
    """Return the current status of the latest analysis for a repository."""
    return analysis_service.get_analysis_status(db, repository_id)


@router.get(
    "/analysis",
    response_model=RepositoryAnalysisResponse,
    summary="Get latest repository intelligence report",
)
def get_analysis(
    repository_id: UUID,
    db: Session = Depends(get_db),
) -> RepositoryAnalysisResponse:
    """Return the latest repository metadata snapshot and architecture/README report."""
    analysis = analysis_service.get_latest_analysis(db, repository_id)
    return RepositoryAnalysisResponse.model_validate(analysis)


@router.get(
    "/files",
    response_model=RepositoryFileListResponse,
    summary="List analyzed repository files and folders",
)
def list_analysis_files(
    repository_id: UUID,
    category: str | None = Query(default=None),
    extension: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> RepositoryFileListResponse:
    """Retrieve paginated file/folder nodes from the latest analysis."""
    items, total = analysis_service.get_analysis_files(
        db,
        repository_id,
        category=category,
        extension=extension,
        limit=limit,
        offset=offset,
    )
    return RepositoryFileListResponse(
        items=[RepositoryFileResponse.model_validate(item) for item in items],
        total=total,
    )


@router.get(
    "/languages",
    response_model=RepositoryLanguageListResponse,
    summary="List detected programming languages",
)
def list_analysis_languages(
    repository_id: UUID,
    db: Session = Depends(get_db),
) -> RepositoryLanguageListResponse:
    """Retrieve language byte and file counts from the latest analysis."""
    items = analysis_service.get_analysis_languages(db, repository_id)
    return RepositoryLanguageListResponse(
        items=[RepositoryLanguageResponse.model_validate(item) for item in items],
        total=len(items),
    )


@router.get(
    "/technologies",
    response_model=RepositoryTechnologyListResponse,
    summary="List detected frameworks and technologies",
)
def list_analysis_technologies(
    repository_id: UUID,
    db: Session = Depends(get_db),
) -> RepositoryTechnologyListResponse:
    """Retrieve evidence-backed technologies from the latest analysis."""
    items = analysis_service.get_analysis_technologies(db, repository_id)
    return RepositoryTechnologyListResponse(
        items=[RepositoryTechnologyResponse.model_validate(item) for item in items],
        total=len(items),
    )


@router.get(
    "/dependencies",
    response_model=RepositoryDependencyListResponse,
    summary="List parsed package dependencies",
)
def list_analysis_dependencies(
    repository_id: UUID,
    search: str | None = Query(default=None),
    ecosystem: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> RepositoryDependencyListResponse:
    """Retrieve paginated dependencies parsed from supported manifests."""
    items, total = analysis_service.get_analysis_dependencies(
        db,
        repository_id,
        search=search,
        ecosystem=ecosystem,
        limit=limit,
        offset=offset,
    )
    return RepositoryDependencyListResponse(
        items=[RepositoryDependencyResponse.model_validate(item) for item in items],
        total=total,
    )


@router.get(
    "/insights",
    response_model=RepositoryInsightListResponse,
    summary="List static source-file insights",
)
def list_analysis_insights(
    repository_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> RepositoryInsightListResponse:
    """Retrieve paginated structural source-file insights."""
    items, total = analysis_service.get_analysis_insights(
        db,
        repository_id,
        limit=limit,
        offset=offset,
    )
    return RepositoryInsightListResponse(
        items=[RepositoryInsightResponse.model_validate(item) for item in items],
        total=total,
    )
