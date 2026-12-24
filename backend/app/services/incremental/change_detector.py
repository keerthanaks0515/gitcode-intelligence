"""Deterministic hash-based file change detection engine."""

from __future__ import annotations

from dataclasses import dataclass

from app.services.incremental.snapshot_service import SnapshotFileRecord


@dataclass(frozen=True)
class DetectedFileChange:
    """Represents a single file's diff between previous and current snapshots."""

    file_path: str
    previous_path: str | None
    change_type: str  # ADDED | MODIFIED | DELETED | UNCHANGED
    is_renamed: bool
    old_sha256: str | None
    new_sha256: str | None


@dataclass(frozen=True)
class ChangeDetectionResult:
    """Complete diff summary between two repository snapshots."""

    changes: list[DetectedFileChange]
    added_count: int
    modified_count: int
    deleted_count: int
    unchanged_count: int
    renamed_count: int


def detect_file_changes(
    previous_files: dict[str, SnapshotFileRecord],
    current_files: dict[str, SnapshotFileRecord],
) -> ChangeDetectionResult:
    """Compare previous and current snapshots strictly using SHA-256 content hashes.

    - Path only in current -> ADDED
    - Path in both with different SHA-256 -> MODIFIED
    - Path only in previous -> DELETED
    - Path in both with identical SHA-256 -> UNCHANGED
    - Rename detection matches DELETED and ADDED files with identical content hashes
      while preserving both underlying records.
    """
    prev_paths = set(previous_files.keys())
    curr_paths = set(current_files.keys())

    added_paths = sorted(curr_paths - prev_paths)
    deleted_paths = sorted(prev_paths - curr_paths)
    common_paths = sorted(prev_paths & curr_paths)

    # Identify likely renames by matching identical content hashes between deleted and added files.
    deleted_by_hash: dict[str, list[str]] = {}
    for del_path in deleted_paths:
        h = previous_files[del_path].content_sha256
        deleted_by_hash.setdefault(h, []).append(del_path)

    rename_origin_for_added: dict[str, str] = {}
    renamed_deleted_paths: set[str] = set()
    for add_path in added_paths:
        h = current_files[add_path].content_sha256
        candidates = deleted_by_hash.get(h)
        if candidates:
            origin_path = candidates.pop(0)
            rename_origin_for_added[add_path] = origin_path
            renamed_deleted_paths.add(origin_path)

    changes: list[DetectedFileChange] = []
    added_count = 0
    modified_count = 0
    deleted_count = 0
    unchanged_count = 0
    renamed_count = len(rename_origin_for_added)

    for path in added_paths:
        added_count += 1
        origin = rename_origin_for_added.get(path)
        changes.append(
            DetectedFileChange(
                file_path=path,
                previous_path=origin,
                change_type="ADDED",
                is_renamed=origin is not None,
                old_sha256=previous_files[origin].content_sha256 if origin else None,
                new_sha256=current_files[path].content_sha256,
            )
        )

    for path in common_paths:
        old_hash = previous_files[path].content_sha256
        new_hash = current_files[path].content_sha256
        if old_hash != new_hash:
            modified_count += 1
            changes.append(
                DetectedFileChange(
                    file_path=path,
                    previous_path=None,
                    change_type="MODIFIED",
                    is_renamed=False,
                    old_sha256=old_hash,
                    new_sha256=new_hash,
                )
            )
        else:
            unchanged_count += 1
            changes.append(
                DetectedFileChange(
                    file_path=path,
                    previous_path=None,
                    change_type="UNCHANGED",
                    is_renamed=False,
                    old_sha256=old_hash,
                    new_sha256=new_hash,
                )
            )

    for path in deleted_paths:
        deleted_count += 1
        changes.append(
            DetectedFileChange(
                file_path=path,
                previous_path=None,
                change_type="DELETED",
                is_renamed=path in renamed_deleted_paths,
                old_sha256=previous_files[path].content_sha256,
                new_sha256=None,
            )
        )

    return ChangeDetectionResult(
        changes=changes,
        added_count=added_count,
        modified_count=modified_count,
        deleted_count=deleted_count,
        unchanged_count=unchanged_count,
        renamed_count=renamed_count,
    )
