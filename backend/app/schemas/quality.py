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

QualityFileMetricSort = Literal[
    "file_path",
    "complexity",
    "maintainability",
    "loc",
    "ruff_errors",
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
    reused_files_count: int = 0
    reanalyzed_files_count: int = 0
    skipped_files_count: int = 0
    failed_files_count: int = 0
    analyzer_versions: dict[str, str] = Field(default_factory=dict)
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
    analyzer_versions: dict[str, str] = Field(default_factory=dict)
    message: str


class QualityFileMetricResponse(BaseModel):
    """Per-file quantitative code quality metrics."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    run_id: UUID
    file_path: str
    language: str
    content_sha256: str
    loc: int | None = None
    lloc: int | None = None
    sloc: int | None = None
    functions_count: int | None = None
    classes_count: int | None = None
    cyclomatic_complexity_total: int | None = None
    cyclomatic_complexity_max: int | None = None
    complexity_grade: str | None = None
    maintainability_index: float | None = None
    ruff_error_count: int | None = None
    ruff_warning_count: int | None = None
    radon_version: str | None = None
    ruff_version: str | None = None
    analyzed_at: datetime


class QualityFileMetricsResponse(BaseModel):
    """Paginated per-file quality metrics response."""

    items: list[QualityFileMetricResponse] = Field(default_factory=list)
    total: int = 0
    limit: int = 50
    offset: int = 0
