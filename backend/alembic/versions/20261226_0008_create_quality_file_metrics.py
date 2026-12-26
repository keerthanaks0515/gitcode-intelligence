"""Create Phase 6.2 repository_quality_file_metrics table and run tracking columns.

Revision ID: 20261226_0008
Revises: 20261226_0007
Create Date: 2026-12-26 13:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261226_0008"
down_revision: str | None = "20261226_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "repository_quality_runs",
        sa.Column("reused_files_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "repository_quality_runs",
        sa.Column("reanalyzed_files_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "repository_quality_runs",
        sa.Column("skipped_files_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "repository_quality_runs",
        sa.Column("failed_files_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "repository_quality_runs",
        sa.Column("analyzer_versions", sa.JSON(), nullable=False, server_default="{}"),
    )

    op.create_table(
        "repository_quality_file_metrics",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("file_path", sa.String(length=1000), nullable=False),
        sa.Column("language", sa.String(length=60), nullable=False, server_default="Python"),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("loc", sa.Integer(), nullable=True),
        sa.Column("lloc", sa.Integer(), nullable=True),
        sa.Column("sloc", sa.Integer(), nullable=True),
        sa.Column("functions_count", sa.Integer(), nullable=True),
        sa.Column("classes_count", sa.Integer(), nullable=True),
        sa.Column("cyclomatic_complexity_total", sa.Integer(), nullable=True),
        sa.Column("cyclomatic_complexity_max", sa.Integer(), nullable=True),
        sa.Column("complexity_grade", sa.String(length=1), nullable=True),
        sa.Column("maintainability_index", sa.Float(), nullable=True),
        sa.Column("ruff_error_count", sa.Integer(), nullable=True),
        sa.Column("ruff_warning_count", sa.Integer(), nullable=True),
        sa.Column("radon_version", sa.String(length=32), nullable=True),
        sa.Column("ruff_version", sa.String(length=32), nullable=True),
        sa.Column(
            "analyzed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_quality_file_metrics_repository_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["repository_quality_runs.id"],
            name="fk_quality_file_metrics_run_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_quality_file_metrics"),
        sa.UniqueConstraint(
            "run_id",
            "file_path",
            name="uq_quality_file_metrics_run_path",
        ),
    )
    op.create_index(
        "ix_quality_file_metrics_repo_run",
        "repository_quality_file_metrics",
        ["repository_id", "run_id"],
        unique=False,
    )
    op.create_index(
        "ix_quality_file_metrics_repo_hash",
        "repository_quality_file_metrics",
        ["repository_id", "content_sha256"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_quality_file_metrics_repo_hash", table_name="repository_quality_file_metrics")
    op.drop_index("ix_quality_file_metrics_repo_run", table_name="repository_quality_file_metrics")
    op.drop_table("repository_quality_file_metrics")
    op.drop_column("repository_quality_runs", "analyzer_versions")
    op.drop_column("repository_quality_runs", "failed_files_count")
    op.drop_column("repository_quality_runs", "skipped_files_count")
    op.drop_column("repository_quality_runs", "reanalyzed_files_count")
    op.drop_column("repository_quality_runs", "reused_files_count")
