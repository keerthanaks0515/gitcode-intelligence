"""Pydantic v2 schemas for Phase 6.1 quality analysis foundation."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

QualityRunStatus = Literal[
    "pending",
    "running",
    "completed",
    "completed_with_warnings",
    "failed",
]

QualityCategory = Literal[
    "code_quality",
    "security",
    "technical_debt",
    "architecture",
]

QualitySeverity = Literal[
    "critical",
    "high",
    "medium",
    "low",
    "info",
]


class QualityRunCreate(BaseModel):
    """Request payload for starting a quality analysis run (strictly no unknown fields)."""

    model_config = ConfigDict(extra="forbid")


class QualityRunResponse(BaseModel):
    """Full public representation of a quality analysis run."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    status: QualityRunStatus
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    partial: bool = False
    created_at: datetime
    updated_at: datetime


class QualityRunSummary(BaseModel):
    """Run summary enriched with finding counts (no composite score in Phase 6.1)."""

    run: QualityRunResponse
    total_findings: int = 0
    counts_by_severity: dict[str, int] = Field(default_factory=dict)
    counts_by_category: dict[str, int] = Field(default_factory=dict)


class QualityRunListResponse(BaseModel):
    """Paginated list of quality analysis runs."""

    items: list[QualityRunResponse] = Field(default_factory=list)
    total: int = 0
    limit: int = 20
    offset: int = 0


class QualityFindingResponse(BaseModel):
    """Public representation of a normalized quality finding (sanitized evidence only)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    run_id: UUID
    category: QualityCategory
    severity: QualitySeverity
    rule_id: str | None = None
    tool: str | None = None
    file_path: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    title: str
    description: str
    evidence: str | None = None
    remediation: str | None = None
    confidence: str | None = None
    content_hash: str | None = None
    fingerprint: str
    created_at: datetime


class QualityFindingsResponse(BaseModel):
    """Paginated list of quality findings."""

    items: list[QualityFindingResponse] = Field(default_factory=list)
    total: int = 0
    limit: int = 50
    offset: int = 0


class QualityStatusResponse(BaseModel):
    """Latest quality analysis status for a repository."""

    repository_id: UUID
    has_runs: bool = False
    latest_run: QualityRunSummary | None = None
    analyzers_registered: int = 0
    message: str
