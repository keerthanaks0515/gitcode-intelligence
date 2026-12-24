"""Create Phase 2 repository analysis tables.

Revision ID: 20261223_0002
Revises: 20261223_0001
Create Date: 2026-12-23 18:25:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261223_0002"
down_revision: str | None = "20261223_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "repository_analyses",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("visibility", sa.String(length=32), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("primary_language", sa.String(length=100), nullable=True),
        sa.Column("default_branch", sa.String(length=120), nullable=True),
        sa.Column("stars", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("forks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("watchers", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("open_issues_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("size_kb", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("license_name", sa.String(length=200), nullable=True),
        sa.Column("topics", sa.JSON(), nullable=False),
        sa.Column("repo_created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("repo_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("total_files", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_folders", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("truncated_tree", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_partial", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("readme_summary", sa.JSON(), nullable=True),
        sa.Column("architecture_summary", sa.JSON(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
            name="fk_repository_analyses_repository_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_analyses"),
    )
    op.create_index(
        "ix_repository_analyses_repo_created",
        "repository_analyses",
        ["repository_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "repository_files",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("analysis_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("path", sa.String(length=1000), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("node_type", sa.String(length=16), nullable=False),
        sa.Column("extension", sa.String(length=50), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("category", sa.String(length=32), nullable=False, server_default="other"),
        sa.Column("is_important", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("skipped_reason", sa.String(length=100), nullable=True),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["repository_analyses.id"],
            name="fk_repository_files_analysis_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_files"),
        sa.UniqueConstraint("analysis_id", "path", name="uq_repository_files_analysis_path"),
    )
    op.create_index(
        "ix_repository_files_analysis_category",
        "repository_files",
        ["analysis_id", "category"],
        unique=False,
    )

    op.create_table(
        "repository_languages",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("analysis_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("bytes_count", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("percentage", sa.Float(), nullable=False, server_default="0"),
        sa.Column("file_count", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["repository_analyses.id"],
            name="fk_repository_languages_analysis_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_languages"),
        sa.UniqueConstraint("analysis_id", "name", name="uq_repository_languages_analysis_name"),
    )

    op.create_table(
        "repository_technologies",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("analysis_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("category", sa.String(length=60), nullable=False),
        sa.Column("evidence_file", sa.String(length=500), nullable=False),
        sa.Column("detection_method", sa.String(length=100), nullable=False),
        sa.Column("confidence", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["repository_analyses.id"],
            name="fk_repository_technologies_analysis_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_technologies"),
        sa.UniqueConstraint(
            "analysis_id",
            "name",
            "evidence_file",
            name="uq_repository_technologies_analysis_name_evidence",
        ),
    )

    op.create_table(
        "repository_dependencies",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("analysis_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("version_requirement", sa.String(length=120), nullable=True),
        sa.Column("scope", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("ecosystem", sa.String(length=60), nullable=False),
        sa.Column("source_manifest", sa.String(length=500), nullable=False),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["repository_analyses.id"],
            name="fk_repository_dependencies_analysis_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_dependencies"),
    )
    op.create_index(
        "ix_repository_dependencies_analysis_ecosystem",
        "repository_dependencies",
        ["analysis_id", "ecosystem"],
        unique=False,
    )

    op.create_table(
        "repository_insights",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("analysis_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("file_path", sa.String(length=1000), nullable=False),
        sa.Column("language", sa.String(length=60), nullable=False),
        sa.Column("imports", sa.JSON(), nullable=False),
        sa.Column("classes", sa.JSON(), nullable=False),
        sa.Column("functions", sa.JSON(), nullable=False),
        sa.Column("methods", sa.JSON(), nullable=False),
        sa.Column("entry_points", sa.JSON(), nullable=False),
        sa.Column("constructs", sa.JSON(), nullable=False),
        sa.Column("relationships", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["repository_analyses.id"],
            name="fk_repository_insights_analysis_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_insights"),
        sa.UniqueConstraint("analysis_id", "file_path", name="uq_repository_insights_analysis_path"),
    )


def downgrade() -> None:
    op.drop_table("repository_insights")
    op.drop_index("ix_repository_dependencies_analysis_ecosystem", table_name="repository_dependencies")
    op.drop_table("repository_dependencies")
    op.drop_table("repository_technologies")
    op.drop_table("repository_languages")
    op.drop_index("ix_repository_files_analysis_category", table_name="repository_files")
    op.drop_table("repository_files")
    op.drop_index("ix_repository_analyses_repo_created", table_name="repository_analyses")
    op.drop_table("repository_analyses")
