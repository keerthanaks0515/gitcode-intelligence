"""Create Phase 4 AI knowledge index, chunks, and RAG conversation tables.

Revision ID: 20261224_0004
Revises: 20261224_0003
Create Date: 2026-12-24 11:25:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261224_0004"
down_revision: str | None = "20261224_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "repository_knowledge_indexes",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="not_indexed"),
        sa.Column("embedding_provider", sa.String(length=64), nullable=True),
        sa.Column("embedding_model", sa.String(length=120), nullable=True),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("embedded_chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reused_chunks_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pgvector_available", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("last_indexed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_repo_knowledge_indexes_repository_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_knowledge_indexes"),
        sa.UniqueConstraint("repository_id", name="uq_repo_knowledge_index_repo_id"),
    )

    op.create_table(
        "repository_chunks",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("file_path", sa.String(length=1000), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("chunk_content", sa.Text(), nullable=False),
        sa.Column("language", sa.String(length=60), nullable=False, server_default="text"),
        sa.Column("symbol_name", sa.String(length=255), nullable=True),
        sa.Column("heading", sa.String(length=255), nullable=True),
        sa.Column("imports", sa.JSON(), nullable=False),
        sa.Column("line_start", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("line_end", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("embedding_model", sa.String(length=120), nullable=True),
        sa.Column("embedding_vector", sa.JSON(), nullable=True),
        sa.Column("has_embedding", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_repository_chunks_repository_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_chunks"),
    )
    op.create_index(
        "ix_repo_chunks_repo_path",
        "repository_chunks",
        ["repository_id", "file_path"],
        unique=False,
    )
    op.create_index(
        "ix_repo_chunks_repo_hash",
        "repository_chunks",
        ["repository_id", "content_sha256"],
        unique=False,
    )

    op.create_table(
        "repository_conversations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False, server_default="Repository Chat"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_repo_conversations_repository_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_conversations"),
    )
    op.create_index(
        "ix_repo_conversations_repo_updated",
        "repository_conversations",
        ["repository_id", "updated_at"],
        unique=False,
    )

    op.create_table(
        "repository_messages",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("sources", sa.JSON(), nullable=False),
        sa.Column("retrieval_mode", sa.String(length=64), nullable=True),
        sa.Column("model_name", sa.String(length=120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["repository_conversations.id"],
            name="fk_repo_messages_conversation_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_repo_messages_repository_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_messages"),
    )
    op.create_index(
        "ix_repo_messages_conv_created",
        "repository_messages",
        ["conversation_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_repo_messages_conv_created", table_name="repository_messages")
    op.drop_table("repository_messages")
    op.drop_index("ix_repo_conversations_repo_updated", table_name="repository_conversations")
    op.drop_table("repository_conversations")
    op.drop_index("ix_repo_chunks_repo_hash", table_name="repository_chunks")
    op.drop_index("ix_repo_chunks_repo_path", table_name="repository_chunks")
    op.drop_table("repository_chunks")
    op.drop_table("repository_knowledge_indexes")
