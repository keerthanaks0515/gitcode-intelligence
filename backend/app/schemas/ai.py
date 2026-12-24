"""Pydantic schemas for Phase 4 AI status, knowledge index, and RAG chat endpoints."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AIStatusResponse(BaseModel):
    ai_enabled: bool
    configured: bool
    provider: str
    llm_model: str
    embedding_provider: str
    embedding_model: str
    embedding_dimensions: int
    message: str


class KnowledgeIndexResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    status: str
    embedding_provider: str | None = None
    embedding_model: str | None = None
    chunk_count: int
    embedded_chunk_count: int
    pending_chunk_count: int = 0
    processing_chunk_count: int = 0
    failed_chunk_count: int = 0
    reused_chunks_count: int
    pgvector_available: bool
    error_message: str | None = None
    last_indexed_at: datetime | None = None
    updated_at: datetime


class KnowledgeIndexStatusResponse(BaseModel):
    repository_id: UUID
    status: str
    embedding_provider: str | None = None
    embedding_model: str | None = None
    chunk_count: int = 0
    embedded_chunk_count: int = 0
    pending_chunk_count: int = 0
    processing_chunk_count: int = 0
    failed_chunk_count: int = 0
    reused_chunks_count: int = 0
    pgvector_available: bool = False
    error_message: str | None = None
    last_indexed_at: datetime | None = None


class SourceReference(BaseModel):
    file_path: str
    line_start: int
    line_end: int
    symbol_name: str | None = None
    heading: str | None = None
    language: str
    score: float


class ChatMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    repository_id: UUID
    role: str
    content: str
    sources: list[SourceReference]
    retrieval_mode: str | None = None
    model_name: str | None = None
    created_at: datetime


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    items: list[ConversationResponse]
    total: int


class ChatMessageListResponse(BaseModel):
    items: list[ChatMessageResponse]
    total: int


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    conversation_id: UUID | None = None


class ChatResponse(BaseModel):
    conversation: ConversationResponse
    user_message: ChatMessageResponse
    assistant_message: ChatMessageResponse
