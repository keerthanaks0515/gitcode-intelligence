"""Resilient, paced, and resumable knowledge indexing & embedding synchronization."""

from __future__ import annotations

import logging
import random
import threading
import time
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import (
    AIConfigurationError,
    ExternalServiceError,
    NotFoundError,
    RateLimitError,
    ValidationError,
    WritesDisabledError,
)
from app.data import ai_store, analysis_store, repository_store
from app.models.ai import RepositoryChunk, RepositoryKnowledgeIndex
from app.services import github_service
from app.services.ai.base import AIProvider
from app.services.ai.chunker import (
    chunk_repository_file,
    is_file_eligible_for_rag,
)
from app.services.ai.registry import get_ai_provider

logger = logging.getLogger(__name__)

MAX_INDEXED_FILES = 60

_limiter_lock = threading.Lock()
_concurrency_semaphores: dict[int, threading.Semaphore] = {}
_last_request_monotonic: float = 0.0


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _get_concurrency_semaphore(max_concurrency: int) -> threading.Semaphore:
    with _limiter_lock:
        sem = _concurrency_semaphores.get(max_concurrency)
        if sem is None:
            sem = threading.Semaphore(max_concurrency)
            _concurrency_semaphores[max_concurrency] = sem
        return sem


def _pace_embedding_request(rpm_limit: int) -> None:
    """Enforce conservative minimum interval between embedding API requests."""
    global _last_request_monotonic
    min_interval = 60.0 / max(1, rpm_limit)
    with _limiter_lock:
        now = time.monotonic()
        elapsed = now - _last_request_monotonic
        wait_for = min_interval - elapsed
        if wait_for > 0:
            time.sleep(wait_for)
        _last_request_monotonic = time.monotonic()


def _compute_backoff_delay(
    attempt: int,
    base_seconds: float,
    retry_after_seconds: float | None = None,
) -> float:
    """Compute exponential backoff with jitter, honoring Retry-After when supplied."""
    exp_delay = base_seconds * (2 ** attempt)
    jitter = random.uniform(0.0, base_seconds * 0.5)
    computed = exp_delay + jitter
    if retry_after_seconds is not None and retry_after_seconds > 0:
        return max(computed, retry_after_seconds)
    return computed


def _embed_batch_with_retry(
    provider: AIProvider,
    batch_texts: list[str],
    settings: Settings,
) -> list[list[float]]:
    """Call provider.generate_embedding with concurrency guard, RPM pacing, and retries."""
    sem = _get_concurrency_semaphore(settings.ai_embedding_max_concurrency)
    max_attempts = max(1, settings.ai_embedding_retry_max_attempts)
    base_seconds = settings.ai_embedding_retry_base_seconds

    last_exc: Exception | None = None
    for attempt in range(max_attempts):
        with sem:
            _pace_embedding_request(settings.ai_embedding_rpm_limit)
            try:
                return provider.generate_embedding(batch_texts)
            except (AIConfigurationError, ValidationError):
                # Never retry authentication failures or invalid requests.
                raise
            except RateLimitError as exc:
                last_exc = exc
                if attempt >= max_attempts - 1:
                    raise
                delay = _compute_backoff_delay(
                    attempt, base_seconds, exc.retry_after_seconds
                )
                logger.warning(
                    "Embedding rate-limited (attempt %s/%s). Sleeping %.2fs before retry.",
                    attempt + 1,
                    max_attempts,
                    delay,
                )
                time.sleep(delay)
            except ExternalServiceError as exc:
                last_exc = exc
                if attempt >= max_attempts - 1:
                    raise
                delay = _compute_backoff_delay(attempt, base_seconds, None)
                logger.warning(
                    "Transient embedding error (attempt %s/%s). Sleeping %.2fs before retry.",
                    attempt + 1,
                    max_attempts,
                    delay,
                )
                time.sleep(delay)

    assert last_exc is not None
    raise last_exc


def _refresh_index_counts(
    db: Session,
    index_record: RepositoryKnowledgeIndex,
    *,
    reused_count: int,
    pgvector_available: bool,
    target_model: str,
    embedding_provider: str,
    error_message: str | None,
) -> RepositoryKnowledgeIndex:
    """Recompute accurate pending/processing/completed/failed counts from persisted DB chunks."""
    all_chunks = ai_store.fetch_chunks_for_repository(db, index_record.repository_id)
    total = len(all_chunks)
    completed = sum(1 for c in all_chunks if c.embedding_status == "completed" and c.has_embedding)
    pending = sum(1 for c in all_chunks if c.embedding_status == "pending")
    processing = sum(1 for c in all_chunks if c.embedding_status == "processing")
    failed = sum(1 for c in all_chunks if c.embedding_status == "failed")

    if total == 0:
        status = "empty"
    elif completed == total:
        status = "ready"
    elif completed > 0:
        status = "partial"
    else:
        status = "keyword_only"

    index_record.status = status
    index_record.embedding_provider = embedding_provider if completed > 0 else None
    index_record.embedding_model = target_model if completed > 0 else None
    index_record.chunk_count = total
    index_record.embedded_chunk_count = completed
    index_record.pending_chunk_count = pending
    index_record.processing_chunk_count = processing
    index_record.failed_chunk_count = failed
    index_record.reused_chunks_count = reused_count
    index_record.pgvector_available = pgvector_available
    index_record.error_message = error_message
    index_record.last_indexed_at = _utc_now()
    return ai_store.upsert_knowledge_index(db, index_record)


def build_or_refresh_knowledge_index(
    db: Session,
    repository_id: UUID,
    *,
    force: bool = False,
) -> RepositoryKnowledgeIndex:
    """Ingest eligible files, reuse completed embeddings, and resume pending/failed chunks safely.

    - Preserves already-completed embeddings when content_sha256 and embedding_model match.
    - Persists each successful batch immediately so partial progress survives rate limits.
    - Never generates fake embeddings or marks failed chunks as completed.
    """
    settings = get_settings()
    if not settings.writes_enabled:
        raise WritesDisabledError("AI knowledge indexing is currently disabled.")

    repository = repository_store.fetch_repository_by_id(db, repository_id)
    if repository is None:
        raise NotFoundError("Repository not found.")

    latest_analysis = analysis_store.fetch_latest_analysis(db, repository_id)
    if latest_analysis is None:
        raise NotFoundError(
            "Run repository analysis before building the AI knowledge index."
        )

    files, _ = analysis_store.fetch_files(db, latest_analysis.id, limit=1000)
    eligible_paths = [
        f.path
        for f in files
        if f.node_type == "blob"
        and is_file_eligible_for_rag(
            f.path, f.size_bytes, settings.analysis_max_file_bytes
        )
    ]
    eligible_paths.sort(
        key=lambda p: (
            0 if p.lower().startswith("readme") else 1,
            0 if p.lower().endswith((".py", ".ts", ".tsx")) else 1,
            p,
        )
    )
    selected_paths = eligible_paths[:MAX_INDEXED_FILES]

    branch = latest_analysis.default_branch or "main"
    raw_contents, raw_hashes = github_service.fetch_raw_files_with_hashes(
        repository.owner,
        repository.name,
        branch,
        selected_paths,
    )

    pgvector_available = ai_store.check_pgvector_available(db)
    existing_index = ai_store.fetch_knowledge_index(db, repository_id)
    if existing_index is None:
        existing_index = RepositoryKnowledgeIndex(
            repository_id=repository_id,
            status="indexing",
        )
        existing_index = ai_store.upsert_knowledge_index(db, existing_index)

    if force:
        ai_store.delete_all_chunks(db, repository_id)
        db.commit()
        existing_chunks: list[RepositoryChunk] = []
    else:
        existing_chunks = ai_store.fetch_chunks_for_repository(db, repository_id)

    existing_by_path: dict[str, list[RepositoryChunk]] = {}
    for ch in existing_chunks:
        existing_by_path.setdefault(ch.file_path, []).append(ch)

    # Remove chunks for deleted/excluded files
    deleted_paths = [p for p in existing_by_path if p not in raw_contents]
    if deleted_paths:
        ai_store.delete_chunks_for_paths(db, repository_id, deleted_paths)
        db.commit()

    target_model = settings.embedding_model
    reused_completed_count = 0
    chunks_to_embed: list[RepositoryChunk] = []
    paths_to_replace: list[str] = []
    new_chunk_rows: list[RepositoryChunk] = []

    for path in selected_paths:
        content = raw_contents.get(path)
        file_hash = raw_hashes.get(path)
        if not content or not file_hash:
            continue

        prev_file_chunks = existing_by_path.get(path, [])
        same_content = bool(prev_file_chunks) and all(
            c.content_sha256 == file_hash for c in prev_file_chunks
        )

        if not force and same_content:
            # Partition into already-completed (reusable) vs pending/failed/processing (resumable)
            for ch in prev_file_chunks:
                if (
                    ch.embedding_status == "completed"
                    and ch.has_embedding
                    and ch.embedding_model == target_model
                ):
                    reused_completed_count += 1
                else:
                    # Reset interrupted/failed chunks to pending for safe resume
                    ch.embedding_status = "pending"
                    ch.embedding_error = None
                    chunks_to_embed.append(ch)
            continue

        # Content changed or forced: replace only this file's chunks
        paths_to_replace.append(path)
        for chunk in chunk_repository_file(
            file_path=path,
            content=content,
            content_sha256=file_hash,
            chunk_size=settings.ai_chunk_size,
            chunk_overlap=settings.ai_chunk_overlap,
        ):
            row = RepositoryChunk(
                repository_id=repository_id,
                file_path=chunk.file_path,
                chunk_index=chunk.chunk_index,
                chunk_content=chunk.chunk_content,
                language=chunk.language,
                symbol_name=chunk.symbol_name,
                heading=chunk.heading,
                imports=chunk.imports,
                line_start=chunk.line_start,
                line_end=chunk.line_end,
                content_sha256=chunk.content_sha256,
                embedding_model=None,
                embedding_vector=None,
                has_embedding=False,
                embedding_status="pending",
                embedding_error=None,
            )
            new_chunk_rows.append(row)
            chunks_to_embed.append(row)

    if paths_to_replace:
        ai_store.delete_chunks_for_paths(db, repository_id, paths_to_replace)
    if new_chunk_rows:
        db.add_all(new_chunk_rows)
    db.commit()

    # Process pending chunks batch-by-batch with pacing, retries, and immediate DB persistence.
    embedding_error: str | None = None
    provider = get_ai_provider()

    if chunks_to_embed:
        if not provider.validate_connection():
            embedding_error = (
                "AI provider is not configured (set AI_ENABLED=true and GEMINI_API_KEY). "
                "Chunks were saved as pending for keyword fallback and can be embedded later."
            )
        else:
            batch_size = settings.ai_embedding_batch_size
            for start in range(0, len(chunks_to_embed), batch_size):
                batch = chunks_to_embed[start : start + batch_size]
                for ch in batch:
                    ch.embedding_status = "processing"
                    ch.embedding_error = None
                db.commit()

                batch_texts = [
                    f"File: {c.file_path}\nSymbol: {c.symbol_name or c.heading or 'module'}\n\n{c.chunk_content}"
                    for c in batch
                ]

                try:
                    vectors = _embed_batch_with_retry(provider, batch_texts, settings)
                    for ch, vec in zip(batch, vectors):
                        ch.embedding_vector = vec
                        ch.has_embedding = True
                        ch.embedding_model = target_model
                        ch.embedding_status = "completed"
                        ch.embedding_error = None
                    # Persist immediately after every successful batch
                    db.commit()
                except (
                    AIConfigurationError,
                    ValidationError,
                    RateLimitError,
                    ExternalServiceError,
                ) as exc:
                    embedding_error = exc.message
                    # Mark current batch failed and revert any remaining unstarted chunks to pending
                    for ch in batch:
                        ch.embedding_status = "failed"
                        ch.embedding_error = exc.message
                    for remaining_ch in chunks_to_embed[start + batch_size :]:
                        remaining_ch.embedding_status = "pending"
                        remaining_ch.embedding_error = None
                    db.commit()
                    logger.warning(
                        "Stopping embedding run after batch failure (completed batches preserved): %s",
                        exc.message,
                    )
                    break

    return _refresh_index_counts(
        db,
        existing_index,
        reused_count=reused_completed_count,
        pgvector_available=pgvector_available,
        target_model=target_model,
        embedding_provider=settings.embedding_provider,
        error_message=embedding_error,
    )
