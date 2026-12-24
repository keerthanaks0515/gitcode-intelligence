"""Add chunk embedding status tracking and index progress counts.

Revision ID: 20261224_0005
Revises: 20261224_0004
Create Date: 2026-12-24 12:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261224_0005"
down_revision: str | None = "20261224_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "repository_knowledge_indexes",
        sa.Column("pending_chunk_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "repository_knowledge_indexes",
        sa.Column("processing_chunk_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "repository_knowledge_indexes",
        sa.Column("failed_chunk_count", sa.Integer(), nullable=False, server_default="0"),
    )

    op.add_column(
        "repository_chunks",
        sa.Column("embedding_status", sa.String(length=32), nullable=False, server_default="pending"),
    )
    op.add_column(
        "repository_chunks",
        sa.Column("embedding_error", sa.Text(), nullable=True),
    )

    # Preserve existing embedded chunks as 'completed' without overwriting them.
    op.execute(
        "UPDATE repository_chunks SET embedding_status = 'completed' WHERE has_embedding = TRUE"
    )

    op.create_index(
        "ix_repo_chunks_repo_status",
        "repository_chunks",
        ["repository_id", "embedding_status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_repo_chunks_repo_status", table_name="repository_chunks")
    op.drop_column("repository_chunks", "embedding_error")
    op.drop_column("repository_chunks", "embedding_status")
    op.drop_column("repository_knowledge_indexes", "failed_chunk_count")
    op.drop_column("repository_knowledge_indexes", "processing_chunk_count")
    op.drop_column("repository_knowledge_indexes", "pending_chunk_count")
