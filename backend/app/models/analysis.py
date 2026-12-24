"""ORM models for Phase 2 repository intelligence analysis."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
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


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RepositoryAnalysis(Base):
    """Top-level analysis record and metadata snapshot for a registered repository."""

    __tablename__ = "repository_analyses"
    __table_args__ = (
        Index("ix_repository_analyses_repo_created", "repository_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    repository_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # GitHub repository metadata snapshot
    visibility: Mapped[str | None] = mapped_column(String(32), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    primary_language: Mapped[str | None] = mapped_column(String(100), nullable=True)
    default_branch: Mapped[str | None] = mapped_column(String(120), nullable=True)
    stars: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    forks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    watchers: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    open_issues_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    size_kb: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    license_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    topics: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    repo_created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    repo_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Tree and analysis summary metrics
    total_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_folders: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    truncated_tree: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_partial: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    limitations: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    readme_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    architecture_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
        server_default=func.now(),
    )

    files: Mapped[list[RepositoryFile]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan"
    )
    languages: Mapped[list[RepositoryLanguage]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan"
    )
    technologies: Mapped[list[RepositoryTechnology]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan"
    )
    dependencies: Mapped[list[RepositoryDependency]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan"
    )
    insights: Mapped[list[RepositoryInsight]] = relationship(
        back_populates="analysis", cascade="all, delete-orphan"
    )


class RepositoryFile(Base):
    """File or folder node from the repository's Git tree."""

    __tablename__ = "repository_files"
    __table_args__ = (
        UniqueConstraint("analysis_id", "path", name="uq_repository_files_analysis_path"),
        Index("ix_repository_files_analysis_category", "analysis_id", "category"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repository_analyses.id", ondelete="CASCADE"),
        nullable=False,
    )
    path: Mapped[str] = mapped_column(String(1000), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    node_type: Mapped[str] = mapped_column(String(16), nullable=False)  # blob | tree
    extension: Mapped[str | None] = mapped_column(String(50), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="other")
    is_important: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    skipped_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)

    analysis: Mapped[RepositoryAnalysis] = relationship(back_populates="files")


class RepositoryLanguage(Base):
    """Language byte counts and file distribution for an analysis."""

    __tablename__ = "repository_languages"
    __table_args__ = (
        UniqueConstraint("analysis_id", "name", name="uq_repository_languages_analysis_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repository_analyses.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    bytes_count: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    percentage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    file_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    analysis: Mapped[RepositoryAnalysis] = relationship(back_populates="languages")


class RepositoryTechnology(Base):
    """Detected framework, runtime, database, or build tool supported by manifest evidence."""

    __tablename__ = "repository_technologies"
    __table_args__ = (
        UniqueConstraint(
            "analysis_id",
            "name",
            "evidence_file",
            name="uq_repository_technologies_analysis_name_evidence",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repository_analyses.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    evidence_file: Mapped[str] = mapped_column(String(500), nullable=False)
    detection_method: Mapped[str] = mapped_column(String(100), nullable=False)
    confidence: Mapped[str] = mapped_column(String(32), nullable=False)

    analysis: Mapped[RepositoryAnalysis] = relationship(back_populates="technologies")


class RepositoryDependency(Base):
    """Parsed dependency entry from a supported package manifest."""

    __tablename__ = "repository_dependencies"
    __table_args__ = (
        Index("ix_repository_dependencies_analysis_ecosystem", "analysis_id", "ecosystem"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repository_analyses.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version_requirement: Mapped[str | None] = mapped_column(String(120), nullable=True)
    scope: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    ecosystem: Mapped[str] = mapped_column(String(60), nullable=False)
    source_manifest: Mapped[str] = mapped_column(String(500), nullable=False)

    analysis: Mapped[RepositoryAnalysis] = relationship(back_populates="dependencies")


class RepositoryInsight(Base):
    """Structural source-code insight extracted safely without executing code."""

    __tablename__ = "repository_insights"
    __table_args__ = (
        UniqueConstraint("analysis_id", "file_path", name="uq_repository_insights_analysis_path"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("repository_analyses.id", ondelete="CASCADE"),
        nullable=False,
    )
    file_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    language: Mapped[str] = mapped_column(String(60), nullable=False)
    imports: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    classes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    functions: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    methods: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    entry_points: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    constructs: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    relationships: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    analysis: Mapped[RepositoryAnalysis] = relationship(back_populates="insights")
