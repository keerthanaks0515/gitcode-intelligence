"""Orchestration service for Phase 5 code intelligence graph and incremental updates."""

from __future__ import annotations

import logging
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
from app.data import analysis_store, graph_store, incremental_store, repository_store
from app.models.graph import (
    RepositoryGraphAnalysisRun,
    RepositoryGraphEdge,
    RepositoryGraphNode,
    RepositorySymbol,
)
from app.services import github_service
from app.services.graph.graph_builder import build_repository_graph
from app.services.graph.impact_analyzer import ImpactAnalysisResult, analyze_change_impact
from app.services.graph.symbol_extractor import (
    ExtractedSymbol,
    FileExtractionResult,
    SUPPORTED_GRAPH_EXTENSIONS,
    extract_file_symbols,
)

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _select_graph_source_paths(
    files,
    *,
    max_files: int,
) -> tuple[list[str], list[str], bool]:
    """Return (all_file_paths, selected_source_paths, is_partial)."""
    all_paths: list[str] = []
    important_sources: list[str] = []
    other_sources: list[str] = []

    for f in files:
        if f.node_type != "blob" or f.skipped_reason:
            continue
        all_paths.append(f.path)
        ext = (f.extension or "").lower()
        if ext in SUPPORTED_GRAPH_EXTENSIONS:
            if f.is_important:
                important_sources.append(f.path)
            else:
                other_sources.append(f.path)

    candidates = important_sources + other_sources
    is_partial = len(candidates) > max_files
    return all_paths, candidates[:max_files], is_partial


def analyze_repository_graph(
    db: Session,
    repository_id: UUID,
    *,
    force: bool = False,
) -> RepositoryGraphAnalysisRun:
    """Build or incrementally update the repository dependency graph and symbol index."""
    settings = get_settings()
    if not settings.writes_enabled:
        raise WritesDisabledError("Code intelligence graph analysis is currently disabled.")

    repository = repository_store.fetch_repository_by_id(db, repository_id)
    if repository is None:
        raise NotFoundError("Repository not found.")

    analysis = analysis_store.fetch_latest_analysis(db, repository_id)
    if analysis is None or analysis.status not in {"completed", "partially_completed"}:
        raise ValidationError(
            "Run repository analysis before building the code intelligence graph."
        )

    latest_snapshot = incremental_store.fetch_latest_completed_snapshot(db, repository_id)
    snapshot_id = latest_snapshot.id if latest_snapshot else None

    started_at = _utc_now()
    try:
        # 1. Load repository file tree and select supported source files
        file_rows, _ = analysis_store.fetch_files(db, analysis.id, limit=5000)
        all_file_paths, selected_source_paths, is_partial = _select_graph_source_paths(
            file_rows,
            max_files=settings.graph_max_files,
        )

        # 2. Fetch raw source contents & SHA-256 hashes from fixed GitHub raw host
        raw_contents, raw_hashes = github_service.fetch_raw_files_with_hashes(
            repository.owner,
            repository.name,
            analysis.default_branch,
            selected_source_paths,
        )

        # 3. Load existing persisted symbols for incremental hash-based reuse
        existing_symbols_rows, _ = graph_store.fetch_symbols(
            db, repository_id, limit=10000
        )
        existing_by_file: dict[str, list[RepositorySymbol]] = {}
        for row in existing_symbols_rows:
            existing_by_file.setdefault(row.file_path, []).append(row)

        extractions: list[FileExtractionResult] = []
        symbol_models: list[RepositorySymbol] = []
        reused_files_count = 0
        reanalyzed_files_count = 0

        for path in selected_source_paths:
            content = raw_contents.get(path)
            content_hash = raw_hashes.get(path, "")
            if content is None:
                continue

            cached_rows = existing_by_file.get(path)
            can_reuse = (
                not force
                and bool(cached_rows)
                and bool(content_hash)
                and all(r.content_sha256 == content_hash for r in cached_rows)
            )

            extracted = extract_file_symbols(path, content)
            if extracted is None:
                continue

            if can_reuse and cached_rows is not None:
                reused_files_count += 1
                reused_syms = [
                    ExtractedSymbol(
                        file_path=r.file_path,
                        name=r.name,
                        qualified_name=r.qualified_name,
                        symbol_type=r.symbol_type,
                        language=r.language,
                        line_start=r.line_start,
                        line_end=r.line_end,
                        parent_symbol=r.parent_symbol,
                        metadata=dict(r.metadata_json or {}),
                    )
                    for r in cached_rows
                ]
                extractions.append(
                    FileExtractionResult(
                        file_path=path,
                        language=extracted.language,
                        symbols=reused_syms,
                        relations=extracted.relations,
                        parse_error=extracted.parse_error,
                    )
                )
                for sym in reused_syms:
                    symbol_models.append(
                        RepositorySymbol(
                            repository_id=repository_id,
                            file_path=sym.file_path,
                            name=sym.name,
                            qualified_name=sym.qualified_name,
                            symbol_type=sym.symbol_type,
                            language=sym.language,
                            line_start=sym.line_start,
                            line_end=sym.line_end,
                            parent_symbol=sym.parent_symbol,
                            content_sha256=content_hash,
                            metadata_json=sym.metadata,
                        )
                    )
            else:
                reanalyzed_files_count += 1
                extractions.append(extracted)
                for sym in extracted.symbols:
                    symbol_models.append(
                        RepositorySymbol(
                            repository_id=repository_id,
                            file_path=sym.file_path,
                            name=sym.name,
                            qualified_name=sym.qualified_name,
                            symbol_type=sym.symbol_type,
                            language=sym.language,
                            line_start=sym.line_start,
                            line_end=sym.line_end,
                            parent_symbol=sym.parent_symbol,
                            content_sha256=content_hash,
                            metadata_json=sym.metadata,
                        )
                    )

        # 4. External dependencies from Phase 2 analysis
        dep_rows, _ = analysis_store.fetch_dependencies(db, analysis.id, limit=500)
        external_deps = [
            (d.name, d.ecosystem, d.source_manifest)
            for d in dep_rows
        ]

        # 5. Build NetworkX dependency graph (deduplicated nodes & edges)
        built = build_repository_graph(
            repository_id=repository_id,
            repo_label=f"{repository.owner}/{repository.name}",
            file_paths=all_file_paths,
            extractions=extractions,
            file_hashes=raw_hashes,
            external_dependencies=external_deps,
            max_nodes=settings.graph_max_nodes,
            max_edges=settings.graph_max_edges,
        )

        final_partial = is_partial or built.is_partial
        node_models = [
            RepositoryGraphNode(
                repository_id=repository_id,
                snapshot_id=snapshot_id,
                node_key=n.node_key,
                node_type=n.node_type,
                label=n.label,
                qualified_name=n.qualified_name,
                file_path=n.file_path,
                line_start=n.line_start,
                line_end=n.line_end,
                language=n.language,
                content_sha256=n.content_sha256,
                metadata_json=n.metadata_json,
            )
            for n in built.nodes
        ]
        edge_models = [
            RepositoryGraphEdge(
                repository_id=repository_id,
                source_node_key=e.source_node_key,
                target_node_key=e.target_node_key,
                relationship_type=e.relationship_type,
                source_file=e.source_file,
                line_number=e.line_number,
                detection_method=e.detection_method,
                confidence=e.confidence,
                evidence=e.evidence,
            )
            for e in built.edges
        ]

        run = RepositoryGraphAnalysisRun(
            repository_id=repository_id,
            snapshot_id=snapshot_id,
            status="partially_completed" if final_partial else "completed",
            node_count=len(node_models),
            edge_count=len(edge_models),
            symbol_count=len(symbol_models),
            reused_files_count=reused_files_count,
            reanalyzed_files_count=reanalyzed_files_count,
            is_partial=final_partial,
            started_at=started_at,
            completed_at=_utc_now(),
        )

        return graph_store.replace_repository_graph(
            db,
            repository_id,
            run=run,
            nodes=node_models,
            edges=edge_models,
            symbols=symbol_models,
        )

    except AppError:
        raise
    except Exception as exc:
        logger.error("Unexpected graph analysis error: %s", exc.__class__.__name__)
        raise AppError(
            "Code intelligence graph analysis failed due to an unexpected internal error.",
            code="GRAPH_ANALYSIS_FAILED",
            status_code=500,
        ) from exc


def get_repository_impact(
    db: Session,
    repository_id: UUID,
    *,
    target: str,
    max_depth: int = 4,
) -> ImpactAnalysisResult:
    """Calculate direct and transitive static change impact for a file, symbol, or node."""
    if repository_store.fetch_repository_by_id(db, repository_id) is None:
        raise NotFoundError("Repository not found.")

    if not target or not target.strip():
        raise ValidationError("Query parameter 'target' is required for impact analysis.")

    nodes, _ = graph_store.fetch_graph_nodes(db, repository_id, limit=5000)
    edges, _ = graph_store.fetch_graph_edges(db, repository_id, limit=10000)

    return analyze_change_impact(
        nodes=nodes,
        edges=edges,
        target=target.strip(),
        max_depth=max_depth,
    )
