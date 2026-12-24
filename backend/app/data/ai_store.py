"""Data-access module for Phase 4 knowledge indexes, chunks, and RAG conversations."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.models.ai import (
    RepositoryChunk,
    RepositoryConversation,
    RepositoryKnowledgeIndex,
    RepositoryMessage,
)


def check_pgvector_available(db: Session) -> bool:
    """Safely check whether PostgreSQL pgvector extension is installed/available."""
    try:
        dialect = db.bind.dialect.name if db.bind is not None else ""
        if dialect != "postgresql":
            return False
        row = db.execute(
            text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
        ).first()
        return row is not None
    except Exception:
        return False


def fetch_knowledge_index(
    db: Session, repository_id: UUID
) -> RepositoryKnowledgeIndex | None:
    return db.scalar(
        select(RepositoryKnowledgeIndex).where(
            RepositoryKnowledgeIndex.repository_id == repository_id
        )
    )


def upsert_knowledge_index(
    db: Session, index_record: RepositoryKnowledgeIndex
) -> RepositoryKnowledgeIndex:
    db.add(index_record)
    db.commit()
    db.refresh(index_record)
    return index_record


def fetch_chunks_for_repository(
    db: Session, repository_id: UUID
) -> list[RepositoryChunk]:
    return list(
        db.scalars(
            select(RepositoryChunk)
            .where(RepositoryChunk.repository_id == repository_id)
            .order_by(RepositoryChunk.file_path.asc(), RepositoryChunk.chunk_index.asc())
        ).all()
    )


def delete_chunks_for_paths(
    db: Session, repository_id: UUID, file_paths: list[str]
) -> None:
    if not file_paths:
        return
    db.execute(
        delete(RepositoryChunk).where(
            RepositoryChunk.repository_id == repository_id,
            RepositoryChunk.file_path.in_(file_paths),
        )
    )


def delete_all_chunks(db: Session, repository_id: UUID) -> None:
    db.execute(
        delete(RepositoryChunk).where(RepositoryChunk.repository_id == repository_id)
    )


def fetch_conversations(
    db: Session,
    repository_id: UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[RepositoryConversation], int]:
    filters = [RepositoryConversation.repository_id == repository_id]
    total = (
        db.scalar(select(func.count()).select_from(RepositoryConversation).where(*filters)) or 0
    )
    rows = db.scalars(
        select(RepositoryConversation)
        .where(*filters)
        .order_by(RepositoryConversation.updated_at.desc(), RepositoryConversation.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def fetch_conversation_by_id(
    db: Session, repository_id: UUID, conversation_id: UUID
) -> RepositoryConversation | None:
    return db.scalar(
        select(RepositoryConversation).where(
            RepositoryConversation.id == conversation_id,
            RepositoryConversation.repository_id == repository_id,
        )
    )


def fetch_messages(
    db: Session,
    repository_id: UUID,
    conversation_id: UUID,
    *,
    limit: int = 100,
) -> list[RepositoryMessage]:
    return list(
        db.scalars(
            select(RepositoryMessage)
            .where(
                RepositoryMessage.conversation_id == conversation_id,
                RepositoryMessage.repository_id == repository_id,
            )
            .order_by(RepositoryMessage.created_at.asc(), RepositoryMessage.id.asc())
            .limit(limit)
        ).all()
    )
