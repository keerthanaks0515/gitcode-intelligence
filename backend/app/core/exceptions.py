"""Application exceptions and uniform FastAPI JSON error handlers."""

from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base structured application error."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "INTERNAL_SERVER_ERROR",
        status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class ValidationError(AppError):
    """Raised when domain validation fails."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="VALIDATION_ERROR", status_code=422)


class WritesDisabledError(AppError):
    """Raised when write operations are disabled by configuration."""

    def __init__(
        self,
        message: str = "Repository registration is currently disabled.",
    ) -> None:
        super().__init__(
            message,
            code="WRITES_DISABLED",
            status_code=status.HTTP_403_FORBIDDEN,
        )


class ConflictError(AppError):
    """Raised when a resource conflicts with an existing record."""

    def __init__(self, message: str, *, code: str = "DUPLICATE_REPOSITORY") -> None:
        super().__init__(
            message,
            code=code,
            status_code=status.HTTP_409_CONFLICT,
        )


class NotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            code="NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        )


class DatabaseUnavailableError(AppError):
    """Raised when the database is unconfigured or unreachable."""

    def __init__(
        self,
        message: str = "Database is currently unavailable.",
    ) -> None:
        super().__init__(
            message,
            code="DATABASE_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class RateLimitError(AppError):
    """Raised when an upstream public API rate limit is reached."""

    def __init__(
        self,
        message: str = "GitHub API rate limit exceeded. Please try again later.",
        *,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(
            message,
            code="RATE_LIMIT_EXCEEDED",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )
        self.retry_after_seconds = retry_after_seconds


class ExternalServiceError(AppError):
    """Raised when an upstream external API is unavailable or returns an unexpected error."""

    def __init__(
        self,
        message: str = "Unable to retrieve repository metadata from GitHub.",
    ) -> None:
        super().__init__(
            message,
            code="EXTERNAL_SERVICE_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class AIConfigurationError(AppError):
    """Raised when AI features are disabled or provider credentials are missing."""

    def __init__(
        self,
        message: str = "AI assistant is not configured. Set AI_ENABLED=true and a valid provider API key.",
    ) -> None:
        super().__init__(
            message,
            code="AI_NOT_CONFIGURED",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


def error_response(*, status_code: int, code: str, message: str) -> JSONResponse:
    """Build the standardized JSON error payload without leaking internal details."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
            }
        },
    )


def _http_status_to_code(status_code: int) -> str:
    mapping = {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        409: "CONFLICT",
        422: "VALIDATION_ERROR",
        503: "SERVICE_UNAVAILABLE",
    }
    return mapping.get(status_code, "HTTP_ERROR")


def register_exception_handlers(app: FastAPI) -> None:
    """Register consistent JSON exception handlers on the FastAPI application."""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        if exc.status_code >= 500:
            logger.error("Application error [%s]: %s", exc.code, exc.message)
        return error_response(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Return only a safe summary message without echoing potentially huge/raw inputs.
        first_error = exc.errors()[0] if exc.errors() else None
        raw_msg = str(first_error.get("msg", "")) if first_error else ""
        if raw_msg.startswith("Value error, "):
            raw_msg = raw_msg[len("Value error, ") :]
        safe_message = raw_msg if raw_msg and len(raw_msg) <= 200 else "Request validation failed."
        return error_response(
            status_code=422,
            code="VALIDATION_ERROR",
            message=safe_message,
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
        safe_message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return error_response(
            status_code=exc.status_code,
            code=_http_status_to_code(exc.status_code),
            message=safe_message,
        )

    @app.exception_handler(SQLAlchemyError)
    async def handle_sqlalchemy_error(_request: Request, exc: SQLAlchemyError) -> JSONResponse:
        # Log exception class name only to avoid leaking connection strings or SQL parameters.
        logger.error("Database error encountered: %s", exc.__class__.__name__)
        return error_response(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="DATABASE_UNAVAILABLE",
            message="The database is currently unavailable.",
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled server exception: %s", exc.__class__.__name__)
        return error_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal server error occurred.",
        )
