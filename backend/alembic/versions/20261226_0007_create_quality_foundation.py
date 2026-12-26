"""Create Phase 6.1 quality analysis runs and findings foundation tables.

Revision ID: 20261226_0007
Revises: 20261226_0006
Create Date: 2026-12-26 12:30:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261226_0007"
down_revision: str | None = "20261226_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "repository_quality_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("partial", sa.Boolean(), nullable=False, server_default=sa.false()),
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
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'completed_with_warnings', 'failed')",
            name="ck_quality_runs_status",
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_quality_runs_repository_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_quality_runs"),
    )
    op.create_index(
        "ix_quality_runs_repo_created",
        "repository_quality_runs",
        ["repository_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "repository_quality_findings",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("repository_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("rule_id", sa.String(length=120), nullable=True),
        sa.Column("tool", sa.String(length=64), nullable=True),
        sa.Column("file_path", sa.String(length=1000), nullable=True),
        sa.Column("start_line", sa.Integer(), nullable=True),
        sa.Column("end_line", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("remediation", sa.Text(), nullable=True),
        sa.Column("confidence", sa.String(length=24), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=True),
        sa.Column("fingerprint", sa.String(length=128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "category IN ('code_quality', 'security', 'technical_debt', 'architecture')",
            name="ck_quality_findings_category",
        ),
        sa.CheckConstraint(
            "severity IN ('critical', 'high', 'medium', 'low', 'info')",
            name="ck_quality_findings_severity",
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            name="fk_quality_findings_repository_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["repository_quality_runs.id"],
            name="fk_quality_findings_run_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_repository_quality_findings"),
        sa.UniqueConstraint(
            "run_id",
            "fingerprint",
            name="uq_quality_findings_run_fingerprint",
        ),
    )
    op.create_index(
        "ix_quality_findings_repo_run",
        "repository_quality_findings",
        ["repository_id", "run_id"],
        unique=False,
    )
    op.create_index(
        "ix_quality_findings_repo_category",
        "repository_quality_findings",
        ["repository_id", "category"],
        unique=False,
    )
    op.create_index(
        "ix_quality_findings_repo_severity",
        "repository_quality_findings",
        ["repository_id", "severity"],
        unique=False,
    )
    op.create_index(
        "ix_quality_findings_repo_file",
        "repository_quality_findings",
        ["repository_id", "file_path"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_quality_findings_repo_file", table_name="repository_quality_findings")
    op.drop_index("ix_quality_findings_repo_severity", table_name="repository_quality_findings")
    op.drop_index("ix_quality_findings_repo_category", table_name="repository_quality_findings")
    op.drop_index("ix_quality_findings_repo_run", table_name="repository_quality_findings")
    op.drop_table("repository_quality_findings")
    op.drop_index("ix_quality_runs_repo_created", table_name="repository_quality_runs")
    op.drop_table("repository_quality_runs")
