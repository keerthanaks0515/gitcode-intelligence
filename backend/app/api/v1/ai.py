"""HTTP router for Phase 4 AI knowledge indexing and RAG repository chat."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.data import ai_store, repository_store
from app.db.session import get_db
from app.schemas.ai import (
    AIStatusResponse,
    ChatMessageListResponse,
    ChatMessageResponse,
    ChatRequest,
    ChatResponse,
    ConversationListResponse,
    ConversationResponse,
    KnowledgeIndexResponse,
    KnowledgeIndexStatusResponse,
)
from app.services.ai import embedding_service, rag_service
from app.services.ai.registry import get_ai_provider

router = APIRouter(tags=["AI Repository Assistant"])


def _require_repository(db: Session, repository_id: UUID) -> None:
    if repository_store.fetch_repository_by_id(db, repository_id) is None:
        raise NotFoundError("Repository not found.")


@router.get(
    "/ai/status",
    response_model=AIStatusResponse,
    summary="Get AI provider configuration status",
)
def get_ai_status() -> AIStatusResponse:
    settings = get_settings()
    provider = get_ai_provider()
    info = provider.get_model_information()
    if info.configured:
        msg = f"AI assistant ready ({info.provider}: {info.llm_model})."
    elif not settings.ai_enabled:
        msg = "AI assistant is disabled (AI_ENABLED=false)."
    else:
        msg = "GEMINI_API_KEY is missing. Configure GEMINI_API_KEY to enable AI answers."
    return AIStatusResponse(
        ai_enabled=settings.ai_enabled,
        configured=info.configured,
        provider=info.provider,
        llm_model=info.llm_model,
        embedding_provider=info.embedding_provider,
        embedding_model=info.embedding_model,
        embedding_dimensions=info.embedding_dimensions,
        message=msg,
    )


@router.post(
    "/repositories/{repository_id}/ai/index",
    response_model=KnowledgeIndexResponse,
    summary="Build or refresh the AI knowledge index",
)
def build_knowledge_index(
    repository_id: UUID,
    force: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> KnowledgeIndexResponse:
    index_record = embedding_service.build_or_refresh_knowledge_index(
        db, repository_id, force=force
    )
    return KnowledgeIndexResponse.model_validate(index_record)


@router.get(
    "/repositories/{repository_id}/ai/index",
    response_model=KnowledgeIndexStatusResponse,
    summary="Get AI knowledge index status for a repository",
)
def get_knowledge_index_status(
    repository_id: UUID,
    db: Session = Depends(get_db),
) -> KnowledgeIndexStatusResponse:
    _require_repository(db, repository_id)
    index_record = ai_store.fetch_knowledge_index(db, repository_id)
    if index_record is None:
        return KnowledgeIndexStatusResponse(
            repository_id=repository_id,
            status="not_indexed",
        )
    return KnowledgeIndexStatusResponse(
        repository_id=repository_id,
        status=index_record.status,
        embedding_provider=index_record.embedding_provider,
        embedding_model=index_record.embedding_model,
        chunk_count=index_record.chunk_count,
        embedded_chunk_count=index_record.embedded_chunk_count,
        pending_chunk_count=index_record.pending_chunk_count,
        processing_chunk_count=index_record.processing_chunk_count,
        failed_chunk_count=index_record.failed_chunk_count,
        reused_chunks_count=index_record.reused_chunks_count,
        pgvector_available=index_record.pgvector_available,
        error_message=index_record.error_message,
        last_indexed_at=index_record.last_indexed_at,
    )


@router.get(
    "/repositories/{repository_id}/ai/conversations",
    response_model=ConversationListResponse,
    summary="List AI conversations for a repository",
)
def list_conversations(
    repository_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ConversationListResponse:
    _require_repository(db, repository_id)
    items, total = ai_store.fetch_conversations(
        db, repository_id, limit=limit, offset=offset
    )
    return ConversationListResponse(
        items=[ConversationResponse.model_validate(item) for item in items],
        total=total,
    )


@router.get(
    "/repositories/{repository_id}/ai/conversations/{conversation_id}/messages",
    response_model=ChatMessageListResponse,
    summary="Get messages in a repository conversation",
)
def list_conversation_messages(
    repository_id: UUID,
    conversation_id: UUID,
    db: Session = Depends(get_db),
) -> ChatMessageListResponse:
    _require_repository(db, repository_id)
    conv = ai_store.fetch_conversation_by_id(db, repository_id, conversation_id)
    if conv is None:
        raise NotFoundError("Conversation not found for this repository.")
    items = ai_store.fetch_messages(db, repository_id, conversation_id)
    return ChatMessageListResponse(
        items=[ChatMessageResponse.model_validate(item) for item in items],
        total=len(items),
    )


@router.post(
    "/repositories/{repository_id}/ai/chat",
    response_model=ChatResponse,
    summary="Ask a natural-language question about a repository",
)
def chat_with_repository(
    repository_id: UUID,
    payload: ChatRequest,
    db: Session = Depends(get_db),
) -> ChatResponse:
    result = rag_service.answer_repository_question(
        db,
        repository_id,
        question=payload.question,
        conversation_id=payload.conversation_id,
    )
    return ChatResponse(
        conversation=ConversationResponse.model_validate(result.conversation),
        user_message=ChatMessageResponse.model_validate(result.user_message),
        assistant_message=ChatMessageResponse.model_validate(result.assistant_message),
    )
