"""Finding normalization, secret redaction, severity mapping, and stable fingerprinting.

Important distinction:
- ``content_hash`` (SHA-256) identifies a file version and drives incremental cache reuse.
- ``fingerprint`` identifies a logical issue across file revisions where practical
  (derived from tool, rule_id, file_path, symbol/anchor, and line bucket/message rather
  than content_hash).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from uuid import UUID

from app.models.quality import RepositoryQualityFinding

_MAX_TEXT_LENGTH = 500
_SECRET_ASSIGN_RE = re.compile(
    r"(?i)(api[_-]?key|token|secret|password|passwd|authorization|bearer|private[_-]?key)"
    r"(\s*[:=]\s*)(['\"]?)([^\s,;'\"]+)\3"
)
_KNOWN_KEY_RE = re.compile(
    r"(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AIza[0-9A-Za-z\-_]{20,}|"
    r"AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9\-_]{16,})"
)


def redact_sensitive_text(text: str | None, *, max_length: int = _MAX_TEXT_LENGTH) -> str | None:
    """Collapse control whitespace, mask secret-like tokens, and bound output length."""
    if text is None:
        return None
    cleaned = " ".join(text.split())
    cleaned = _SECRET_ASSIGN_RE.sub(r"\1\2[REDACTED]", cleaned)
    cleaned = _KNOWN_KEY_RE.sub("[REDACTED_KEY]", cleaned)
    if len(cleaned) > max_length:
        return cleaned[: max_length - 3] + "..."
    return cleaned


def compute_finding_fingerprint(
    *,
    tool: str,
    rule_id: str,
    file_path: str,
    symbol_or_anchor: str | None = None,
    start_line: int | None = None,
) -> str:
    """Generate a deterministic, revision-independent finding identity (SHA-256 prefix)."""
    anchor = (symbol_or_anchor or "").strip().lower()
    if not anchor and start_line is not None:
        anchor = f"L{start_line}"
    raw_key = f"{tool.lower()}:{rule_id.upper()}:{file_path}:{anchor}"
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:40]


def map_radon_cc_severity(
    complexity: int,
    *,
    high_threshold: int = 21,
    medium_threshold: int = 11,
) -> str | None:
    """Map cyclomatic complexity to a finding severity, or None when below threshold."""
    if complexity >= high_threshold:
        return "high"
    if complexity >= medium_threshold:
        return "medium"
    return None


def map_radon_mi_severity(
    mi_score: float,
    *,
    high_threshold: float = 20.0,
    medium_threshold: float = 50.0,
) -> str | None:
    """Map Maintainability Index (0–100) to a finding severity, or None when acceptable."""
    if mi_score < high_threshold:
        return "high"
    if mi_score < medium_threshold:
        return "medium"
    return None


def map_ruff_severity(rule_code: str | None) -> str:
    """Map a Ruff rule code to a normalized Phase 6 severity value."""
    code = (rule_code or "").strip().upper()
    if not code:
        return "info"
    if code.startswith("E9") or code in {"F821", "F822", "F823", "F632", "F634"}:
        return "high"
    if code.startswith(("F", "B", "S", "BLE", "PLE", "PLR")):
        return "medium"
    if code.startswith(("E", "W", "I", "N", "UP", "SIM", "C")):
        return "low"
    return "info"


def deduplicate_findings(
    findings: Iterable[RepositoryQualityFinding],
) -> list[RepositoryQualityFinding]:
    """Deduplicate findings within a single run by fingerprint (preserving first occurrence)."""
    seen: set[str] = set()
    unique: list[RepositoryQualityFinding] = []
    for item in findings:
        if item.fingerprint in seen:
            continue
        seen.add(item.fingerprint)
        unique.append(item)
    return unique


def clone_findings_for_run(
    cached_findings: Iterable[RepositoryQualityFinding],
    *,
    repository_id: UUID,
    run_id: UUID,
) -> list[RepositoryQualityFinding]:
    """Clone cached findings into a new run strictly scoped to repository_id."""
    cloned: list[RepositoryQualityFinding] = []
    for src in cached_findings:
        if src.repository_id != repository_id:
            continue
        cloned.append(
            RepositoryQualityFinding(
                repository_id=repository_id,
                run_id=run_id,
                category=src.category,
                severity=src.severity,
                rule_id=src.rule_id,
                tool=src.tool,
                file_path=src.file_path,
                start_line=src.start_line,
                end_line=src.end_line,
                title=src.title,
                description=src.description,
                evidence=redact_sensitive_text(src.evidence),
                remediation=src.remediation,
                confidence=src.confidence,
                content_hash=src.content_hash,
                fingerprint=src.fingerprint,
            )
        )
    return deduplicate_findings(cloned)
