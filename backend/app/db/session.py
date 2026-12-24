"""Synchronous SQLAlchemy 2 engine and session management."""

from __future__ import annotations

import logging
from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.exceptions import DatabaseUnavailableError

logger = logging.getLogger(__name__)

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _build_engine_kwargs(database_url: str) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "pool_pre_ping": True,
        "future": True,
    }
    if database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["pool_size"] = 5
        kwargs["max_overflow"] = 10
    return kwargs


def get_engine() -> Engine:
    """Lazily create and return the shared SQLAlchemy engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        if not settings.is_database_configured:
            raise DatabaseUnavailableError(
                "Database connection is not configured."
            )
        _engine = create_engine(
            settings.database_url,
            **_build_engine_kwargs(settings.database_url),
        )
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the SQLAlchemy sessionmaker bound to the active engine."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )
    return _session_factory


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a synchronous database session per request."""
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def reset_engine() -> None:
    """Dispose and clear cached engine/sessionmaker."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None
