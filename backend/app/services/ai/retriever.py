"""Hybrid retrieval combining vector similarity, keywords, paths, symbols, and repo intelligence."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.data import ai_store, analysis_store, graph_store, incremental_store
from app.models.ai import RepositoryChunk
from app.services.graph.impact_analyzer import analyze_change_impact

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{1,}")


@dataclass(frozen=True)
class RetrievedChunk:
    """Ranked repository chunk with source attribution metadata."""

    file_path: str
    line_start: int
    line_end: int
    symbol_name: str | None
    heading: str | None
    language: str
    content: str
    score: float


@dataclass(frozen=True)
class HybridRetrievalResult:
    """Combined ranked context and metadata summary for prompt construction."""

    chunks: list[RetrievedChunk]
    intelligence_summary: str
    retrieval_mode: str  # hybrid_vector_and_keyword | keyword_fallback


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _tokenize(text: str) -> set[str]:
    return {tok.lower() for tok in _TOKEN_RE.findall(text)}


def _build_intelligence_summary(
    db: Session,
    repository_id: UUID,
    *,
    question: str = "",
    query_tokens: set[str] | None = None,
) -> str:
    """Summarize Phase 2, Phase 3, and Phase 5 graph intelligence for context grounding."""
    lines: list[str] = []
    analysis = analysis_store.fetch_latest_analysis(db, repository_id)
    if analysis is not None:
        lines.append(
            f"Repository Metadata: branch={analysis.default_branch}, "
            f"primary_language={analysis.primary_language}, "
            f"files={analysis.total_files}, folders={analysis.total_folders}, "
            f"stars={analysis.stars}, forks={analysis.forks}"
        )
        if analysis.description:
            lines.append(f"Description: {analysis.description}")

        langs = analysis_store.fetch_languages(db, analysis.id)
        if langs:
            lang_str = ", ".join(f"{l.name} ({l.percentage}%)" for l in langs[:8])
            lines.append(f"Languages: {lang_str}")

        techs = analysis_store.fetch_technologies(db, analysis.id)
        if techs:
            tech_str = ", ".join(f"{t.name} [{t.evidence_file}]" for t in techs[:15])
            lines.append(f"Detected Technologies: {tech_str}")

        deps, _ = analysis_store.fetch_dependencies(db, analysis.id, limit=30)
        if deps:
            dep_str = ", ".join(
                f"{d.name} ({d.version_requirement or 'unspecified'})" for d in deps[:20]
            )
            lines.append(f"Dependencies: {dep_str}")

    latest_run = incremental_store.fetch_latest_completed_run(db, repository_id)
    if latest_run is not None:
        rels = incremental_store.fetch_dependency_relationships(db, latest_run.id)
        if rels:
            rel_str = "; ".join(
                f"{r.source_file} -> {r.target_module} ({r.relationship_type}, {r.evidence_strength})"
                for r in rels[:20]
            )
            lines.append(f"Dependency Relationships: {rel_str}")

    # Phase 5: Code intelligence graph & symbol evidence
    graph_run = graph_store.fetch_latest_graph_run(db, repository_id)
    if graph_run is not None:
        lines.append(
            f"Code Intelligence Graph: status={graph_run.status}, nodes={graph_run.node_count}, "
            f"edges={graph_run.edge_count}, symbols={graph_run.symbol_count}"
        )
        tokens = query_tokens if query_tokens is not None else _tokenize(question)

        symbols, _ = graph_store.fetch_symbols(db, repository_id, limit=300)
        if symbols:
            matched_syms = [
                s
                for s in symbols
                if tokens
                and (
                    s.name.lower() in tokens
                    or any(tok in s.qualified_name.lower() for tok in tokens if len(tok) > 2)
                )
            ][:15]
            if matched_syms:
                sym_str = "; ".join(
                    f"{s.symbol_type} {s.qualified_name} ({s.file_path}:L{s.line_start}-L{s.line_end})"
                    for s in matched_syms
                )
                lines.append(f"Matching Symbols: {sym_str}")

        edges, _ = graph_store.fetch_graph_edges(db, repository_id, limit=400)
        if edges:
            key_edges = [
                e
                for e in edges
                if e.relationship_type in {"IMPORTS", "CALLS", "INHERITS", "EXPOSES", "USES", "RELATES_TO"}
            ]
            # Prefer edges matching question tokens when present
            if tokens:
                relevant_edges = [
                    e
                    for e in key_edges
                    if any(
                        tok in e.source_node_key.lower()
                        or tok in e.target_node_key.lower()
                        or (e.source_file and tok in e.source_file.lower())
                        for tok in tokens
                        if len(tok) > 2
                    )
                ]
            else:
                relevant_edges = []
            chosen_edges = (relevant_edges or key_edges)[:20]
            if chosen_edges:
                edge_str = "; ".join(
                    f"{e.source_node_key} -[{e.relationship_type}, {e.confidence}]-> {e.target_node_key}"
                    + (f" ({e.source_file}:L{e.line_number})" if e.source_file and e.line_number else "")
                    for e in chosen_edges
                )
                lines.append(f"Graph Relationships: {edge_str}")

        # Add static impact evidence when question asks about dependencies/impact/changes
        impact_keywords = {"impact", "affect", "affected", "change", "depend", "depends", "caller", "call"}
        if tokens & impact_keywords:
            nodes, _ = graph_store.fetch_graph_nodes(db, repository_id, limit=500)
            target_node = next(
                (
                    n
                    for n in nodes
                    if n.node_type in {"file", "class", "function", "method", "database_model"}
                    and (
                        n.label.lower() in tokens
                        or (n.file_path and any(tok in n.file_path.lower() for tok in tokens if len(tok) > 3))
                    )
                ),
                None,
            )
            if target_node is not None:
                impact = analyze_change_impact(
                    nodes=nodes,
                    edges=edges,
                    target=target_node.node_key,
                    max_depth=3,
                )
                if impact.direct_impacts or impact.transitive_impacts:
                    direct_str = ", ".join(
                        f"{i.label} ({i.file_path or i.node_type})"
                        for i in impact.direct_impacts[:8]
                    )
                    trans_str = ", ".join(
                        f"{i.label} ({i.file_path or i.node_type})"
                        for i in impact.transitive_impacts[:6]
                    )
                    lines.append(
                        f"Static Change Impact for {target_node.node_key}: "
                        f"direct=[{direct_str or 'none'}], transitive=[{trans_str or 'none'}]"
                    )

    return "\n".join(lines)


def retrieve_repository_context(
    db: Session,
    repository_id: UUID,
    question: str,
    *,
    query_embedding: list[float] | None = None,
) -> HybridRetrievalResult:
    """Rank chunks using hybrid vector similarity + keyword + file path + symbol matching."""
    settings = get_settings()
    chunks = ai_store.fetch_chunks_for_repository(db, repository_id)
    query_tokens = _tokenize(question)

    has_embedded_chunks = any(c.has_embedding and c.embedding_vector for c in chunks)
    use_vector = bool(query_embedding and has_embedded_chunks)
    retrieval_mode = "hybrid_vector_and_keyword" if use_vector else "keyword_fallback"

    scored: list[tuple[float, RepositoryChunk]] = []
    for chunk in chunks:
        score = 0.0

        # 1. Semantic vector similarity
        if use_vector and chunk.has_embedding and chunk.embedding_vector and query_embedding:
            sim = _cosine_similarity(query_embedding, chunk.embedding_vector)
            score += max(0.0, sim) * 3.0

        # 2. Keyword overlap
        content_tokens = _tokenize(chunk.chunk_content)
        if query_tokens:
            overlap = len(query_tokens & content_tokens)
            score += (overlap / len(query_tokens)) * 2.0

        # 3. File path matching
        path_tokens = _tokenize(chunk.file_path.replace("/", " ").replace(".", " "))
        if query_tokens and (query_tokens & path_tokens):
            score += len(query_tokens & path_tokens) * 1.2

        # 4. Symbol & heading matching
        symbol_text = f"{chunk.symbol_name or ''} {chunk.heading or ''}"
        symbol_tokens = _tokenize(symbol_text)
        if query_tokens and (query_tokens & symbol_tokens):
            score += len(query_tokens & symbol_tokens) * 1.8

        # Small boost for README when asking general architecture/purpose questions
        if chunk.file_path.lower().startswith("readme") and (
            query_tokens & {"purpose", "overview", "architecture", "what", "readme"}
        ):
            score += 0.6

        if score > 0.0:
            scored.append((score, chunk))

    scored.sort(key=lambda item: item[0], reverse=True)
    top_chunks = scored[: settings.ai_top_k]

    # Enforce context character budget
    selected: list[RetrievedChunk] = []
    char_budget = settings.ai_max_context_chars
    used_chars = 0
    for score, ch in top_chunks:
        chunk_len = len(ch.chunk_content)
        if selected and used_chars + chunk_len > char_budget:
            break
        used_chars += chunk_len
        selected.append(
            RetrievedChunk(
                file_path=ch.file_path,
                line_start=ch.line_start,
                line_end=ch.line_end,
                symbol_name=ch.symbol_name,
                heading=ch.heading,
                language=ch.language,
                content=ch.chunk_content,
                score=round(score, 4),
            )
        )

    intelligence_summary = _build_intelligence_summary(
        db,
        repository_id,
        question=question,
        query_tokens=query_tokens,
    )
    return HybridRetrievalResult(
        chunks=selected,
        intelligence_summary=intelligence_summary,
        retrieval_mode=retrieval_mode,
    )
