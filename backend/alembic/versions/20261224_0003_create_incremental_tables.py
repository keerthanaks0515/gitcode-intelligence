"""Create Phase 3 incremental snapshot and change tracking tables.

Revision ID: 20261224_0003
Revises: 20261223_0002
Create Date: 2026-12-24 10:55:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261224_0003"
down_revision: str | None = "20261223_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "repository_snapshots",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("commit_sha", sa.String(length=64), nullable=True),
        sa.Column("branch_name", sa.String(length=120), nullable=False),
        sa.Column("file_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("analysis_version", sa.String(length=32), nullable=False, server_default="3.0.0"),
        sa.Column("is_partial", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("truncated_tree", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_repository_snapshots_repository_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_snapshots"),
    )
    op.create_index(
        "ix_repository_snapshots_repo_created",
        "repository_snapshots",
        ["repository_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "snapshot_files",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("file_path", sa.String(length=1000), nullable=False),
        sa.Column("file_extension", sa.String(length=50), nullable=True),
        sa.Column("file_category", sa.String(length=32), nullable=False, server_default="other"),
        sa.Column("file_size", sa.Integer(), nullable=True),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("last_commit_sha", sa.String(length=64), nullable=True),
        sa.Column("is_binary", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("skipped_reason", sa.String(length=120), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["repository_snapshots.id"],
            name="fk_snapshot_files_snapshot_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_snapshot_files"),
        sa.UniqueConstraint("snapshot_id", "file_path", name="uq_snapshot_files_snapshot_path"),
    )
    op.create_index(
        "ix_snapshot_files_snapshot_hash",
        "snapshot_files",
        ["snapshot_id", "content_sha256"],
        unique=False,
    )

    op.create_table(
        "incremental_analysis_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("previous_snapshot_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("added_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("modified_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("deleted_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unchanged_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("renamed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reused_files_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reanalyzed_files_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("manifests_changed", sa.Boolean(), nullable=False, server_default=sa.false()),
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
            name="fk_incremental_runs_repository_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["repository_snapshots.id"],
            name="fk_incremental_runs_snapshot_id",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["previous_snapshot_id"],
            ["repository_snapshots.id"],
            name="fk_incremental_runs_prev_snapshot_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_incremental_analysis_runs"),
    )
    op.create_index(
        "ix_incremental_runs_repo_created",
        "incremental_analysis_runs",
        ["repository_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "file_changes",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("file_path", sa.String(length=1000), nullable=False),
        sa.Column("previous_path", sa.String(length=1000), nullable=True),
        sa.Column("change_type", sa.String(length=16), nullable=False),
        sa.Column("is_renamed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("old_sha256", sa.String(length=64), nullable=True),
        sa.Column("new_sha256", sa.String(length=64), nullable=True),
        sa.Column("affected_components", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["incremental_analysis_runs.id"],
            name="fk_file_changes_run_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_file_changes_repository_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_file_changes"),
    )
    op.create_index(
        "ix_file_changes_run_type",
        "file_changes",
        ["run_id", "change_type"],
        unique=False,
    )
    op.create_index(
        "ix_file_changes_repo_created",
        "file_changes",
        ["repository_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "file_analysis_results",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("snapshot_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("file_path", sa.String(length=1000), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("language", sa.String(length=60), nullable=False),
        sa.Column("imports", sa.JSON(), nullable=False),
        sa.Column("classes", sa.JSON(), nullable=False),
        sa.Column("functions", sa.JSON(), nullable=False),
        sa.Column("methods", sa.JSON(), nullable=False),
        sa.Column("entry_points", sa.JSON(), nullable=False),
        sa.Column("constructs", sa.JSON(), nullable=False),
        sa.Column("relationships", sa.JSON(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_file_analysis_results_repository_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["repository_snapshots.id"],
            name="fk_file_analysis_results_snapshot_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_file_analysis_results"),
        sa.UniqueConstraint("repository_id", "file_path", name="uq_file_analysis_repo_path"),
    )

    op.create_table(
        "dependency_relationships",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_file", sa.String(length=1000), nullable=False),
        sa.Column("target_module", sa.String(length=500), nullable=False),
        sa.Column("relationship_type", sa.String(length=64), nullable=False),
        sa.Column("evidence_strength", sa.String(length=32), nullable=False),
        sa.Column("source_manifest", sa.String(length=500), nullable=True),
        sa.Column("detected_technology", sa.String(length=100), nullable=True),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_dependency_relationships_repository_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["incremental_analysis_runs.id"],
            name="fk_dependency_relationships_run_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dependency_relationships"),
    )
    op.create_index(
        "ix_dep_rel_run_source",
        "dependency_relationships",
        ["run_id", "source_file"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_dep_rel_run_source", table_name="dependency_relationships")
    op.drop_table("dependency_relationships")
    op.drop_table("file_analysis_results")
    op.drop_index("ix_file_changes_repo_created", table_name="file_changes")
    op.drop_index("ix_file_changes_run_type", table_name="file_changes")
    op.drop_table("file_changes")
    op.drop_index("ix_incremental_runs_repo_created", table_name="incremental_analysis_runs")
    op.drop_table("incremental_analysis_runs")
    op.drop_index("ix_snapshot_files_snapshot_hash", table_name="snapshot_files")
    op.drop_table("snapshot_files")
    op.drop_index("ix_repository_snapshots_repo_created", table_name="repository_snapshots")
    op.drop_table("repository_snapshots")
