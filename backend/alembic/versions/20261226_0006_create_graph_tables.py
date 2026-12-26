"""Create Phase 5 advanced code intelligence and dependency graph tables.

Revision ID: 20261226_0006
Revises: 20261224_0005
Create Date: 2026-12-26 11:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261226_0006"
down_revision: str | None = "20261224_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "repository_graph_analysis_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("node_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("edge_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("symbol_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reused_files_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reanalyzed_files_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_partial", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_graph_runs_repository_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["repository_snapshots.id"],
            name="fk_graph_runs_snapshot_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_graph_analysis_runs"),
    )
    op.create_index(
        "ix_graph_runs_repo_created",
        "repository_graph_analysis_runs",
        ["repository_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "repository_graph_nodes",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("node_key", sa.String(length=512), nullable=False),
        sa.Column("node_type", sa.String(length=40), nullable=False),
        sa.Column("label", sa.String(length=255), nullable=False),
        sa.Column("qualified_name", sa.String(length=512), nullable=True),
        sa.Column("file_path", sa.String(length=1000), nullable=True),
        sa.Column("line_start", sa.Integer(), nullable=True),
        sa.Column("line_end", sa.Integer(), nullable=True),
        sa.Column("language", sa.String(length=60), nullable=True),
        sa.Column("content_sha256", sa.String(length=64), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_graph_nodes_repository_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["repository_snapshots.id"],
            name="fk_graph_nodes_snapshot_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_graph_nodes"),
        sa.UniqueConstraint("repository_id", "node_key", name="uq_graph_nodes_repo_key"),
    )
    op.create_index(
        "ix_graph_nodes_repo_type",
        "repository_graph_nodes",
        ["repository_id", "node_type"],
        unique=False,
    )
    op.create_index(
        "ix_graph_nodes_repo_file",
        "repository_graph_nodes",
        ["repository_id", "file_path"],
        unique=False,
    )

    op.create_table(
        "repository_graph_edges",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_node_key", sa.String(length=512), nullable=False),
        sa.Column("target_node_key", sa.String(length=512), nullable=False),
        sa.Column("relationship_type", sa.String(length=40), nullable=False),
        sa.Column("source_file", sa.String(length=1000), nullable=True),
        sa.Column("line_number", sa.Integer(), nullable=True),
        sa.Column("detection_method", sa.String(length=100), nullable=False),
        sa.Column("confidence", sa.String(length=24), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_graph_edges_repository_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_graph_edges"),
        sa.UniqueConstraint(
            "repository_id",
            "source_node_key",
            "target_node_key",
            "relationship_type",
            name="uq_graph_edges_repo_src_tgt_type",
        ),
    )
    op.create_index(
        "ix_graph_edges_repo_type",
        "repository_graph_edges",
        ["repository_id", "relationship_type"],
        unique=False,
    )
    op.create_index(
        "ix_graph_edges_repo_source_file",
        "repository_graph_edges",
        ["repository_id", "source_file"],
        unique=False,
    )

    op.create_table(
        "repository_symbols",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("file_path", sa.String(length=1000), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("qualified_name", sa.String(length=512), nullable=False),
        sa.Column("symbol_type", sa.String(length=40), nullable=False),
        sa.Column("language", sa.String(length=60), nullable=False),
        sa.Column("line_start", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("line_end", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("parent_symbol", sa.String(length=255), nullable=True),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_repo_symbols_repository_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_symbols"),
    )
    op.create_index(
        "ix_repo_symbols_repo_file",
        "repository_symbols",
        ["repository_id", "file_path"],
        unique=False,
    )
    op.create_index(
        "ix_repo_symbols_repo_type",
        "repository_symbols",
        ["repository_id", "symbol_type"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_repo_symbols_repo_type", table_name="repository_symbols")
    op.drop_index("ix_repo_symbols_repo_file", table_name="repository_symbols")
    op.drop_table("repository_symbols")
    op.drop_index("ix_graph_edges_repo_source_file", table_name="repository_graph_edges")
    op.drop_index("ix_graph_edges_repo_type", table_name="repository_graph_edges")
    op.drop_table("repository_graph_edges")
    op.drop_index("ix_graph_nodes_repo_file", table_name="repository_graph_nodes")
    op.drop_index("ix_graph_nodes_repo_type", table_name="repository_graph_nodes")
    op.drop_table("repository_graph_nodes")
    op.drop_index("ix_graph_runs_repo_created", table_name="repository_graph_analysis_runs")
    op.drop_table("repository_graph_analysis_runs")
