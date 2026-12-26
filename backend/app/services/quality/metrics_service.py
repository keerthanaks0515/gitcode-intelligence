"""Per-file quality metrics builder and cache-reuse helper."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from app.models.quality import RepositoryQualityFileMetric
from app.services.quality.radon_analyzer import RadonFileResult
from app.services.quality.ruff_analyzer import RuffFileResult


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def build_file_metric(
    *,
    repository_id: UUID,
    run_id: UUID,
    file_path: str,
    content_sha256: str,
    radon_result: RadonFileResult | None,
    ruff_result: RuffFileResult | None,
) -> RepositoryQualityFileMetric:
    """Build a RepositoryQualityFileMetric distinguishing unavailable (None) from zero."""
    return RepositoryQualityFileMetric(
        repository_id=repository_id,
        run_id=run_id,
        file_path=file_path,
        language="Python",
        content_sha256=content_sha256,
        loc=radon_result.loc if radon_result else None,
        lloc=radon_result.lloc if radon_result else None,
        sloc=radon_result.sloc if radon_result else None,
        functions_count=radon_result.functions_count if radon_result else None,
        classes_count=radon_result.classes_count if radon_result else None,
        cyclomatic_complexity_total=(
            radon_result.cyclomatic_complexity_total if radon_result else None
        ),
        cyclomatic_complexity_max=(
            radon_result.cyclomatic_complexity_max if radon_result else None
        ),
        complexity_grade=radon_result.complexity_grade if radon_result else None,
        maintainability_index=(
            radon_result.maintainability_index if radon_result else None
        ),
        ruff_error_count=ruff_result.error_count if ruff_result else None,
        ruff_warning_count=ruff_result.warning_count if ruff_result else None,
        radon_version=radon_result.radon_version if radon_result else None,
        ruff_version=ruff_result.ruff_version if ruff_result else None,
        analyzed_at=_utc_now(),
    )


def clone_file_metric_for_run(
    cached: RepositoryQualityFileMetric,
    *,
    repository_id: UUID,
    run_id: UUID,
) -> RepositoryQualityFileMetric:
    """Clone a verified cached file metric row into a new run."""
    return RepositoryQualityFileMetric(
        repository_id=repository_id,
        run_id=run_id,
        file_path=cached.file_path,
        language=cached.language,
        content_sha256=cached.content_sha256,
        loc=cached.loc,
        lloc=cached.lloc,
        sloc=cached.sloc,
        functions_count=cached.functions_count,
        classes_count=cached.classes_count,
        cyclomatic_complexity_total=cached.cyclomatic_complexity_total,
        cyclomatic_complexity_max=cached.cyclomatic_complexity_max,
        complexity_grade=cached.complexity_grade,
        maintainability_index=cached.maintainability_index,
        ruff_error_count=cached.ruff_error_count,
        ruff_warning_count=cached.ruff_warning_count,
        radon_version=cached.radon_version,
        ruff_version=cached.ruff_version,
        analyzed_at=cached.analyzed_at,
    )


def can_reuse_cached_metric(
    cached: RepositoryQualityFileMetric | None,
    *,
    content_sha256: str,
    radon_version: str | None,
    ruff_version: str | None,
) -> bool:
    """Return True only when file hash and installed analyzer versions all match."""
    if cached is None or not content_sha256:
        return False
    if cached.content_sha256 != content_sha256:
        return False
    if radon_version is not None and cached.radon_version != radon_version:
        return False
    if ruff_version is not None and cached.ruff_version != ruff_version:
        return False
    return True
