"""Unauthenticated GitHub public REST API and raw-content client service."""

from __future__ import annotations

import base64
import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx

from app.core.config import get_settings
from app.core.exceptions import (
    ExternalServiceError,
    NotFoundError,
    RateLimitError,
)
from app.schemas.github import GitHubRepositoryMetadata
from app.services.repository_service import parse_and_normalize_github_url

logger = logging.getLogger(__name__)

# Fixed official GitHub hostnames only (prevents SSRF).
GITHUB_API_BASE = "https://api.github.com"
GITHUB_RAW_BASE = "https://raw.githubusercontent.com"


@dataclass(frozen=True)
class GitHubRepoSnapshot:
    """Full Phase 2 GitHub API snapshot for a public repository."""

    owner: str
    name: str
    url: str
    visibility: str
    description: str | None
    primary_language: str | None
    default_branch: str
    stars: int
    forks: int
    watchers: int
    open_issues_count: int
    size_kb: int
    license_name: str | None
    topics: list[str]
    repo_created_at: datetime
    repo_updated_at: datetime
    languages: dict[str, int]
    tree_entries: list[dict[str, Any]]
    tree_truncated: bool
    readme_text: str | None
    commit_sha: str | None = None


def _github_headers() -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "User-Agent": "GitCode-Intelligence/0.2",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _build_timeout() -> httpx.Timeout:
    timeout_sec = get_settings().github_api_timeout_seconds
    return httpx.Timeout(connect=min(5.0, timeout_sec), read=timeout_sec, write=5.0, pool=5.0)


def _handle_github_error_status(response: httpx.Response) -> None:
    if response.status_code == 404:
        raise NotFoundError("GitHub repository not found, deleted, or is private.")
    if response.status_code in {403, 429}:
        remaining = response.headers.get("X-RateLimit-Remaining")
        if remaining == "0" or response.status_code == 429:
            raise RateLimitError(
                "GitHub public API rate limit exceeded. Please wait and try again."
            )
        raise NotFoundError(
            "GitHub repository is private or inaccessible without authentication."
        )
    if response.status_code == 422:
        raise ExternalServiceError(
            "GitHub API could not process the repository request (422)."
        )
    logger.warning("GitHub API returned unexpected status %s", response.status_code)
    raise ExternalServiceError(
        "GitHub API returned an unexpected error while fetching repository data."
    )


def _get_json(client: httpx.Client, url: str) -> dict[str, Any]:
    try:
        response = client.get(url, headers=_github_headers())
    except httpx.TimeoutException as exc:
        logger.warning("GitHub API request timed out")
        raise ExternalServiceError(
            "Timed out while contacting GitHub. Please try again."
        ) from exc
    except httpx.RequestError as exc:
        logger.warning("GitHub API request failed: %s", exc.__class__.__name__)
        raise ExternalServiceError(
            "Unable to reach GitHub API. Please try again later."
        ) from exc

    if response.status_code != 200:
        _handle_github_error_status(response)

    try:
        data = response.json()
    except ValueError as exc:
        raise ExternalServiceError("Received an invalid JSON response from GitHub API.") from exc

    if not isinstance(data, dict):
        raise ExternalServiceError("Received an unexpected response format from GitHub API.")
    return data


def fetch_public_repository_metadata(raw_url: str) -> GitHubRepositoryMetadata:
    """Validate a GitHub URL and fetch public metadata from GitHub's REST API."""
    parsed = parse_and_normalize_github_url(raw_url)
    api_url = f"{GITHUB_API_BASE}/repos/{parsed.owner}/{parsed.name}"

    with httpx.Client(timeout=_build_timeout()) as client:
        data = _get_json(client, api_url)

    if data.get("private") is True:
        raise NotFoundError("GitHub repository not found or is private.")

    try:
        owner_obj = data.get("owner") or {}
        owner_login = str(owner_obj.get("login") or parsed.owner)
        return GitHubRepositoryMetadata(
            name=str(data["name"]),
            owner=owner_login,
            description=data.get("description"),
            primary_language=data.get("language"),
            stars=int(data.get("stargazers_count", 0)),
            forks=int(data.get("forks_count", 0)),
            default_branch=str(data["default_branch"]),
            created_at=datetime.fromisoformat(str(data["created_at"]).replace("Z", "+00:00")),
            updated_at=datetime.fromisoformat(str(data["updated_at"]).replace("Z", "+00:00")),
            html_url=str(data.get("html_url") or parsed.url),
        )
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning("Failed to parse GitHub repository payload: %s", exc.__class__.__name__)
        raise ExternalServiceError(
            "GitHub API response was missing expected repository metadata fields."
        ) from exc


def fetch_repository_snapshot(raw_url: str) -> GitHubRepoSnapshot:
    """Fetch metadata, languages, recursive Git tree, and README from GitHub REST API."""
    parsed = parse_and_normalize_github_url(raw_url)
    repo_base = f"{GITHUB_API_BASE}/repos/{parsed.owner}/{parsed.name}"

    with httpx.Client(timeout=_build_timeout()) as client:
        repo_data = _get_json(client, repo_base)
        if repo_data.get("private") is True:
            raise NotFoundError("GitHub repository not found or is private.")

        try:
            owner_obj = repo_data.get("owner") or {}
            owner_login = str(owner_obj.get("login") or parsed.owner)
            repo_name = str(repo_data["name"])
            default_branch = str(repo_data["default_branch"])
            license_obj = repo_data.get("license")
            license_name = (
                str(license_obj.get("spdx_id") or license_obj.get("name"))
                if isinstance(license_obj, dict)
                and (license_obj.get("spdx_id") or license_obj.get("name"))
                else None
            )
            if license_name == "NOASSERTION":
                license_name = str(license_obj.get("name") or "Custom")
            topics_raw = repo_data.get("topics")
            topics = (
                [str(t) for t in topics_raw if isinstance(t, str)]
                if isinstance(topics_raw, list)
                else []
            )
            repo_created_at = datetime.fromisoformat(
                str(repo_data["created_at"]).replace("Z", "+00:00")
            )
            repo_updated_at = datetime.fromisoformat(
                str(repo_data["updated_at"]).replace("Z", "+00:00")
            )
        except (KeyError, TypeError, ValueError) as exc:
            logger.warning("Malformed GitHub metadata payload: %s", exc.__class__.__name__)
            raise ExternalServiceError(
                "GitHub API response was missing expected repository metadata fields."
            ) from exc

        # 2. Languages
        languages_raw = _get_json(client, f"{repo_base}/languages")
        languages: dict[str, int] = {
            str(k): int(v)
            for k, v in languages_raw.items()
            if isinstance(v, (int, float)) and int(v) >= 0
        }

        # 3. Recursive Git tree (empty repositories may return 404 or 409; handle gracefully)
        tree_entries: list[dict[str, Any]] = []
        tree_truncated = False
        encoded_branch = quote(default_branch, safe="")
        try:
            tree_resp = client.get(
                f"{repo_base}/git/trees/{encoded_branch}?recursive=1",
                headers=_github_headers(),
            )
            if tree_resp.status_code == 200:
                tree_json = tree_resp.json()
                if isinstance(tree_json, dict):
                    raw_tree = tree_json.get("tree")
                    if isinstance(raw_tree, list):
                        tree_entries = [item for item in raw_tree if isinstance(item, dict)]
                    tree_truncated = bool(tree_json.get("truncated", False))
            elif tree_resp.status_code in {403, 429}:
                _handle_github_error_status(tree_resp)
        except httpx.TimeoutException as exc:
            raise ExternalServiceError(
                "Timed out while retrieving repository file tree from GitHub."
            ) from exc
        except httpx.RequestError as exc:
            raise ExternalServiceError(
                "Network error while retrieving repository file tree from GitHub."
            ) from exc

        # 4. Latest commit SHA on default branch (non-fatal if empty repository)
        commit_sha: str | None = None
        try:
            commit_resp = client.get(
                f"{repo_base}/commits/{encoded_branch}",
                headers=_github_headers(),
            )
            if commit_resp.status_code == 200:
                commit_json = commit_resp.json()
                if isinstance(commit_json, dict) and isinstance(commit_json.get("sha"), str):
                    commit_sha = commit_json["sha"][:64]
            elif commit_resp.status_code in {403, 429}:
                _handle_github_error_status(commit_resp)
        except (httpx.RequestError, httpx.TimeoutException, ValueError):
            logger.info("Commit SHA lookup skipped due to non-fatal error.")

        # 5. README (404 means repository has no README)
        readme_text: str | None = None
        try:
            readme_resp = client.get(f"{repo_base}/readme", headers=_github_headers())
            if readme_resp.status_code == 200:
                readme_json = readme_resp.json()
                if isinstance(readme_json, dict) and isinstance(readme_json.get("content"), str):
                    encoding = str(readme_json.get("encoding") or "base64").lower()
                    if encoding == "base64":
                        decoded = base64.b64decode(readme_json["content"], validate=False)
                        readme_text = decoded.decode("utf-8", errors="replace")
            elif readme_resp.status_code in {403, 429}:
                _handle_github_error_status(readme_resp)
        except (httpx.RequestError, httpx.TimeoutException, ValueError):
            logger.info("README retrieval skipped due to non-fatal error.")

    return GitHubRepoSnapshot(
        owner=owner_login,
        name=repo_name,
        url=str(repo_data.get("html_url") or parsed.url),
        visibility=str(repo_data.get("visibility") or "public"),
        description=repo_data.get("description"),
        primary_language=repo_data.get("language"),
        default_branch=default_branch,
        stars=int(repo_data.get("stargazers_count", 0)),
        forks=int(repo_data.get("forks_count", 0)),
        watchers=int(repo_data.get("watchers_count", 0)),
        open_issues_count=int(repo_data.get("open_issues_count", 0)),
        size_kb=int(repo_data.get("size", 0)),
        license_name=license_name,
        topics=topics,
        repo_created_at=repo_created_at,
        repo_updated_at=repo_updated_at,
        languages=languages,
        tree_entries=tree_entries,
        tree_truncated=tree_truncated,
        readme_text=readme_text,
        commit_sha=commit_sha,
    )


def compute_sha256(raw_bytes: bytes) -> str:
    """Compute deterministic SHA-256 hex digest of raw file bytes."""
    return hashlib.sha256(raw_bytes).hexdigest()


def fetch_raw_files_with_hashes(
    owner: str,
    repo: str,
    branch: str,
    file_paths: list[str],
) -> tuple[dict[str, str], dict[str, str]]:
    """Fetch bounded UTF-8 text files and return (contents_by_path, sha256_by_path)."""
    settings = get_settings()
    max_bytes = settings.analysis_max_file_bytes
    contents: dict[str, str] = {}
    hashes: dict[str, str] = {}

    if not file_paths:
        return contents, hashes

    encoded_owner = quote(owner, safe="")
    encoded_repo = quote(repo, safe="")
    encoded_branch = quote(branch, safe="")

    with httpx.Client(timeout=_build_timeout()) as client:
        for rel_path in file_paths:
            clean_path = rel_path.strip().lstrip("/")
            if (
                not clean_path
                or "\\" in clean_path
                or ".." in clean_path.split("/")
                or clean_path.startswith("http")
            ):
                continue

            encoded_path = "/".join(quote(seg, safe="") for seg in clean_path.split("/"))
            raw_url = f"{GITHUB_RAW_BASE}/{encoded_owner}/{encoded_repo}/{encoded_branch}/{encoded_path}"

            try:
                resp = client.get(raw_url, headers={"User-Agent": "GitCode-Intelligence/0.3"})
                if resp.status_code != 200:
                    continue
                raw_bytes = resp.content
                if len(raw_bytes) > max_bytes:
                    continue
                if b"\x00" in raw_bytes:
                    continue
                hashes[clean_path] = compute_sha256(raw_bytes)
                contents[clean_path] = raw_bytes.decode("utf-8", errors="replace")
            except (httpx.TimeoutException, httpx.RequestError):
                logger.info("Skipped raw file fetch for %s due to network error.", clean_path)
                continue

    return contents, hashes


def fetch_raw_file_contents(
    owner: str,
    repo: str,
    branch: str,
    file_paths: list[str],
) -> dict[str, str]:
    """Safely fetch bounded UTF-8 text files from raw.githubusercontent.com only."""
    contents, _ = fetch_raw_files_with_hashes(owner, repo, branch, file_paths)
    return contents
