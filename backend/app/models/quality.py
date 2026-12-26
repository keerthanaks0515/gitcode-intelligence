"""ORM models for Phase 6.1 quality analysis runs and normalized findings."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

QUALITY_RUN_STATUSES: tuple[str, ...] = (
    "pending",
    "running",
    "completed",
    "completed_with_warnings",
    "failed",
)

QUALITY_CATEGORIES: tuple[str, ...] = (
    "code_quality",
    "security",
    "technical_debt",
    "architecture",
)

QUALITY_SEVERITIES: tuple[str, ...] = (
    "critical",
    "high",
    "medium",
    "low",
    "info",
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RepositoryQualityRun(Base):
    """Tracks the lifecycle and status of a repository quality analysis run."""

    __tablename__ = "repository_quality_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'completed_with_warnings', 'failed')",
            name="ck_quality_runs_status",
        ),
        Index("ix_quality_runs_repo_created", "repository_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    repository_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    partial: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reused_files_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reanalyzed_files_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_files_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_files_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    analyzer_versions: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
        server_default=func.now(),
    )

    findings: Mapped[list[RepositoryQualityFinding]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
    )
    file_metrics: Mapped[list[RepositoryQualityFileMetric]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
    )


class RepositoryQualityFinding(Base):
    """Normalized quality, security, technical debt, or architecture finding."""

    __tablename__ = "repository_quality_findings"
    __table_args__ = (
        CheckConstraint(
            "category IN ('code_quality', 'security', 'technical_debt', 'architecture')",
            name="ck_quality_findings_category",
        ),
        CheckConstraint(
            "severity IN ('critical', 'high', 'medium', 'low', 'info')",
            name="ck_quality_findings_severity",
        ),
        UniqueConstraint(
            "run_id",
            "fingerprint",
            name="uq_quality_findings_run_fingerprint",
        ),
        Index("ix_quality_findings_repo_run", "repository_id", "run_id"),
        Index("ix_quality_findings_repo_category", "repository_id", "category"),
        Index("ix_quality_findings_repo_severity", "repository_id", "severity"),
        Index("ix_quality_findings_repo_file", "repository_id", "file_path"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    repository_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repository_quality_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    rule_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    tool: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    start_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    remediation: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[str | None] = mapped_column(String(24), nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    fingerprint: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        server_default=func.now(),
    )

    run: Mapped[RepositoryQualityRun] = relationship(back_populates="findings")


class RepositoryQualityFileMetric(Base):
    """Per-file quantitative code quality metrics persisted separately from findings."""

    __tablename__ = "repository_quality_file_metrics"
    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "file_path",
            name="uq_quality_file_metrics_run_path",
        ),
        Index("ix_quality_file_metrics_repo_run", "repository_id", "run_id"),
        Index("ix_quality_file_metrics_repo_hash", "repository_id", "content_sha256"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    repository_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repository_quality_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    file_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    language: Mapped[str] = mapped_column(String(60), nullable=False, default="Python")
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    loc: Mapped[int | None] = mapped_column(Integer, nullable=True)
    lloc: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sloc: Mapped[int | None] = mapped_column(Integer, nullable=True)
    functions_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    classes_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cyclomatic_complexity_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cyclomatic_complexity_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    complexity_grade: Mapped[str | None] = mapped_column(String(1), nullable=True)
    maintainability_index: Mapped[float | None] = mapped_column(Float, nullable=True)
    ruff_error_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ruff_warning_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    radon_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ruff_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        server_default=func.now(),
    )

    run: Mapped[RepositoryQualityRun] = relationship(back_populates="file_metrics")
