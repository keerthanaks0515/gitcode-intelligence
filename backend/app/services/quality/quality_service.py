"""Quality analysis foundation service with clean analyzer extension point.

Phase 6.1 intentionally registers no analyzers and produces no fabricated
findings or composite scores. Later Phase 6 milestones will register
deterministic static analyzers implementing the QualityAnalyzer protocol.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import (
    AppError,
    NotFoundError,
    WritesDisabledError,
)
from app.data import quality_store, repository_store
from app.models.quality import RepositoryQualityFinding, RepositoryQualityRun
from app.schemas.quality import (
    QualityRunResponse,
    QualityRunSummary,
    QualityStatusResponse,
)

logger = logging.getLogger(__name__)

_MAX_ERROR_MESSAGE_LENGTH = 500
_SECRET_LIKE_PATTERN = re.compile(
    r"(?i)(api[_-]?key|token|secret|password|authorization|bearer)\s*[:=]\s*[^\s,;'\"]+"
)


class QualityAnalyzer(Protocol):
    """Extension point for future deterministic Phase 6 analyzers."""

    name: str
    category: str

    def analyze(self, repository_id: UUID, run_id: UUID) -> list[RepositoryQualityFinding]:
        """Run static analysis and return normalized, sanitized findings."""


# Intentionally empty in Phase 6.1.
_REGISTERED_ANALYZERS: tuple[QualityAnalyzer, ...] = ()


def get_registered_analyzers() -> tuple[QualityAnalyzer, ...]:
    """Return currently registered quality analyzers."""
    return _REGISTERED_ANALYZERS


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def sanitize_error_message(message: str) -> str:
    """Strip control whitespace, redact secret-like tokens, and bound length."""
    cleaned = " ".join((message or "").split())
    cleaned = _SECRET_LIKE_PATTERN.sub(r"\1=[REDACTED]", cleaned)
    if len(cleaned) > _MAX_ERROR_MESSAGE_LENGTH:
        return cleaned[: _MAX_ERROR_MESSAGE_LENGTH - 3] + "..."
    return cleaned or "Quality analysis encountered an unspecified error."


def _require_repository(db: Session, repository_id: UUID) -> None:
    if repository_store.fetch_repository_by_id(db, repository_id) is None:
        raise NotFoundError("Repository not found.")


def _build_run_summary(
    db: Session,
    repository_id: UUID,
    run: RepositoryQualityRun,
) -> QualityRunSummary:
    by_severity = quality_store.count_findings_by_severity(
        db, repository_id, run_id=run.id
    )
    by_category = quality_store.count_findings_by_category(
        db, repository_id, run_id=run.id
    )
    total_findings = sum(by_severity.values())
    return QualityRunSummary(
        run=QualityRunResponse.model_validate(run),
        total_findings=total_findings,
        counts_by_severity=by_severity,
        counts_by_category=by_category,
    )


def trigger_quality_analysis(
    db: Session,
    repository_id: UUID,
) -> RepositoryQualityRun:
    """Create and execute a quality run lifecycle without fabricating findings or scores."""
    settings = get_settings()
    if not settings.writes_enabled:
        raise WritesDisabledError("Quality analysis is currently disabled.")

    _require_repository(db, repository_id)

    run = quality_store.create_quality_run(
        db,
        repository_id,
        status="pending",
        partial=False,
    )

    started_at = _utc_now()
    quality_store.update_quality_run_status(
        db,
        repository_id,
        run.id,
        status="running",
        started_at=started_at,
    )

    try:
        analyzers = get_registered_analyzers()
        if not analyzers:
            completed = quality_store.complete_quality_run(
                db,
                repository_id,
                run.id,
                status="completed_with_warnings",
                completed_at=_utc_now(),
                partial=True,
                error_code="NO_ANALYZERS_REGISTERED",
                error_message=sanitize_error_message(
                    "Quality analysis foundation is ready, but no quality or security analyzers "
                    "are registered in Phase 6.1. No findings or scores were generated."
                ),
            )
            assert completed is not None
            return completed

        # Extension path for future Phase 6.2+ analyzers.
        collected: list[RepositoryQualityFinding] = []
        had_warnings = False
        for analyzer in analyzers:
            try:
                collected.extend(analyzer.analyze(repository_id, run.id))
            except Exception as exc:
                had_warnings = True
                logger.error(
                    "Quality analyzer %s failed: %s",
                    getattr(analyzer, "name", "unknown"),
                    exc.__class__.__name__,
                )

        if collected:
            quality_store.save_quality_findings(db, repository_id, run.id, collected)

        final_status = "completed_with_warnings" if had_warnings else "completed"
        completed = quality_store.complete_quality_run(
            db,
            repository_id,
            run.id,
            status=final_status,
            completed_at=_utc_now(),
            partial=had_warnings,
            error_code="ANALYZER_WARNING" if had_warnings else None,
            error_message=(
                sanitize_error_message("One or more quality analyzers reported errors.")
                if had_warnings
                else None
            ),
        )
        assert completed is not None
        return completed

    except AppError:
        raise
    except Exception as exc:
        logger.error("Unexpected quality analysis failure: %s", exc.__class__.__name__)
        quality_store.fail_quality_run(
            db,
            repository_id,
            run.id,
            error_code="QUALITY_ANALYSIS_FAILED",
            error_message=sanitize_error_message(
                "Quality analysis failed due to an unexpected internal error."
            ),
            completed_at=_utc_now(),
        )
        raise AppError(
            "Quality analysis failed due to an unexpected internal error.",
            code="QUALITY_ANALYSIS_FAILED",
            status_code=500,
        ) from exc


def get_latest_quality_status(
    db: Session,
    repository_id: UUID,
) -> QualityStatusResponse:
    """Return latest quality run summary or an explicit empty state."""
    _require_repository(db, repository_id)
    analyzers_count = len(get_registered_analyzers())
    latest = quality_store.fetch_latest_quality_run(db, repository_id)
    if latest is None:
        return QualityStatusResponse(
            repository_id=repository_id,
            has_runs=False,
            latest_run=None,
            analyzers_registered=analyzers_count,
            message="No quality analysis runs exist for this repository yet.",
        )

    summary = _build_run_summary(db, repository_id, latest)
    msg = (
        latest.error_message
        if latest.error_message
        else f"Latest quality run status: {latest.status}."
    )
    return QualityStatusResponse(
        repository_id=repository_id,
        has_runs=True,
        latest_run=summary,
        analyzers_registered=analyzers_count,
        message=msg,
    )


def get_quality_run(
    db: Session,
    repository_id: UUID,
    run_id: UUID,
) -> RepositoryQualityRun:
    """Return a single quality run verified to belong to repository_id."""
    _require_repository(db, repository_id)
    run = quality_store.fetch_quality_run_by_id(db, repository_id, run_id)
    if run is None:
        raise NotFoundError("Quality analysis run not found.")
    return run


def get_quality_runs(
    db: Session,
    repository_id: UUID,
    *,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[RepositoryQualityRun], int]:
    """Return paginated quality run history for a repository."""
    _require_repository(db, repository_id)
    return quality_store.list_quality_runs(db, repository_id, limit=limit, offset=offset)


def get_quality_findings(
    db: Session,
    repository_id: UUID,
    *,
    run_id: UUID | None = None,
    category: str | None = None,
    severity: str | None = None,
    file_path: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[RepositoryQualityFinding], int]:
    """Return paginated findings with validated optional filters."""
    _require_repository(db, repository_id)
    if run_id is not None:
        if quality_store.fetch_quality_run_by_id(db, repository_id, run_id) is None:
            raise NotFoundError("Quality analysis run not found.")
    return quality_store.list_quality_findings(
        db,
        repository_id,
        run_id=run_id,
        category=category,
        severity=severity,
        file_path=file_path,
        limit=limit,
        offset=offset,
    )
