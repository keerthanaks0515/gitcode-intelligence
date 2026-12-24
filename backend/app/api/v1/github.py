"""HTTP router for public GitHub repository metadata lookup."""

from __future__ import annotations

from fastapi import APIRouter

from app.schemas.github import GitHubMetadataRequest, GitHubRepositoryMetadata
from app.services import github_service

router = APIRouter(prefix="/github", tags=["GitHub"])


@router.post(
    "/metadata",
    response_model=GitHubRepositoryMetadata,
    summary="Fetch public GitHub repository metadata",
)
def inspect_github_repository(
    payload: GitHubMetadataRequest,
) -> GitHubRepositoryMetadata:
    """Validate a GitHub repository URL and return public metadata from GitHub's REST API."""
    return github_service.fetch_public_repository_metadata(payload.url)
