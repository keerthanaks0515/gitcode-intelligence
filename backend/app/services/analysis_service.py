"""Orchestration service for Phase 2 repository intelligence analysis."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import (
    AppError,
    ConflictError,
    NotFoundError,
    WritesDisabledError,
)
from app.data import analysis_store, repository_store
from app.models.analysis import (
    RepositoryAnalysis,
    RepositoryDependency,
    RepositoryFile,
    RepositoryInsight,
    RepositoryLanguage,
    RepositoryTechnology,
)
from app.schemas.analysis import AnalysisStatusResponse
from app.services import github_service
from app.services.analysis.dependency_analyzer import (
    SUPPORTED_MANIFEST_BASENAMES,
    analyze_dependencies,
)
from app.services.analysis.file_analyzer import analyze_file_tree
from app.services.analysis.language_analyzer import analyze_languages
from app.services.analysis.readme_analyzer import analyze_readme
from app.services.analysis.report_builder import build_architecture_summary
from app.services.analysis.source_analyzer import (
    SUPPORTED_SOURCE_EXTENSIONS,
    analyze_source_files,
)
from app.services.analysis.technology_detector import detect_technologies

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _select_files_for_raw_fetch(
    nodes,
    *,
    max_inspected_files: int,
) -> tuple[list[str], list[str]]:
    """Select manifests/configs and prioritized source files within configured limits."""
    manifest_paths: list[str] = []
    important_sources: list[str] = []
    other_sources: list[str] = []

    for node in nodes:
        if node.node_type != "blob":
            continue
        lower_name = node.name.lower()
        ext = (node.extension or "").lower()

        if (
            lower_name in SUPPORTED_MANIFEST_BASENAMES
            or lower_name in {"docker-compose.yml", "docker-compose.yaml"}
        ):
            manifest_paths.append(node.path)
        elif ext in SUPPORTED_SOURCE_EXTENSIONS:
            if node.is_important:
                important_sources.append(node.path)
            else:
                other_sources.append(node.path)

    source_paths = (important_sources + other_sources)[:max_inspected_files]
    return manifest_paths, source_paths


def run_repository_analysis(
    db: Session,
    repository_id: UUID,
    *,
    force: bool = False,
) -> RepositoryAnalysis:
    """Run or reuse a repository intelligence analysis and persist all results in PostgreSQL."""
    settings = get_settings()
    if not settings.writes_enabled:
        raise WritesDisabledError("Repository analysis is currently disabled.")

    repository = repository_store.fetch_repository_by_id(db, repository_id)
    if repository is None:
        raise NotFoundError("Repository not found.")

    existing = analysis_store.fetch_latest_analysis(db, repository_id)
    if existing is not None:
        if existing.status in {"pending", "running"}:
            raise ConflictError(
                "An analysis is already in progress for this repository.",
                code="ANALYSIS_IN_PROGRESS",
            )
        if not force and existing.status in {"completed", "partially_completed"}:
            return existing
        analysis_store.delete_analyses_for_repository(db, repository_id)

    analysis = RepositoryAnalysis(
        repository_id=repository_id,
        status="running",
        started_at=_utc_now(),
        topics=[],
        limitations=[],
    )
    analysis = analysis_store.create_analysis(db, analysis)

    try:
        snapshot = github_service.fetch_repository_snapshot(repository.url)

        file_result = analyze_file_tree(
            snapshot.tree_entries,
            tree_truncated=snapshot.tree_truncated,
            max_files=settings.analysis_max_files,
            max_file_bytes=settings.analysis_max_file_bytes,
        )

        all_file_paths = [n.path for n in file_result.nodes if n.node_type == "blob"]
        manifest_paths, source_paths = _select_files_for_raw_fetch(
            file_result.nodes,
            max_inspected_files=settings.analysis_max_inspected_files,
        )
        paths_to_fetch = list(dict.fromkeys(manifest_paths + source_paths))
        raw_contents = github_service.fetch_raw_file_contents(
            snapshot.owner,
            snapshot.name,
            snapshot.default_branch,
            paths_to_fetch,
        )

        dep_result = analyze_dependencies(raw_contents, all_file_paths)
        languages = analyze_languages(snapshot.languages, file_result.nodes)
        technologies = detect_technologies(
            all_file_paths=all_file_paths,
            file_contents=raw_contents,
            dependencies=dep_result.dependencies,
        )
        readme_summary = analyze_readme(snapshot.readme_text)

        source_only_contents = {
            p: raw_contents[p] for p in source_paths if p in raw_contents
        }
        insights = analyze_source_files(source_only_contents)

        total_source_candidates = sum(
            1
            for n in file_result.nodes
            if n.node_type == "blob" and (n.extension or "").lower() in SUPPORTED_SOURCE_EXTENSIONS
        )
        limitations = list(file_result.limitations) + list(dep_result.warnings)
        is_partial = file_result.is_partial
        if total_source_candidates > settings.analysis_max_inspected_files:
            limitations.append(
                f"Source-code structural inspection was capped at {settings.analysis_max_inspected_files} "
                f"out of {total_source_candidates} supported source files."
            )

        architecture_summary = build_architecture_summary(
            owner=snapshot.owner,
            name=snapshot.name,
            description=snapshot.description,
            default_branch=snapshot.default_branch,
            file_result=file_result,
            languages=languages,
            technologies=technologies,
            dependencies=dep_result.dependencies,
            readme_summary=readme_summary,
            insights=insights,
            limitations=limitations,
        )

        analysis.status = "partially_completed" if is_partial else "completed"
        analysis.error_message = None
        analysis.visibility = snapshot.visibility
        analysis.description = snapshot.description
        analysis.primary_language = snapshot.primary_language
        analysis.default_branch = snapshot.default_branch
        analysis.stars = snapshot.stars
        analysis.forks = snapshot.forks
        analysis.watchers = snapshot.watchers
        analysis.open_issues_count = snapshot.open_issues_count
        analysis.size_kb = snapshot.size_kb
        analysis.license_name = snapshot.license_name
        analysis.topics = snapshot.topics
        analysis.repo_created_at = snapshot.repo_created_at
        analysis.repo_updated_at = snapshot.repo_updated_at
        analysis.total_files = file_result.total_files
        analysis.total_folders = file_result.total_folders
        analysis.truncated_tree = file_result.truncated_tree
        analysis.is_partial = is_partial
        analysis.limitations = limitations
        analysis.readme_summary = readme_summary
        analysis.architecture_summary = architecture_summary
        analysis.completed_at = _utc_now()

        file_rows = [
            RepositoryFile(
                analysis_id=analysis.id,
                path=n.path,
                name=n.name,
                node_type=n.node_type,
                extension=n.extension,
                size_bytes=n.size_bytes,
                category=n.category,
                is_important=n.is_important,
                skipped_reason=n.skipped_reason,
            )
            for n in file_result.nodes
        ]
        lang_rows = [
            RepositoryLanguage(
                analysis_id=analysis.id,
                name=lang.name,
                bytes_count=lang.bytes_count,
                percentage=lang.percentage,
                file_count=lang.file_count,
            )
            for lang in languages
        ]
        tech_rows = [
            RepositoryTechnology(
                analysis_id=analysis.id,
                name=tech.name,
                category=tech.category,
                evidence_file=tech.evidence_file,
                detection_method=tech.detection_method,
                confidence=tech.confidence,
            )
            for tech in technologies
        ]
        dep_rows = [
            RepositoryDependency(
                analysis_id=analysis.id,
                name=dep.name,
                version_requirement=dep.version_requirement,
                scope=dep.scope,
                ecosystem=dep.ecosystem,
                source_manifest=dep.source_manifest,
            )
            for dep in dep_result.dependencies
        ]
        insight_rows = [
            RepositoryInsight(
                analysis_id=analysis.id,
                file_path=ins.file_path,
                language=ins.language,
                imports=ins.imports,
                classes=ins.classes,
                functions=ins.functions,
                methods=ins.methods,
                entry_points=ins.entry_points,
                constructs=ins.constructs,
                relationships=ins.relationships,
            )
            for ins in insights
        ]

        return analysis_store.save_analysis_results(
            db,
            analysis,
            files=file_rows,
            languages=lang_rows,
            technologies=tech_rows,
            dependencies=dep_rows,
            insights=insight_rows,
        )
    except AppError as exc:
        analysis_store.mark_analysis_failed(
            db,
            analysis,
            error_message=exc.message,
            completed_at=_utc_now(),
        )
        raise
    except Exception as exc:
        logger.error("Unexpected failure during repository analysis: %s", exc.__class__.__name__)
        analysis_store.mark_analysis_failed(
            db,
            analysis,
            error_message="Analysis failed due to an unexpected internal error.",
            completed_at=_utc_now(),
        )
        raise


def _require_latest_analysis(db: Session, repository_id: UUID) -> RepositoryAnalysis:
    repository = repository_store.fetch_repository_by_id(db, repository_id)
    if repository is None:
        raise NotFoundError("Repository not found.")
    analysis = analysis_store.fetch_latest_analysis(db, repository_id)
    if analysis is None:
        raise NotFoundError("No analysis found for this repository.")
    return analysis


def get_analysis_status(db: Session, repository_id: UUID) -> AnalysisStatusResponse:
    repository = repository_store.fetch_repository_by_id(db, repository_id)
    if repository is None:
        raise NotFoundError("Repository not found.")
    analysis = analysis_store.fetch_latest_analysis(db, repository_id)
    if analysis is None:
        return AnalysisStatusResponse(
            analysis_id=None,
            repository_id=repository_id,
            status="not_started",
            is_partial=False,
        )
    return AnalysisStatusResponse(
        analysis_id=analysis.id,
        repository_id=repository_id,
        status=analysis.status,  # type: ignore[arg-type]
        is_partial=analysis.is_partial,
        error_message=analysis.error_message,
        started_at=analysis.started_at,
        completed_at=analysis.completed_at,
    )


def get_latest_analysis(db: Session, repository_id: UUID) -> RepositoryAnalysis:
    return _require_latest_analysis(db, repository_id)


def get_analysis_files(
    db: Session,
    repository_id: UUID,
    *,
    category: str | None = None,
    extension: str | None = None,
    limit: int = 200,
    offset: int = 0,
):
    analysis = _require_latest_analysis(db, repository_id)
    return analysis_store.fetch_files(
        db,
        analysis.id,
        category=category,
        extension=extension,
        limit=limit,
        offset=offset,
    )


def get_analysis_languages(db: Session, repository_id: UUID):
    analysis = _require_latest_analysis(db, repository_id)
    return analysis_store.fetch_languages(db, analysis.id)


def get_analysis_technologies(db: Session, repository_id: UUID):
    analysis = _require_latest_analysis(db, repository_id)
    return analysis_store.fetch_technologies(db, analysis.id)


def get_analysis_dependencies(
    db: Session,
    repository_id: UUID,
    *,
    search: str | None = None,
    ecosystem: str | None = None,
    limit: int = 200,
    offset: int = 0,
):
    analysis = _require_latest_analysis(db, repository_id)
    return analysis_store.fetch_dependencies(
        db,
        analysis.id,
        search=search,
        ecosystem=ecosystem,
        limit=limit,
        offset=offset,
    )


def get_analysis_insights(
    db: Session,
    repository_id: UUID,
    *,
    limit: int = 100,
    offset: int = 0,
):
    analysis = _require_latest_analysis(db, repository_id)
    return analysis_store.fetch_insights(db, analysis.id, limit=limit, offset=offset)
