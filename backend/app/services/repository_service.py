"""Validation, normalization, and business logic for repositories."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import urlparse
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationError,
    WritesDisabledError,
)
from app.data import repository_store
from app.models.repository import Repository

logger = logging.getLogger(__name__)

MAX_URL_LENGTH = 500
MAX_IDENTIFIER_LENGTH = 100
_OWNER_PATTERN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,98}[A-Za-z0-9])?$")
_REPO_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")


@dataclass(frozen=True)
class NormalizedGitHubRepository:
    """Validated and derived GitHub repository metadata."""

    url: str
    normalized_url: str
    provider: str
    owner: str
    name: str


def parse_and_normalize_github_url(raw_url: str) -> NormalizedGitHubRepository:
    """Validate and normalize strictly https://github.com/{owner}/{repo} URLs.

    Does not clone or contact GitHub. Rejects HTTP, other hosts, embedded credentials,
    query strings, fragments, extra path segments, invalid characters, and overlong inputs.
    """
    if not isinstance(raw_url, str):
        raise ValidationError("Repository URL must be a string.")

    cleaned = raw_url.strip()
    if not cleaned:
        raise ValidationError("Repository URL is required.")
    if len(cleaned) > MAX_URL_LENGTH:
        raise ValidationError(f"Repository URL must not exceed {MAX_URL_LENGTH} characters.")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise ValidationError("Repository URL must not contain whitespace or control characters.")
    if "?" in cleaned:
        raise ValidationError("Repository URL must not include a query string.")
    if "#" in cleaned:
        raise ValidationError("Repository URL must not include a URL fragment.")

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        raise ValidationError("Only https:// GitHub repository URLs are accepted.")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ValidationError("Repository URL must not contain embedded credentials.")
    if parsed.port is not None or ":" in parsed.netloc:
        raise ValidationError("Repository URL must not include an explicit port.")
    if (parsed.hostname or "").lower() != "github.com":
        raise ValidationError("Only github.com repository URLs are accepted.")

    # Reject backslashes or encoded slashes that could obscure path boundaries.
    if "\\" in parsed.path or "%2f" in parsed.path.lower() or "%5c" in parsed.path.lower():
        raise ValidationError("Repository URL contains invalid path characters.")

    raw_path = parsed.path.rstrip("/")
    segments = [seg for seg in raw_path.split("/") if seg != ""]
    # Also reject empty internal segments like //owner//repo.
    if raw_path.startswith("/") and len(raw_path[1:].split("/")) != len(segments):
        raise ValidationError("Repository URL must match https://github.com/{owner}/{repo}.")
    if len(segments) != 2:
        raise ValidationError("Repository URL must match https://github.com/{owner}/{repo}.")

    owner, repo = segments
    if repo.lower().endswith(".git"):
        repo = repo[:-4]

    if not owner or len(owner) > MAX_IDENTIFIER_LENGTH:
        raise ValidationError(f"Repository owner must be 1 to {MAX_IDENTIFIER_LENGTH} characters.")
    if not _OWNER_PATTERN.match(owner):
        raise ValidationError("Repository owner contains invalid characters.")

    if not repo or len(repo) > MAX_IDENTIFIER_LENGTH:
        raise ValidationError(f"Repository name must be 1 to {MAX_IDENTIFIER_LENGTH} characters.")
    if repo in {".", ".."} or not _REPO_PATTERN.match(repo):
        raise ValidationError("Repository name contains invalid characters.")

    canonical_url = f"https://github.com/{owner}/{repo}"
    normalized_url = f"https://github.com/{owner.lower()}/{repo.lower()}"

    return NormalizedGitHubRepository(
        url=canonical_url,
        normalized_url=normalized_url,
        provider="github",
        owner=owner,
        name=repo,
    )


def register_repository(db: Session, raw_url: str) -> Repository:
    """Enforce write gate, validate URL, and persist repository relying on DB uniqueness."""
    settings = get_settings()
    if not settings.writes_enabled:
        raise WritesDisabledError("Repository registration is currently disabled.")

    parsed = parse_and_normalize_github_url(raw_url)

    repository = Repository(
        url=parsed.url,
        normalized_url=parsed.normalized_url,
        provider=parsed.provider,
        owner=parsed.owner,
        name=parsed.name,
    )
    try:
        return repository_store.insert_repository(db, repository)
    except IntegrityError as exc:
        logger.info("Duplicate repository rejected by database constraint.")
        raise ConflictError(
            "This repository is already registered.",
            code="DUPLICATE_REPOSITORY",
        ) from exc


def list_repositories(
    db: Session,
    *,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Repository], int]:
    """Return persisted repositories ordered newest first."""
    return repository_store.fetch_repositories(db, limit=limit, offset=offset)


def get_repository_by_id(db: Session, repository_id: UUID) -> Repository:
    """Fetch a single repository record or raise NotFoundError."""
    repository = repository_store.fetch_repository_by_id(db, repository_id)
    if repository is None:
        raise NotFoundError("Repository not found.")
    return repository
