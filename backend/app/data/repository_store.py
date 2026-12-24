"""Data-access module for repository persistence queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.repository import Repository


def check_repositories_table_queryable(db: Session) -> None:
    """Verify the database connection and repositories table are queryable."""
    db.execute(select(Repository.id).limit(1)).first()


def insert_repository(db: Session, repository: Repository) -> Repository:
    """Insert and commit a Repository entity, refreshing DB-populated defaults."""
    db.add(repository)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(repository)
    return repository


def fetch_repositories(
    db: Session,
    *,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Repository], int]:
    """Query repositories ordered by created_at DESC, id ASC along with total count."""
    total = db.scalar(select(func.count()).select_from(Repository)) or 0
    rows = db.scalars(
        select(Repository)
        .order_by(Repository.created_at.desc(), Repository.id.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total)


def fetch_repository_by_id(db: Session, repository_id: UUID) -> Repository | None:
    """Retrieve a single repository record by primary key UUID."""
    return db.get(Repository, repository_id)
