"""Top-level API router aggregating v1 endpoints."""

from fastapi import APIRouter

from app.api.v1 import analyses, github, health, repositories

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(repositories.router)
api_v1_router.include_router(analyses.router)
api_v1_router.include_router(github.router)
