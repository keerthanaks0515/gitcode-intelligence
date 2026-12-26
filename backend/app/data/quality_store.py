"""Data-access layer for Phase 6.1 quality analysis runs and findings."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.quality import (
    QUALITY_CATEGORIES,
    QUALITY_SEVERITIES,
    RepositoryQualityFileMetric,
    RepositoryQualityFinding,
    RepositoryQualityRun,
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def create_quality_run(
    db: Session,
    repository_id: UUID,
    *,
    status: str = "pending",
    started_at: datetime | None = None,
    partial: bool = False,
) -> RepositoryQualityRun:
    """Create and persist a new quality analysis run scoped to a repository."""
    run = RepositoryQualityRun(
        repository_id=repository_id,
        status=status,
        started_at=started_at,
        partial=partial,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def fetch_quality_run_by_id(
    db: Session,
    repository_id: UUID,
    run_id: UUID,
) -> RepositoryQualityRun | None:
    """Fetch a single quality run strictly scoped to repository_id."""
    return db.scalar(
        select(RepositoryQualityRun).where(
            RepositoryQualityRun.id == run_id,
            RepositoryQualityRun.repository_id == repository_id,
        )
    )


def fetch_latest_quality_run(
    db: Session,
    repository_id: UUID,
) -> RepositoryQualityRun | None:
    """Return the most recent quality run for a repository."""
    return db.scalar(
        select(RepositoryQualityRun)
        .where(RepositoryQualityRun.repository_id == repository_id)
        .order_by(
            RepositoryQualityRun.created_at.desc(),
            RepositoryQualityRun.id.desc(),
        )
        .limit(1)
    )


def fetch_latest_completed_quality_run(
    db: Session,
    repository_id: UUID,
) -> RepositoryQualityRun | None:
    """Return the most recent completed (or completed_with_warnings) run for cache reuse."""
    return db.scalar(
        select(RepositoryQualityRun)
        .where(
            RepositoryQualityRun.repository_id == repository_id,
            RepositoryQualityRun.status.in_(["completed", "completed_with_warnings"]),
        )
        .order_by(
            RepositoryQualityRun.created_at.desc(),
            RepositoryQualityRun.id.desc(),
        )
        .limit(1)
    )


def list_quality_runs(
    db: Session,
    repository_id: UUID,
    *,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[RepositoryQualityRun], int]:
    """List paginated quality run history strictly scoped to repository_id."""
    filters = [RepositoryQualityRun.repository_id == repository_id]
    total = (
        db.scalar(select(func.count()).select_from(RepositoryQualityRun).where(*filters)) or 0
    )
    rows = db.scalars(
        select(RepositoryQualityRun)
        .where(*filters)
        .order_by(
            RepositoryQualityRun.created_at.desc(),
            RepositoryQualityRun.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def update_quality_run_status(
    db: Session,
    repository_id: UUID,
    run_id: UUID,
    *,
    status: str,
    started_at: datetime | None = None,
    partial: bool | None = None,
) -> RepositoryQualityRun | None:
    """Update lifecycle status on a repository-scoped quality run."""
    run = fetch_quality_run_by_id(db, repository_id, run_id)
    if run is None:
        return None
    run.status = status
    if started_at is not None:
        run.started_at = started_at
    if partial is not None:
        run.partial = partial
    run.updated_at = _utc_now()
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def complete_quality_run(
    db: Session,
    repository_id: UUID,
    run_id: UUID,
    *,
    status: str = "completed",
    completed_at: datetime | None = None,
    duration_ms: int | None = None,
    partial: bool = False,
    error_code: str | None = None,
    error_message: str | None = None,
    reused_files_count: int | None = None,
    reanalyzed_files_count: int | None = None,
    skipped_files_count: int | None = None,
    failed_files_count: int | None = None,
    analyzer_versions: dict | None = None,
) -> RepositoryQualityRun | None:
    """Finalize a quality run as completed or completed_with_warnings."""
    run = fetch_quality_run_by_id(db, repository_id, run_id)
    if run is None:
        return None
    now = completed_at or _utc_now()
    run.status = status
    run.completed_at = now
    run.partial = partial
    run.error_code = error_code
    run.error_message = error_message
    if reused_files_count is not None:
        run.reused_files_count = reused_files_count
    if reanalyzed_files_count is not None:
        run.reanalyzed_files_count = reanalyzed_files_count
    if skipped_files_count is not None:
        run.skipped_files_count = skipped_files_count
    if failed_files_count is not None:
        run.failed_files_count = failed_files_count
    if analyzer_versions is not None:
        run.analyzer_versions = analyzer_versions
    if duration_ms is not None:
        run.duration_ms = max(0, duration_ms)
    elif run.started_at is not None:
        started = run.started_at
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        run.duration_ms = max(0, int((now - started).total_seconds() * 1000))
    run.updated_at = now
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def fail_quality_run(
    db: Session,
    repository_id: UUID,
    run_id: UUID,
    *,
    error_code: str,
    error_message: str,
    completed_at: datetime | None = None,
    duration_ms: int | None = None,
) -> RepositoryQualityRun | None:
    """Safely mark a quality run as failed with sanitized error metadata."""
    return complete_quality_run(
        db,
        repository_id,
        run_id,
        status="failed",
        completed_at=completed_at,
        duration_ms=duration_ms,
        partial=True,
        error_code=error_code,
        error_message=error_message,
    )


def save_quality_findings(
    db: Session,
    repository_id: UUID,
    run_id: UUID,
    findings: Sequence[RepositoryQualityFinding],
) -> list[RepositoryQualityFinding]:
    """Persist normalized quality findings inside a single transaction."""
    if not findings:
        return []
    for item in findings:
        if item.repository_id != repository_id or item.run_id != run_id:
            raise ValueError("Finding repository_id and run_id must match the target run.")
    try:
        db.add_all(findings)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return list(findings)


def list_quality_findings(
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
    """Query paginated quality findings strictly scoped to repository_id."""
    filters = [RepositoryQualityFinding.repository_id == repository_id]
    if run_id is not None:
        filters.append(RepositoryQualityFinding.run_id == run_id)
    if category is not None:
        filters.append(RepositoryQualityFinding.category == category)
    if severity is not None:
        filters.append(RepositoryQualityFinding.severity == severity)
    if file_path is not None:
        filters.append(RepositoryQualityFinding.file_path == file_path)

    total = (
        db.scalar(select(func.count()).select_from(RepositoryQualityFinding).where(*filters))
        or 0
    )
    rows = db.scalars(
        select(RepositoryQualityFinding)
        .where(*filters)
        .order_by(
            RepositoryQualityFinding.created_at.desc(),
            RepositoryQualityFinding.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def count_findings_by_severity(
    db: Session,
    repository_id: UUID,
    *,
    run_id: UUID | None = None,
) -> dict[str, int]:
    """Return finding counts grouped by severity (zero-filled for known severities)."""
    filters = [RepositoryQualityFinding.repository_id == repository_id]
    if run_id is not None:
        filters.append(RepositoryQualityFinding.run_id == run_id)

    rows = db.execute(
        select(RepositoryQualityFinding.severity, func.count())
        .where(*filters)
        .group_by(RepositoryQualityFinding.severity)
    ).all()
    counts = {sev: 0 for sev in QUALITY_SEVERITIES}
    for sev, cnt in rows:
        counts[str(sev)] = int(cnt)
    return counts


def count_findings_by_category(
    db: Session,
    repository_id: UUID,
    *,
    run_id: UUID | None = None,
) -> dict[str, int]:
    """Return finding counts grouped by category (zero-filled for known categories)."""
    filters = [RepositoryQualityFinding.repository_id == repository_id]
    if run_id is not None:
        filters.append(RepositoryQualityFinding.run_id == run_id)

    rows = db.execute(
        select(RepositoryQualityFinding.category, func.count())
        .where(*filters)
        .group_by(RepositoryQualityFinding.category)
    ).all()
    counts = {cat: 0 for cat in QUALITY_CATEGORIES}
    for cat, cnt in rows:
        counts[str(cat)] = int(cnt)
    return counts


def save_file_metrics(
    db: Session,
    repository_id: UUID,
    run_id: UUID,
    metrics: Sequence[RepositoryQualityFileMetric],
) -> list[RepositoryQualityFileMetric]:
    """Persist per-file quality metrics inside a single transaction."""
    if not metrics:
        return []
    for item in metrics:
        if item.repository_id != repository_id or item.run_id != run_id:
            raise ValueError("File metric repository_id and run_id must match the target run.")
    try:
        db.add_all(metrics)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return list(metrics)


def list_file_metrics(
    db: Session,
    repository_id: UUID,
    *,
    run_id: UUID | None = None,
    file_path: str | None = None,
    sort_by: str = "file_path",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[RepositoryQualityFileMetric], int]:
    """Query paginated per-file metrics strictly scoped to repository_id."""
    filters = [RepositoryQualityFileMetric.repository_id == repository_id]
    if run_id is not None:
        filters.append(RepositoryQualityFileMetric.run_id == run_id)
    if file_path is not None:
        filters.append(RepositoryQualityFileMetric.file_path == file_path)

    sort_map = {
        "file_path": RepositoryQualityFileMetric.file_path.asc(),
        "complexity": RepositoryQualityFileMetric.cyclomatic_complexity_max.desc(),
        "maintainability": RepositoryQualityFileMetric.maintainability_index.asc(),
        "loc": RepositoryQualityFileMetric.loc.desc(),
        "ruff_errors": RepositoryQualityFileMetric.ruff_error_count.desc(),
    }
    order_clause = sort_map.get(sort_by, RepositoryQualityFileMetric.file_path.asc())

    total = (
        db.scalar(select(func.count()).select_from(RepositoryQualityFileMetric).where(*filters))
        or 0
    )
    rows = db.scalars(
        select(RepositoryQualityFileMetric)
        .where(*filters)
        .order_by(order_clause, RepositoryQualityFileMetric.file_path.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)
