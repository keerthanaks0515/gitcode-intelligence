"""Health (liveness) and database readiness endpoints."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Response, status
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.exceptions import DatabaseUnavailableError
from app.data import repository_store
from app.db.session import get_session_factory
from app.schemas.health import LivenessResponse, ReadinessResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["Health"])


@router.get(
    "/live",
    response_model=LivenessResponse,
    summary="API liveness probe",
)
def get_liveness() -> LivenessResponse:
    """Return service liveness metadata without touching the database."""
    settings = get_settings()
    return LivenessResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
    summary="Database readiness probe",
)
def get_readiness(response: Response) -> ReadinessResponse:
    """Verify the repositories table is queryable; return 503 when unavailable."""
    timestamp = datetime.now(timezone.utc)
    try:
        session_factory = get_session_factory()
        with session_factory() as db:
            repository_store.check_repositories_table_queryable(db)
    except DatabaseUnavailableError:
        logger.warning("Readiness check failed: database is not configured.")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(
            status="not_ready",
            database="unavailable",
            timestamp=timestamp,
        )
    except SQLAlchemyError as exc:
        logger.warning("Readiness check failed: %s", exc.__class__.__name__)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(
            status="not_ready",
            database="unavailable",
            timestamp=timestamp,
        )
    except Exception as exc:
        logger.error("Unexpected error during readiness check: %s", exc.__class__.__name__)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessResponse(
            status="not_ready",
            database="unavailable",
            timestamp=timestamp,
        )

    return ReadinessResponse(
        status="ready",
        database="connected",
        timestamp=timestamp,
    )
