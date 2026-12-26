"""Safe isolated Ruff lint analyzer running on vetted Python files only.

Mandatory safety invariants:
- ``subprocess.run`` with argument list and ``shell=False``
- ``--isolated`` (never loads untrusted repository ruff.toml/pyproject.toml)
- ``--no-fix`` and ``--no-cache`` (strictly read-only)
- Strict timeout enforced via ``QUALITY_RUFF_TIMEOUT_SECONDS``
- ``tempfile.TemporaryDirectory`` cleaned up unconditionally
- Path traversal and symlink checks before writing temp files
- Diagnostic messages redacted before persistence
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from uuid import UUID

from app.core.config import get_settings
from app.models.quality import RepositoryQualityFinding
from app.services.quality.finding_service import (
    compute_finding_fingerprint,
    map_ruff_severity,
    redact_sensitive_text,
)

logger = logging.getLogger(__name__)

RUFF_TOOL_NAME = "ruff"


def _resolve_ruff_executable() -> str | None:
    return shutil.which("ruff")


def get_ruff_version() -> str | None:
    """Return installed Ruff CLI version safely, or None if unavailable."""
    exe = _resolve_ruff_executable()
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [exe, "--version"],
            shell=False,
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            parts = proc.stdout.strip().split()
            return parts[1] if len(parts) >= 2 else parts[0]
    except (subprocess.SubprocessError, OSError):
        return None
    return None


def _is_safe_relative_python_path(rel_path: str) -> bool:
    if not rel_path or "\\" in rel_path or rel_path.startswith("/"):
        return False
    posix = PurePosixPath(rel_path)
    if posix.is_absolute() or ".." in posix.parts:
        return False
    if posix.suffix.lower() != ".py":
        return False
    return True


@dataclass
class RuffFileResult:
    """Ruff lint diagnostic counts and findings for a single Python file."""

    file_path: str
    error_count: int | None = None
    warning_count: int | None = None
    ruff_version: str | None = None
    findings: list[RepositoryQualityFinding] = field(default_factory=list)
    error: str | None = None


class RuffAnalyzer:
    """Runs Ruff safely against vetted Python files in an isolated temp directory."""

    name: str = RUFF_TOOL_NAME
    category: str = "code_quality"

    def get_version(self) -> str | None:
        return get_ruff_version()

    def analyze_files(
        self,
        *,
        repository_id: UUID,
        run_id: UUID,
        files: dict[str, str],
        hashes: dict[str, str],
    ) -> tuple[dict[str, RuffFileResult], str | None]:
        """Run Ruff on a batch of Python files and return (results_by_path, global_error)."""
        results: dict[str, RuffFileResult] = {}
        if not files:
            return results, None

        exe = _resolve_ruff_executable()
        if not exe:
            msg = "Ruff executable is not installed in this environment."
            for path in files:
                results[path] = RuffFileResult(file_path=path, error=msg)
            return results, msg

        version = get_ruff_version()
        timeout_sec = get_settings().quality_ruff_timeout_seconds

        # Write vetted files into an isolated temporary directory.
        safe_paths: dict[str, Path] = {}
        with tempfile.TemporaryDirectory(prefix="gitcode_ruff_") as tmpdir:
            root = Path(tmpdir).resolve()
            for rel_path, source in files.items():
                if not _is_safe_relative_python_path(rel_path):
                    continue
                target = (root / rel_path).resolve()
                if root not in target.parents:
                    continue
                if target.is_symlink():
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(source, encoding="utf-8", errors="replace")
                safe_paths[rel_path] = target

            if not safe_paths:
                return results, None

            # Initialize baseline zero counts for every vetted file (only once Ruff succeeds).
            cmd = [
                exe,
                "check",
                "--isolated",
                "--no-fix",
                "--no-cache",
                "--output-format=json",
                str(root),
            ]
            try:
                proc = subprocess.run(
                    cmd,
                    shell=False,
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                    cwd=str(root),
                    check=False,
                )
            except subprocess.TimeoutExpired:
                msg = f"Ruff execution timed out after {timeout_sec:.0f}s."
                for path in safe_paths:
                    results[path] = RuffFileResult(
                        file_path=path, ruff_version=version, error=msg
                    )
                return results, msg
            except (subprocess.SubprocessError, OSError) as exc:
                msg = redact_sensitive_text(
                    f"Ruff execution failed ({exc.__class__.__name__})."
                ) or "Ruff execution failed."
                for path in safe_paths:
                    results[path] = RuffFileResult(
                        file_path=path, ruff_version=version, error=msg
                    )
                return results, msg

            # Exit code 0 = clean, 1 = diagnostics found, >=2 = execution/config error.
            if proc.returncode not in (0, 1):
                msg = redact_sensitive_text(
                    f"Ruff exited with error status {proc.returncode}."
                ) or "Ruff execution failed."
                for path in safe_paths:
                    results[path] = RuffFileResult(
                        file_path=path, ruff_version=version, error=msg
                    )
                return results, msg

            raw_stdout = proc.stdout.strip()
            diagnostics: list[dict] = []
            if raw_stdout:
                try:
                    parsed = json.loads(raw_stdout)
                    if not isinstance(parsed, list):
                        raise ValueError("Expected JSON array from Ruff.")
                    diagnostics = [item for item in parsed if isinstance(item, dict)]
                except (ValueError, json.JSONDecodeError):
                    msg = "Ruff returned malformed JSON output."
                    for path in safe_paths:
                        results[path] = RuffFileResult(
                            file_path=path, ruff_version=version, error=msg
                        )
                    return results, msg

            # Build reverse lookup from resolved path -> relative repository path.
            rel_by_abs = {p.resolve(): rel for rel, p in safe_paths.items()}
            for rel in safe_paths:
                results[rel] = RuffFileResult(
                    file_path=rel,
                    error_count=0,
                    warning_count=0,
                    ruff_version=version,
                )

            for diag in diagnostics:
                filename = diag.get("filename")
                if not isinstance(filename, str):
                    continue
                abs_diag_path = Path(filename).resolve()
                rel_path = rel_by_abs.get(abs_diag_path)
                if rel_path is None:
                    continue

                rule_code = str(diag.get("code") or "RUFF")
                raw_message = str(diag.get("message") or "Ruff lint diagnostic.")
                safe_message = redact_sensitive_text(raw_message) or "Ruff lint diagnostic."
                location = diag.get("location") or {}
                end_location = diag.get("end_location") or {}
                start_line = int(location.get("row", 1)) if isinstance(location, dict) else 1
                end_line = (
                    int(end_location.get("row", start_line))
                    if isinstance(end_location, dict)
                    else start_line
                )
                severity = map_ruff_severity(rule_code)
                fix_available = bool(diag.get("fix"))

                entry = results[rel_path]
                if severity in {"critical", "high"}:
                    entry.error_count = (entry.error_count or 0) + 1
                else:
                    entry.warning_count = (entry.warning_count or 0) + 1

                fp = compute_finding_fingerprint(
                    tool=RUFF_TOOL_NAME,
                    rule_id=rule_code,
                    file_path=rel_path,
                    symbol_or_anchor=f"L{start_line}:{rule_code}",
                    start_line=start_line,
                )
                entry.findings.append(
                    RepositoryQualityFinding(
                        repository_id=repository_id,
                        run_id=run_id,
                        category="code_quality",
                        severity=severity,
                        rule_id=rule_code,
                        tool=RUFF_TOOL_NAME,
                        file_path=rel_path,
                        start_line=start_line,
                        end_line=end_line,
                        title=f"{rule_code}: {safe_message[:120]}",
                        description=safe_message,
                        evidence=redact_sensitive_text(
                            f"rule={rule_code}, line={start_line}, fix_available={fix_available}"
                        ),
                        remediation=(
                            "Apply the recommended Ruff fix or update code to satisfy this rule."
                            if fix_available
                            else "Review the flagged line and refactor to resolve this diagnostic."
                        ),
                        confidence="high",
                        content_hash=hashes.get(rel_path),
                        fingerprint=fp,
                    )
                )

        return results, None
