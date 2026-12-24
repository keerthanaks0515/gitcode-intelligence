"""Snapshot management and deterministic SHA-256 file fingerprinting."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from app.services.analysis.file_analyzer import AnalyzedTreeNode

ANALYSIS_VERSION = "3.0.0"


@dataclass(frozen=True)
class SnapshotFileRecord:
    """In-memory file representation ready for snapshot persistence and comparison."""

    file_path: str
    file_extension: str | None
    file_category: str
    file_size: int | None
    content_sha256: str
    last_commit_sha: str | None
    is_binary: bool = False
    skipped_reason: str | None = None


def deterministic_fallback_sha256(
    *,
    file_path: str,
    git_blob_sha: str | None,
    file_size: int | None,
) -> str:
    """Derive a deterministic 64-char SHA-256 fingerprint when raw bytes are not downloaded."""
    payload = f"tree-entry:{file_path}:{git_blob_sha or 'none'}:{file_size if file_size is not None else 'none'}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_snapshot_file_records(
    nodes: list[AnalyzedTreeNode],
    tree_entries: list[dict[str, Any]],
    raw_hashes: dict[str, str],
    commit_sha: str | None,
) -> list[SnapshotFileRecord]:
    """Build SnapshotFileRecord entries for all non-excluded files in the tree."""
    git_sha_by_path: dict[str, str] = {}
    for entry in tree_entries:
        p = str(entry.get("path") or "").strip().lstrip("/")
        sha = entry.get("sha")
        if p and isinstance(sha, str) and sha:
            git_sha_by_path[p] = sha

    records: list[SnapshotFileRecord] = []
    for node in nodes:
        if node.node_type != "blob":
            continue
        content_hash = raw_hashes.get(node.path) or deterministic_fallback_sha256(
            file_path=node.path,
            git_blob_sha=git_sha_by_path.get(node.path),
            file_size=node.size_bytes,
        )
        records.append(
            SnapshotFileRecord(
                file_path=node.path,
                file_extension=node.extension,
                file_category=node.category,
                file_size=node.size_bytes,
                content_sha256=content_hash,
                last_commit_sha=commit_sha,
                is_binary=False,
                skipped_reason=node.skipped_reason,
            )
        )
    return records
