"""HTTP router for repository registration and retrieval."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.repository import (
    RepositoryCreate,
    RepositoryListResponse,
    RepositoryResponse,
)
from app.services import repository_service

router = APIRouter(prefix="/repositories", tags=["Repositories"])


@router.post(
    "",
    response_model=RepositoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a GitHub repository",
)
def create_repository(
    payload: RepositoryCreate,
    db: Session = Depends(get_db),
) -> RepositoryResponse:
    """Validate and register a GitHub repository URL."""
    repository = repository_service.register_repository(db, payload.url)
    return RepositoryResponse.model_validate(repository)


@router.get(
    "",
    response_model=RepositoryListResponse,
    summary="List registered repositories",
)
def list_repositories(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> RepositoryListResponse:
    """Retrieve persisted repositories ordered newest first."""
    items, total = repository_service.list_repositories(db, limit=limit, offset=offset)
    return RepositoryListResponse(
        items=[RepositoryResponse.model_validate(item) for item in items],
        total=total,
    )


@router.get(
    "/{repository_id}",
    response_model=RepositoryResponse,
    summary="Get a repository by ID",
)
def get_repository(
    repository_id: UUID,
    db: Session = Depends(get_db),
) -> RepositoryResponse:
    """Retrieve a single repository record by UUID."""
    repository = repository_service.get_repository_by_id(db, repository_id)
    return RepositoryResponse.model_validate(repository)
