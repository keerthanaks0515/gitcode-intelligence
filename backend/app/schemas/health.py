"""Pydantic schemas for liveness and readiness endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class LivenessResponse(BaseModel):
    """Liveness response (does not check the database)."""

    status: Literal["ok"]
    service: str
    environment: str
    timestamp: datetime


class ReadinessResponse(BaseModel):
    """Readiness response confirming the repositories table is queryable."""

    status: Literal["ready", "not_ready"]
    database: Literal["connected", "unavailable"]
    timestamp: datetime
