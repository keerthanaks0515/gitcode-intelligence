"""Phase 3 incremental repository intelligence orchestration service."""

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
from app.data import analysis_store, incremental_store, repository_store
from app.models.analysis import (
    RepositoryAnalysis,
    RepositoryDependency,
    RepositoryFile,
    RepositoryInsight,
    RepositoryLanguage,
    RepositoryTechnology,
)
from app.models.incremental import (
    DependencyRelationship,
    FileAnalysisResult,
    FileChange,
    IncrementalAnalysisRun,
    RepositorySnapshot,
    SnapshotFile,
)
from app.services import github_service
from app.services.analysis.dependency_analyzer import (
    ParsedDependency,
    SUPPORTED_MANIFEST_BASENAMES,
    analyze_dependencies,
)
from app.services.analysis.file_analyzer import analyze_file_tree
from app.services.analysis.language_analyzer import analyze_languages
from app.services.analysis.readme_analyzer import analyze_readme
from app.services.analysis.report_builder import build_architecture_summary
from app.services.analysis.source_analyzer import (
    SUPPORTED_SOURCE_EXTENSIONS,
    SourceFileInsight,
    analyze_source_files,
)
from app.services.analysis.technology_detector import (
    DetectedTechnology,
    detect_technologies,
)
from app.services.incremental.change_detector import detect_file_changes
from app.services.incremental.dependency_impact import (
    build_dependency_relationships,
    compute_affected_components,
    is_manifest_file,
)
from app.services.incremental.snapshot_service import (
    ANALYSIS_VERSION,
    SnapshotFileRecord,
    build_snapshot_file_records,
)

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _select_candidate_paths(
    nodes,
    *,
    max_inspected_files: int,
) -> tuple[list[str], list[str]]:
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


def run_incremental_analysis(
    db: Session,
    repository_id: UUID,
) -> IncrementalAnalysisRun:
    """Execute incremental snapshot comparison and selective re-analysis in a safe transaction."""
    settings = get_settings()
    if not settings.writes_enabled:
        raise WritesDisabledError("Incremental repository analysis is currently disabled.")

    repository = repository_store.fetch_repository_by_id(db, repository_id)
    if repository is None:
        raise NotFoundError("Repository not found.")

    if incremental_store.fetch_active_incremental_run(db, repository_id) is not None:
        raise ConflictError(
            "An incremental analysis is already in progress for this repository.",
            code="ANALYSIS_IN_PROGRESS",
        )

    previous_snapshot = incremental_store.fetch_latest_completed_snapshot(db, repository_id)
    run = IncrementalAnalysisRun(
        repository_id=repository_id,
        previous_snapshot_id=previous_snapshot.id if previous_snapshot else None,
        status="running",
        started_at=_utc_now(),
    )
    run = incremental_store.create_run_record(db, run)
    new_snapshot: RepositorySnapshot | None = None

    try:
        # 1. Fetch latest GitHub snapshot (metadata, commit SHA, tree, languages, README)
        snapshot_data = github_service.fetch_repository_snapshot(repository.url)
        file_result = analyze_file_tree(
            snapshot_data.tree_entries,
            tree_truncated=snapshot_data.tree_truncated,
            max_files=settings.analysis_max_files,
            max_file_bytes=settings.analysis_max_file_bytes,
        )

        # 2. Fetch raw contents & SHA-256 hashes for manifests and capped source files
        all_file_paths = [n.path for n in file_result.nodes if n.node_type == "blob"]
        manifest_paths, source_paths = _select_candidate_paths(
            file_result.nodes,
            max_inspected_files=settings.analysis_max_inspected_files,
        )
        paths_to_fetch = list(dict.fromkeys(manifest_paths + source_paths))
        raw_contents, raw_hashes = github_service.fetch_raw_files_with_hashes(
            snapshot_data.owner,
            snapshot_data.name,
            snapshot_data.default_branch,
            paths_to_fetch,
        )

        # 3. Build current snapshot records and compare with previous snapshot
        current_records = build_snapshot_file_records(
            file_result.nodes,
            snapshot_data.tree_entries,
            raw_hashes,
            snapshot_data.commit_sha,
        )
        current_map = {r.file_path: r for r in current_records}

        previous_map: dict[str, SnapshotFileRecord] = {}
        if previous_snapshot is not None:
            for prev_row in incremental_store.fetch_snapshot_files(db, previous_snapshot.id):
                previous_map[prev_row.file_path] = SnapshotFileRecord(
                    file_path=prev_row.file_path,
                    file_extension=prev_row.file_extension,
                    file_category=prev_row.file_category,
                    file_size=prev_row.file_size,
                    content_sha256=prev_row.content_sha256,
                    last_commit_sha=prev_row.last_commit_sha,
                    is_binary=prev_row.is_binary,
                    skipped_reason=prev_row.skipped_reason,
                )

        diff = detect_file_changes(previous_map, current_map)

        # 4. Create new snapshot record
        new_snapshot = RepositorySnapshot(
            repository_id=repository_id,
            commit_sha=snapshot_data.commit_sha,
            branch_name=snapshot_data.default_branch,
            file_count=file_result.total_files,
            status="running",
            analysis_version=ANALYSIS_VERSION,
            is_partial=file_result.is_partial,
            truncated_tree=file_result.truncated_tree,
        )
        db.add(new_snapshot)
        db.flush()

        snapshot_file_rows = [
            SnapshotFile(
                snapshot_id=new_snapshot.id,
                file_path=r.file_path,
                file_extension=r.file_extension,
                file_category=r.file_category,
                file_size=r.file_size,
                content_sha256=r.content_sha256,
                last_commit_sha=r.last_commit_sha,
                is_binary=r.is_binary,
                skipped_reason=r.skipped_reason,
            )
            for r in current_records
        ]
        db.add_all(snapshot_file_rows)

        # 5. Incremental source-file analysis: reuse UNCHANGED, analyze ADDED/MODIFIED, remove DELETED
        cached_results = incremental_store.fetch_cached_file_results(db, repository_id)
        deleted_paths = [c.file_path for c in diff.changes if c.change_type == "DELETED"]
        incremental_store.delete_cached_file_results(db, repository_id, deleted_paths)

        changed_source_paths: list[str] = []
        reused_insights: list[SourceFileInsight] = []
        reused_count = 0
        reanalyzed_count = 0

        changed_type_by_path = {c.file_path: c.change_type for c in diff.changes}

        for src_path in source_paths:
            change_type = changed_type_by_path.get(src_path, "ADDED")
            cached = cached_results.get(src_path)
            current_hash = current_map[src_path].content_sha256 if src_path in current_map else None

            if (
                change_type == "UNCHANGED"
                and cached is not None
                and current_hash is not None
                and cached.content_sha256 == current_hash
            ):
                reused_count += 1
                cached.snapshot_id = new_snapshot.id
                reused_insights.append(
                    SourceFileInsight(
                        file_path=cached.file_path,
                        language=cached.language,
                        imports=list(cached.imports),
                        classes=list(cached.classes),
                        functions=list(cached.functions),
                        methods=list(cached.methods),
                        entry_points=list(cached.entry_points),
                        constructs=list(cached.constructs),
                        relationships=list(cached.relationships),
                    )
                )
            elif src_path in raw_contents:
                changed_source_paths.append(src_path)

        newly_analyzed_insights = analyze_source_files(
            {p: raw_contents[p] for p in changed_source_paths}
        )
        reanalyzed_count = len(newly_analyzed_insights)

        for ins in newly_analyzed_insights:
            file_hash = current_map[ins.file_path].content_sha256
            existing_cache = cached_results.get(ins.file_path)
            if existing_cache is not None:
                existing_cache.snapshot_id = new_snapshot.id
                existing_cache.content_sha256 = file_hash
                existing_cache.language = ins.language
                existing_cache.imports = ins.imports
                existing_cache.classes = ins.classes
                existing_cache.functions = ins.functions
                existing_cache.methods = ins.methods
                existing_cache.entry_points = ins.entry_points
                existing_cache.constructs = ins.constructs
                existing_cache.relationships = ins.relationships
            else:
                db.add(
                    FileAnalysisResult(
                        repository_id=repository_id,
                        snapshot_id=new_snapshot.id,
                        file_path=ins.file_path,
                        content_sha256=file_hash,
                        language=ins.language,
                        imports=ins.imports,
                        classes=ins.classes,
                        functions=ins.functions,
                        methods=ins.methods,
                        entry_points=ins.entry_points,
                        constructs=ins.constructs,
                        relationships=ins.relationships,
                    )
                )

        all_insights = sorted(
            reused_insights + newly_analyzed_insights,
            key=lambda item: item.file_path,
        )
        insights_by_path = {ins.file_path: ins for ins in all_insights}

        # 6. Dependency & technology impact: reuse previous if no manifests changed and prior analysis exists
        manifests_changed = previous_snapshot is None or any(
            c.change_type != "UNCHANGED" and is_manifest_file(c.file_path)
            for c in diff.changes
        )

        prior_analysis = analysis_store.fetch_latest_analysis(db, repository_id)
        limitations = list(file_result.limitations)

        if (
            not manifests_changed
            and prior_analysis is not None
            and prior_analysis.status in {"completed", "partially_completed"}
        ):
            dependencies = [
                ParsedDependency(
                    name=d.name,
                    version_requirement=d.version_requirement,
                    scope=d.scope,
                    ecosystem=d.ecosystem,
                    source_manifest=d.source_manifest,
                )
                for d in analysis_store.fetch_dependencies(db, prior_analysis.id, limit=1000)[0]
            ]
            technologies = [
                DetectedTechnology(
                    name=t.name,
                    category=t.category,
                    evidence_file=t.evidence_file,
                    detection_method=t.detection_method,
                    confidence=t.confidence,
                )
                for t in analysis_store.fetch_technologies(db, prior_analysis.id)
            ]
        else:
            dep_res = analyze_dependencies(raw_contents, all_file_paths)
            dependencies = dep_res.dependencies
            limitations.extend(dep_res.warnings)
            technologies = detect_technologies(
                all_file_paths=all_file_paths,
                file_contents=raw_contents,
                dependencies=dependencies,
            )

        # 7. Recompute repository-wide language stats, README summary, and architecture summary
        languages = analyze_languages(snapshot_data.languages, file_result.nodes)
        readme_summary = analyze_readme(snapshot_data.readme_text)
        total_source_candidates = sum(
            1
            for n in file_result.nodes
            if n.node_type == "blob" and (n.extension or "").lower() in SUPPORTED_SOURCE_EXTENSIONS
        )
        if total_source_candidates > settings.analysis_max_inspected_files:
            limitations.append(
                f"Source-code structural inspection was capped at {settings.analysis_max_inspected_files} "
                f"out of {total_source_candidates} supported source files."
            )
        if file_result.is_partial:
            limitations.append(
                "Snapshot comparison is partial because GitHub tree or configured file limits were reached."
            )

        architecture_summary = build_architecture_summary(
            owner=snapshot_data.owner,
            name=snapshot_data.name,
            description=snapshot_data.description,
            default_branch=snapshot_data.default_branch,
            file_result=file_result,
            languages=languages,
            technologies=technologies,
            dependencies=dependencies,
            readme_summary=readme_summary,
            insights=all_insights,
            limitations=limitations,
        )

        # 8. Persist FileChange & DependencyRelationship records
        for c in diff.changes:
            db.add(
                FileChange(
                    run_id=run.id,
                    repository_id=repository_id,
                    file_path=c.file_path,
                    previous_path=c.previous_path,
                    change_type=c.change_type,
                    is_renamed=c.is_renamed,
                    old_sha256=c.old_sha256,
                    new_sha256=c.new_sha256,
                    affected_components=compute_affected_components(c, insights_by_path),
                )
            )

        rel_records = build_dependency_relationships(
            insights=all_insights,
            dependencies=dependencies,
            technologies=technologies,
        )
        for rel in rel_records:
            db.add(
                DependencyRelationship(
                    repository_id=repository_id,
                    run_id=run.id,
                    source_file=rel.source_file,
                    target_module=rel.target_module,
                    relationship_type=rel.relationship_type,
                    evidence_strength=rel.evidence_strength,
                    source_manifest=rel.source_manifest,
                    detected_technology=rel.detected_technology,
                )
            )

        # 9. Update latest Phase 2 RepositoryAnalysis so Phase 2 UI/API reflects the new state
        analysis_store.delete_analyses_for_repository(db, repository_id)
        updated_analysis = RepositoryAnalysis(
            repository_id=repository_id,
            status="partially_completed" if file_result.is_partial else "completed",
            visibility=snapshot_data.visibility,
            description=snapshot_data.description,
            primary_language=snapshot_data.primary_language,
            default_branch=snapshot_data.default_branch,
            stars=snapshot_data.stars,
            forks=snapshot_data.forks,
            watchers=snapshot_data.watchers,
            open_issues_count=snapshot_data.open_issues_count,
            size_kb=snapshot_data.size_kb,
            license_name=snapshot_data.license_name,
            topics=snapshot_data.topics,
            repo_created_at=snapshot_data.repo_created_at,
            repo_updated_at=snapshot_data.repo_updated_at,
            total_files=file_result.total_files,
            total_folders=file_result.total_folders,
            truncated_tree=file_result.truncated_tree,
            is_partial=file_result.is_partial,
            limitations=limitations,
            readme_summary=readme_summary,
            architecture_summary=architecture_summary,
            started_at=run.started_at,
            completed_at=_utc_now(),
        )
        db.add(updated_analysis)
        db.flush()

        db.add_all(
            [
                RepositoryFile(
                    analysis_id=updated_analysis.id,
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
        )
        db.add_all(
            [
                RepositoryLanguage(
                    analysis_id=updated_analysis.id,
                    name=lang.name,
                    bytes_count=lang.bytes_count,
                    percentage=lang.percentage,
                    file_count=lang.file_count,
                )
                for lang in languages
            ]
        )
        db.add_all(
            [
                RepositoryTechnology(
                    analysis_id=updated_analysis.id,
                    name=tech.name,
                    category=tech.category,
                    evidence_file=tech.evidence_file,
                    detection_method=tech.detection_method,
                    confidence=tech.confidence,
                )
                for tech in technologies
            ]
        )
        db.add_all(
            [
                RepositoryDependency(
                    analysis_id=updated_analysis.id,
                    name=dep.name,
                    version_requirement=dep.version_requirement,
                    scope=dep.scope,
                    ecosystem=dep.ecosystem,
                    source_manifest=dep.source_manifest,
                )
                for dep in dependencies
            ]
        )
        db.add_all(
            [
                RepositoryInsight(
                    analysis_id=updated_analysis.id,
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
                for ins in all_insights
            ]
        )

        # 10. Finalize snapshot & run atomically
        final_status = "partially_completed" if file_result.is_partial else "completed"
        new_snapshot.status = final_status
        run.snapshot_id = new_snapshot.id
        run.status = final_status
        run.added_count = diff.added_count
        run.modified_count = diff.modified_count
        run.deleted_count = diff.deleted_count
        run.unchanged_count = diff.unchanged_count
        run.renamed_count = diff.renamed_count
        run.reused_files_count = reused_count
        run.reanalyzed_files_count = reanalyzed_count
        run.manifests_changed = manifests_changed
        run.is_partial = file_result.is_partial
        run.completed_at = _utc_now()

        db.commit()
        db.refresh(run)
        return run

    except AppError as exc:
        db.rollback()
        incremental_store.mark_run_failed(
            db,
            run,
            snapshot=new_snapshot,
            error_message=exc.message,
            completed_at=_utc_now(),
        )
        raise
    except Exception as exc:
        db.rollback()
        logger.error("Unexpected incremental analysis failure: %s", exc.__class__.__name__)
        incremental_store.mark_run_failed(
            db,
            run,
            snapshot=new_snapshot,
            error_message="Incremental analysis failed due to an unexpected internal error.",
            completed_at=_utc_now(),
        )
        raise
