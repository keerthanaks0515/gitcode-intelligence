"""Pydantic schemas for repository endpoints."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RepositoryCreate(BaseModel):
    """Input payload containing only the submitted GitHub repository URL."""

    url: str = Field(
        ...,
        description="Canonical HTTPS GitHub URL: https://github.com/{owner}/{repo}",
    )


class RepositoryResponse(BaseModel):
    """Serialized repository record matching the approved Phase 1 schema."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    url: str
    normalized_url: str
    provider: str
    owner: str
    name: str
    created_at: datetime


class RepositoryListResponse(BaseModel):
    """Paginated list of repositories."""

    items: list[RepositoryResponse]
    total: int
