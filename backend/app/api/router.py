"""Top-level API router aggregating v1 endpoints."""

from fastapi import APIRouter

from app.api.v1 import ai, analyses, github, graph, health, incremental, quality, repositories

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(repositories.router)
api_v1_router.include_router(analyses.router)
api_v1_router.include_router(incremental.router)
api_v1_router.include_router(ai.router)
api_v1_router.include_router(graph.router)
api_v1_router.include_router(quality.router)
api_v1_router.include_router(github.router)
