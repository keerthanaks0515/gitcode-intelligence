"""Phase 6.2 quality analysis orchestration service (Radon + Ruff + incremental reuse)."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import (
    AppError,
    NotFoundError,
    ValidationError,
    WritesDisabledError,
)
from app.data import analysis_store, quality_store, repository_store
from app.models.quality import (
    RepositoryQualityFileMetric,
    RepositoryQualityFinding,
    RepositoryQualityRun,
)
from app.schemas.quality import (
    QualityRunResponse,
    QualityRunSummary,
    QualityStatusResponse,
)
from app.services import github_service
from app.services.quality.analyzer_registry import get_analyzer_registry
from app.services.quality.finding_service import (
    clone_findings_for_run,
    deduplicate_findings,
    redact_sensitive_text,
)
from app.services.quality.metrics_service import (
    build_file_metric,
    can_reuse_cached_metric,
    clone_file_metric_for_run,
)

logger = logging.getLogger(__name__)

_MAX_ERROR_MESSAGE_LENGTH = 500
_SECRET_LIKE_PATTERN = re.compile(
    r"(?i)(api[_-]?key|token|secret|password|authorization|bearer)\s*[:=]\s*[^\s,;'\"]+"
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def sanitize_error_message(message: str) -> str:
    """Strip control whitespace, redact secret-like tokens, and bound length."""
    redacted = redact_sensitive_text(message, max_length=_MAX_ERROR_MESSAGE_LENGTH)
    if redacted:
        redacted = _SECRET_LIKE_PATTERN.sub(r"\1=[REDACTED]", redacted)
    return redacted or "Quality analysis encountered an unspecified error."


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


def _select_python_files(files, *, max_files: int) -> tuple[list[str], int, bool]:
    """Return (selected_python_paths, skipped_non_python_or_excluded_count, truncated)."""
    candidates: list[str] = []
    skipped = 0
    for f in files:
        if f.node_type != "blob":
            continue
        ext = (f.extension or "").lower()
        if f.skipped_reason or ext != ".py":
            skipped += 1
            continue
        candidates.append(f.path)

    truncated = len(candidates) > max_files
    if truncated:
        skipped += len(candidates) - max_files
    return candidates[:max_files], skipped, truncated


def trigger_quality_analysis(
    db: Session,
    repository_id: UUID,
    *,
    force: bool = False,
) -> RepositoryQualityRun:
    """Run Radon & Ruff code quality analysis with SHA-256 incremental result reuse."""
    settings = get_settings()
    if not settings.writes_enabled:
        raise WritesDisabledError("Quality analysis is currently disabled.")

    repository = repository_store.fetch_repository_by_id(db, repository_id)
    if repository is None:
        raise NotFoundError("Repository not found.")

    analysis = analysis_store.fetch_latest_analysis(db, repository_id)
    if analysis is None or analysis.status not in {"completed", "partially_completed"}:
        raise ValidationError(
            "Run repository analysis before executing code quality analysis."
        )

    registry = get_analyzer_registry()
    analyzer_versions = registry.get_versions()
    radon_version = analyzer_versions.get("radon")
    ruff_version = analyzer_versions.get("ruff")

    previous_run = quality_store.fetch_latest_completed_quality_run(db, repository_id)

    run = quality_store.create_quality_run(
        db,
        repository_id,
        status="pending",
        partial=False,
    )
    quality_store.update_quality_run_status(
        db,
        repository_id,
        run.id,
        status="running",
        started_at=_utc_now(),
    )

    try:
        # 1. Select bounded Python files from latest Phase 2 file tree
        file_rows, _ = analysis_store.fetch_files(db, analysis.id, limit=5000)
        selected_paths, skipped_count, truncated = _select_python_files(
            file_rows, max_files=settings.quality_max_files
        )

        # 2. Fetch raw source strings & SHA-256 hashes via fixed GitHub host
        raw_contents, raw_hashes = github_service.fetch_raw_files_with_hashes(
            repository.owner,
            repository.name,
            analysis.default_branch or "main",
            selected_paths,
        )

        # 3. Load previous completed run's metrics & findings for incremental cache reuse
        cached_metrics_by_path: dict[str, RepositoryQualityFileMetric] = {}
        cached_findings_by_path: dict[str, list[RepositoryQualityFinding]] = {}
        if not force and previous_run is not None:
            prev_metrics, _ = quality_store.list_file_metrics(
                db, repository_id, run_id=previous_run.id, limit=5000
            )
            cached_metrics_by_path = {m.file_path: m for m in prev_metrics}
            prev_findings, _ = quality_store.list_quality_findings(
                db, repository_id, run_id=previous_run.id, limit=10000
            )
            for pf in prev_findings:
                if pf.file_path:
                    cached_findings_by_path.setdefault(pf.file_path, []).append(pf)

        final_metrics: list[RepositoryQualityFileMetric] = []
        final_findings: list[RepositoryQualityFinding] = []
        files_to_analyze: dict[str, str] = {}
        hashes_to_analyze: dict[str, str] = {}

        reused_count = 0
        failed_count = 0
        warnings: list[str] = []

        for path in selected_paths:
            content = raw_contents.get(path)
            content_hash = raw_hashes.get(path)
            if content is None or not content_hash:
                skipped_count += 1
                continue

            cached_metric = cached_metrics_by_path.get(path)
            if can_reuse_cached_metric(
                cached_metric,
                content_sha256=content_hash,
                radon_version=radon_version,
                ruff_version=ruff_version,
            ):
                assert cached_metric is not None
                reused_count += 1
                final_metrics.append(
                    clone_file_metric_for_run(
                        cached_metric,
                        repository_id=repository_id,
                        run_id=run.id,
                    )
                )
                final_findings.extend(
                    clone_findings_for_run(
                        cached_findings_by_path.get(path, []),
                        repository_id=repository_id,
                        run_id=run.id,
                    )
                )
            else:
                files_to_analyze[path] = content
                hashes_to_analyze[path] = content_hash

        # 4. Run Radon (in-memory) and Ruff (isolated temp dir) on cache-miss files
        reanalyzed_count = len(files_to_analyze)
        radon_results = {}
        for path, source in files_to_analyze.items():
            res = registry.radon.analyze_source(
                repository_id=repository_id,
                run_id=run.id,
                file_path=path,
                source=source,
                content_sha256=hashes_to_analyze[path],
            )
            radon_results[path] = res
            if res.error:
                warnings.append(res.error)

        ruff_results, ruff_global_error = registry.ruff.analyze_files(
            repository_id=repository_id,
            run_id=run.id,
            files=files_to_analyze,
            hashes=hashes_to_analyze,
        )
        if ruff_global_error:
            warnings.append(ruff_global_error)

        for path in files_to_analyze:
            rd = radon_results.get(path)
            rf = ruff_results.get(path)
            if (rd and rd.error) or (rf and rf.error):
                failed_count += 1
            final_metrics.append(
                build_file_metric(
                    repository_id=repository_id,
                    run_id=run.id,
                    file_path=path,
                    content_sha256=hashes_to_analyze[path],
                    radon_result=rd,
                    ruff_result=rf,
                )
            )
            if rd:
                final_findings.extend(rd.findings)
            if rf:
                final_findings.extend(rf.findings)

        # 5. Persist metrics and deduplicated findings
        deduped_findings = deduplicate_findings(final_findings)
        quality_store.save_file_metrics(db, repository_id, run.id, final_metrics)
        quality_store.save_quality_findings(db, repository_id, run.id, deduped_findings)

        is_partial = truncated or failed_count > 0 or bool(ruff_global_error)
        final_status = "completed_with_warnings" if is_partial else "completed"
        error_code = None
        error_message = None
        if is_partial:
            error_code = "QUALITY_ANALYSIS_PARTIAL"
            error_message = sanitize_error_message(
                warnings[0]
                if warnings
                else f"Quality scan capped at {settings.quality_max_files} Python files."
            )

        completed = quality_store.complete_quality_run(
            db,
            repository_id,
            run.id,
            status=final_status,
            completed_at=_utc_now(),
            partial=is_partial,
            error_code=error_code,
            error_message=error_message,
            reused_files_count=reused_count,
            reanalyzed_files_count=reanalyzed_count,
            skipped_files_count=skipped_count,
            failed_files_count=failed_count,
            analyzer_versions=analyzer_versions,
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
    registry = get_analyzer_registry()
    versions = registry.get_versions()
    analyzers_count = len(registry.names())

    latest = quality_store.fetch_latest_quality_run(db, repository_id)
    if latest is None:
        return QualityStatusResponse(
            repository_id=repository_id,
            has_runs=False,
            latest_run=None,
            analyzers_registered=analyzers_count,
            analyzer_versions=versions,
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
        analyzer_versions=latest.analyzer_versions or versions,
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


def get_quality_file_metrics(
    db: Session,
    repository_id: UUID,
    *,
    run_id: UUID | None = None,
    file_path: str | None = None,
    sort_by: str = "file_path",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[RepositoryQualityFileMetric], int]:
    """Return paginated per-file metrics (defaults to latest run when run_id omitted)."""
    _require_repository(db, repository_id)
    target_run_id = run_id
    if target_run_id is not None:
        if quality_store.fetch_quality_run_by_id(db, repository_id, target_run_id) is None:
            raise NotFoundError("Quality analysis run not found.")
    else:
        latest = quality_store.fetch_latest_quality_run(db, repository_id)
        if latest is None:
            return [], 0
        target_run_id = latest.id

    return quality_store.list_file_metrics(
        db,
        repository_id,
        run_id=target_run_id,
        file_path=file_path,
        sort_by=sort_by,
        limit=limit,
        offset=offset,
    )
