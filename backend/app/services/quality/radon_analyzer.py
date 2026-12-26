"""Radon static Python complexity, maintainability, and raw metrics analyzer.

Analyzes source strings purely in memory using Radon's AST-based visitors.
Never executes repository source code.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError, version as pkg_version
from uuid import UUID

from app.core.config import get_settings
from app.models.quality import RepositoryQualityFinding
from app.services.quality.finding_service import (
    compute_finding_fingerprint,
    map_radon_cc_severity,
    map_radon_mi_severity,
    redact_sensitive_text,
)

logger = logging.getLogger(__name__)

RADON_TOOL_NAME = "radon"


def get_radon_version() -> str | None:
    """Return installed Radon package version, or None if unavailable."""
    try:
        return pkg_version("radon")
    except PackageNotFoundError:
        return None


def _cc_rank(complexity: int) -> str:
    if complexity <= 5:
        return "A"
    if complexity <= 10:
        return "B"
    if complexity <= 20:
        return "C"
    if complexity <= 30:
        return "D"
    if complexity <= 40:
        return "E"
    return "F"


@dataclass
class RadonFileResult:
    """Quantitative metrics and threshold findings extracted from one Python file."""

    file_path: str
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
    radon_version: str | None = None
    findings: list[RepositoryQualityFinding] = field(default_factory=list)
    error: str | None = None


class RadonAnalyzer:
    """In-memory Python complexity and maintainability analyzer."""

    name: str = RADON_TOOL_NAME
    category: str = "code_quality"

    def get_version(self) -> str | None:
        return get_radon_version()

    def analyze_source(
        self,
        *,
        repository_id: UUID,
        run_id: UUID,
        file_path: str,
        source: str,
        content_sha256: str,
    ) -> RadonFileResult:
        settings = get_settings()
        version = self.get_version()
        result = RadonFileResult(
            file_path=file_path,
            content_sha256=content_sha256,
            radon_version=version,
        )

        # Normalize invalid encoding surrogates without executing anything.
        safe_source = source.encode("utf-8", errors="replace").decode("utf-8", errors="replace")

        try:
            from radon.complexity import cc_visit
            from radon.metrics import mi_visit
            from radon.raw import analyze as raw_analyze
        except ImportError as exc:
            result.error = f"Radon library is not available: {exc.__class__.__name__}"
            return result

        # Empty / whitespace-only file: genuine zero raw metrics, no findings.
        if not safe_source.strip():
            result.loc = 0
            result.lloc = 0
            result.sloc = 0
            result.functions_count = 0
            result.classes_count = 0
            result.cyclomatic_complexity_total = 0
            result.cyclomatic_complexity_max = 0
            result.complexity_grade = "A"
            result.maintainability_index = 100.0
            return result

        # 1. Raw metrics
        try:
            raw = raw_analyze(safe_source)
            result.loc = int(raw.loc)
            result.lloc = int(raw.lloc)
            result.sloc = int(raw.sloc)
        except Exception as exc:
            result.error = redact_sensitive_text(
                f"Radon raw metric analysis failed ({exc.__class__.__name__})."
            )
            return result

        # 2. Cyclomatic complexity
        try:
            blocks = cc_visit(safe_source)
        except (SyntaxError, ValueError, TypeError) as exc:
            result.error = redact_sensitive_text(
                f"Radon complexity analysis failed ({exc.__class__.__name__})."
            )
            return result

        functions_count = 0
        classes_count = 0
        cc_total = 0
        cc_max = 0

        for block in blocks:
            block_type = block.__class__.__name__.lower()
            complexity = int(getattr(block, "complexity", 0))
            if block_type == "class":
                classes_count += 1
            else:
                functions_count += 1
                cc_total += complexity
                if complexity > cc_max:
                    cc_max = complexity

            severity = map_radon_cc_severity(
                complexity,
                high_threshold=settings.quality_cc_high_threshold,
                medium_threshold=settings.quality_cc_medium_threshold,
            )
            if severity is not None and block_type != "class":
                block_name = str(getattr(block, "name", "unknown"))
                classname = getattr(block, "classname", None)
                symbol_name = f"{classname}.{block_name}" if classname else block_name
                start_line = int(getattr(block, "lineno", 1))
                end_line = int(getattr(block, "endline", start_line))
                rank = _cc_rank(complexity)
                rule_id = f"RADON-CC-{rank}"
                fp = compute_finding_fingerprint(
                    tool=RADON_TOOL_NAME,
                    rule_id=rule_id,
                    file_path=file_path,
                    symbol_or_anchor=symbol_name,
                    start_line=start_line,
                )
                result.findings.append(
                    RepositoryQualityFinding(
                        repository_id=repository_id,
                        run_id=run_id,
                        category="code_quality",
                        severity=severity,
                        rule_id=rule_id,
                        tool=RADON_TOOL_NAME,
                        file_path=file_path,
                        start_line=start_line,
                        end_line=end_line,
                        title=f"High cyclomatic complexity in '{symbol_name}' (CC={complexity}, grade {rank})",
                        description=(
                            f"Function or method '{symbol_name}' has cyclomatic complexity {complexity} "
                            f"(grade {rank}), exceeding configured threshold."
                        ),
                        evidence=redact_sensitive_text(
                            f"symbol={symbol_name}, complexity={complexity}, grade={rank}"
                        ),
                        remediation="Refactor into smaller, cohesive functions with fewer branches.",
                        confidence="high",
                        content_hash=content_sha256,
                        fingerprint=fp,
                    )
                )

        result.functions_count = functions_count
        result.classes_count = classes_count
        result.cyclomatic_complexity_total = cc_total
        result.cyclomatic_complexity_max = cc_max
        result.complexity_grade = _cc_rank(cc_max)

        # 3. Maintainability Index
        try:
            mi_score = float(mi_visit(safe_source, multi=True))
            mi_score = max(0.0, min(100.0, round(mi_score, 2)))
            result.maintainability_index = mi_score

            mi_severity = map_radon_mi_severity(
                mi_score,
                high_threshold=settings.quality_mi_high_threshold,
                medium_threshold=settings.quality_mi_medium_threshold,
            )
            if mi_severity is not None:
                rule_id = "RADON-MI-LOW"
                fp = compute_finding_fingerprint(
                    tool=RADON_TOOL_NAME,
                    rule_id=rule_id,
                    file_path=file_path,
                    symbol_or_anchor="module-mi",
                )
                result.findings.append(
                    RepositoryQualityFinding(
                        repository_id=repository_id,
                        run_id=run_id,
                        category="code_quality",
                        severity=mi_severity,
                        rule_id=rule_id,
                        tool=RADON_TOOL_NAME,
                        file_path=file_path,
                        start_line=1,
                        end_line=result.loc or 1,
                        title=f"Low maintainability index ({mi_score:.1f}/100)",
                        description=(
                            f"File '{file_path}' has a Radon Maintainability Index of {mi_score:.2f}, "
                            "indicating elevated maintenance effort."
                        ),
                        evidence=redact_sensitive_text(f"maintainability_index={mi_score:.2f}"),
                        remediation="Reduce function complexity, module size, and nesting depth.",
                        confidence="high",
                        content_hash=content_sha256,
                        fingerprint=fp,
                    )
                )
        except Exception as exc:
            logger.debug("Maintainability index unavailable for %s: %s", file_path, exc.__class__.__name__)
            result.maintainability_index = None

        return result
