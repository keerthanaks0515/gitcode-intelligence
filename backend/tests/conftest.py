"""Pytest fixtures with strict TEST_DATABASE_URL != DATABASE_URL safety guard.

CI and normal test runs execute against a real PostgreSQL database provided by
TEST_DATABASE_URL. Offline SQLite execution is only enabled when explicitly
requested with ALLOW_SQLITE_TESTS=1 (never used in CI).
"""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import database_identity, get_settings, normalize_database_url
from app.db import session as db_session
from app.db.base import Base
from app.main import create_app


def assert_safe_test_database(test_url: str, app_url: str) -> None:
    """Refuse to run tests when TEST_DATABASE_URL identifies the same database as DATABASE_URL."""
    if not test_url.strip():
        raise pytest.UsageError(
            "TEST_DATABASE_URL must be set to a dedicated PostgreSQL test database."
        )
    if app_url.strip() and database_identity(test_url) == database_identity(app_url):
        raise pytest.UsageError(
            "REFUSING TO RUN TESTS: TEST_DATABASE_URL identifies the same database as DATABASE_URL."
        )


@pytest.fixture()
def test_database_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    app_url = os.getenv("DATABASE_URL", "").strip()
    env_test_url = os.getenv("TEST_DATABASE_URL", "").strip()

    if env_test_url:
        assert_safe_test_database(env_test_url, app_url)
        url = normalize_database_url(env_test_url)
    elif os.getenv("ALLOW_SQLITE_TESTS", "") == "1":
        db_file = tmp_path / "test_gitcode.db"
        url = f"sqlite:///{db_file.as_posix()}"
    else:
        raise pytest.UsageError(
            "TEST_DATABASE_URL is not set. Point TEST_DATABASE_URL to a dedicated PostgreSQL "
            "database (never DATABASE_URL). For offline smoke testing without PostgreSQL, "
            "explicitly set ALLOW_SQLITE_TESTS=1."
        )

    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("WRITES_ENABLED", "true")
    monkeypatch.setenv("APP_ENV", "test")
    get_settings.cache_clear()
    db_session.reset_engine()
    return url


@pytest.fixture()
def db_engine(test_database_url: str):
    kwargs: dict = {"future": True, "pool_pre_ping": True}
    if test_database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15}
    engine = create_engine(test_database_url, **kwargs)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    db_session.reset_engine()
    get_settings.cache_clear()


@pytest.fixture()
def session_factory(db_engine) -> sessionmaker[Session]:
    return sessionmaker(
        bind=db_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )


@pytest.fixture()
def client(
    db_engine, session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    monkeypatch.setattr(db_session, "_engine", db_engine)
    monkeypatch.setattr(db_session, "_session_factory", session_factory)

    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[db_session.get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
