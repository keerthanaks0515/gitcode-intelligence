"""FastAPI application entrypoint and production SPA static serving."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.responses import Response

from app.api.router import api_v1_router
from app.core.config import get_settings
from app.core.exceptions import error_response, register_exception_handlers
from app.db.session import reset_engine


def _configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    _configure_logging(settings.log_level)
    logging.getLogger(__name__).info(
        "Starting %s (env=%s, writes_enabled=%s)",
        settings.app_name,
        settings.app_env,
        settings.writes_enabled,
    )
    yield
    reset_engine()
    logging.getLogger(__name__).info("Shutdown complete.")


def _resolve_static_file(static_dir: Path, request_path: str) -> Path | None:
    """Safely resolve a requested asset path strictly inside static_dir."""
    if not request_path:
        return None
    candidate = (static_dir / request_path).resolve()
    try:
        candidate.relative_to(static_dir)
    except ValueError:
        return None
    if candidate.is_file():
        return candidate
    return None


def _mount_spa_routes(app: FastAPI, static_dir: Path | None) -> None:
    """Serve built React assets and SPA fallback while keeping unknown /api paths JSON 404."""
    index_file = (static_dir / "index.html") if static_dir is not None else None
    has_spa = bool(index_file and index_file.is_file())

    @app.api_route(
        "/api",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
        include_in_schema=False,
    )
    @app.api_route(
        "/api/{full_path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
        include_in_schema=False,
    )
    async def api_not_found(_request: Request, full_path: str = "") -> JSONResponse:
        return error_response(
            status_code=404,
            code="NOT_FOUND",
            message="The requested API endpoint does not exist.",
        )

    if has_spa and static_dir is not None and index_file is not None:

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str) -> Response:
            # Extra safety guard: never serve index.html for /api paths.
            if full_path == "api" or full_path.startswith("api/"):
                return error_response(
                    status_code=404,
                    code="NOT_FOUND",
                    message="The requested API endpoint does not exist.",
                )
            asset = _resolve_static_file(static_dir, full_path)
            if asset is not None:
                return FileResponse(asset)
            return FileResponse(index_file)
    else:

        @app.get("/", tags=["Root"], summary="Service root metadata")
        def root() -> dict[str, str]:
            settings = get_settings()
            return {
                "service": settings.app_name,
                "version": "0.1.0",
                "docs": "/docs",
                "live": f"{settings.api_v1_prefix}/health/live",
                "ready": f"{settings.api_v1_prefix}/health/ready",
            }


def create_app() -> FastAPI:
    """Application factory creating a configured FastAPI instance."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description=(
            "Phase 1 modular monolith API for GitCode Intelligence. "
            "Provides liveness/readiness probes and normalized GitHub repository registration."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    register_exception_handlers(app)
    app.include_router(api_v1_router, prefix=settings.api_v1_prefix)
    _mount_spa_routes(app, settings.resolved_static_dir)

    return app


app = create_app()
