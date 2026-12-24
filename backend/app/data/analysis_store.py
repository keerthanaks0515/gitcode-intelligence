"""Data-access module for Phase 2 repository analysis persistence."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.models.analysis import (
    RepositoryAnalysis,
    RepositoryDependency,
    RepositoryFile,
    RepositoryInsight,
    RepositoryLanguage,
    RepositoryTechnology,
)


def fetch_latest_analysis(db: Session, repository_id: UUID) -> RepositoryAnalysis | None:
    """Return the most recent analysis record for a repository."""
    return db.scalar(
        select(RepositoryAnalysis)
        .where(RepositoryAnalysis.repository_id == repository_id)
        .order_by(RepositoryAnalysis.created_at.desc(), RepositoryAnalysis.id.desc())
        .limit(1)
    )


def delete_analyses_for_repository(db: Session, repository_id: UUID) -> None:
    """Remove prior analysis records (cascading child rows) before a forced re-analysis."""
    db.execute(
        delete(RepositoryAnalysis).where(RepositoryAnalysis.repository_id == repository_id)
    )
    db.commit()


def create_analysis(db: Session, analysis: RepositoryAnalysis) -> RepositoryAnalysis:
    """Persist a new RepositoryAnalysis row."""
    db.add(analysis)
    db.commit()
    db.refresh(analysis)
    return analysis


def save_analysis_results(
    db: Session,
    analysis: RepositoryAnalysis,
    *,
    files: list[RepositoryFile],
    languages: list[RepositoryLanguage],
    technologies: list[RepositoryTechnology],
    dependencies: list[RepositoryDependency],
    insights: list[RepositoryInsight],
) -> RepositoryAnalysis:
    """Persist all child analysis artifacts and update the parent analysis atomically."""
    try:
        db.add(analysis)
        db.add_all(files)
        db.add_all(languages)
        db.add_all(technologies)
        db.add_all(dependencies)
        db.add_all(insights)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(analysis)
    return analysis


def mark_analysis_failed(
    db: Session,
    analysis: RepositoryAnalysis,
    *,
    error_message: str,
    completed_at,
) -> RepositoryAnalysis:
    """Persist failed status and safe error message."""
    analysis.status = "failed"
    analysis.error_message = error_message
    analysis.completed_at = completed_at
    db.add(analysis)
    db.commit()
    db.refresh(analysis)
    return analysis


def fetch_files(
    db: Session,
    analysis_id: UUID,
    *,
    category: str | None = None,
    extension: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> tuple[list[RepositoryFile], int]:
    """Query paginated repository files with optional category/extension filters."""
    filters = [RepositoryFile.analysis_id == analysis_id]
    if category:
        filters.append(RepositoryFile.category == category)
    if extension:
        ext = extension if extension.startswith(".") else f".{extension}"
        filters.append(RepositoryFile.extension == ext.lower())

    total = db.scalar(select(func.count()).select_from(RepositoryFile).where(*filters)) or 0
    rows = db.scalars(
        select(RepositoryFile)
        .where(*filters)
        .order_by(RepositoryFile.node_type.desc(), RepositoryFile.path.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def fetch_languages(db: Session, analysis_id: UUID) -> list[RepositoryLanguage]:
    """Return all detected languages ordered by byte count descending."""
    return list(
        db.scalars(
            select(RepositoryLanguage)
            .where(RepositoryLanguage.analysis_id == analysis_id)
            .order_by(RepositoryLanguage.bytes_count.desc(), RepositoryLanguage.file_count.desc())
        ).all()
    )


def fetch_technologies(db: Session, analysis_id: UUID) -> list[RepositoryTechnology]:
    """Return all detected technologies ordered by category and name."""
    return list(
        db.scalars(
            select(RepositoryTechnology)
            .where(RepositoryTechnology.analysis_id == analysis_id)
            .order_by(RepositoryTechnology.category.asc(), RepositoryTechnology.name.asc())
        ).all()
    )


def fetch_dependencies(
    db: Session,
    analysis_id: UUID,
    *,
    search: str | None = None,
    ecosystem: str | None = None,
    limit: int = 200,
    offset: int = 0,
) -> tuple[list[RepositoryDependency], int]:
    """Query paginated dependencies with optional search and ecosystem filters."""
    filters = [RepositoryDependency.analysis_id == analysis_id]
    if ecosystem:
        filters.append(RepositoryDependency.ecosystem == ecosystem.lower())
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        filters.append(
            or_(
                RepositoryDependency.name.ilike(pattern),
                RepositoryDependency.source_manifest.ilike(pattern),
            )
        )

    total = db.scalar(select(func.count()).select_from(RepositoryDependency).where(*filters)) or 0
    rows = db.scalars(
        select(RepositoryDependency)
        .where(*filters)
        .order_by(RepositoryDependency.ecosystem.asc(), RepositoryDependency.name.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def fetch_insights(
    db: Session,
    analysis_id: UUID,
    *,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[RepositoryInsight], int]:
    """Query paginated source-code insights."""
    filters = [RepositoryInsight.analysis_id == analysis_id]
    total = db.scalar(select(func.count()).select_from(RepositoryInsight).where(*filters)) or 0
    rows = db.scalars(
        select(RepositoryInsight)
        .where(*filters)
        .order_by(RepositoryInsight.file_path.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)
