"""Pydantic schemas for public GitHub repository metadata inspection."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class GitHubMetadataRequest(BaseModel):
    """Input payload containing a public GitHub repository URL."""

    url: str = Field(
        ...,
        description="Canonical HTTPS GitHub URL: https://github.com/{owner}/{repo}",
    )


class GitHubRepositoryMetadata(BaseModel):
    """Public repository metadata retrieved from GitHub's REST API."""

    name: str
    owner: str
    description: str | None = None
    primary_language: str | None = None
    stars: int = Field(..., ge=0)
    forks: int = Field(..., ge=0)
    default_branch: str
    created_at: datetime
    updated_at: datetime
    html_url: str
