"""Static and inferred dependency impact analysis for incremental runs."""

from __future__ import annotations

from dataclasses import dataclass

from app.services.analysis.dependency_analyzer import (
    SUPPORTED_MANIFEST_BASENAMES,
    ParsedDependency,
)
from app.services.analysis.source_analyzer import SourceFileInsight
from app.services.analysis.technology_detector import DetectedTechnology
from app.services.incremental.change_detector import DetectedFileChange


@dataclass(frozen=True)
class DependencyRelationshipRecord:
    """Represents a static import, manifest dependency, or inferred technology link."""

    source_file: str
    target_module: str
    relationship_type: str  # static_import | manifest_dependency | inferred_technology
    evidence_strength: str  # detected | inferred
    source_manifest: str | None = None
    detected_technology: str | None = None


def is_manifest_file(file_path: str) -> bool:
    basename = file_path.rsplit("/", 1)[-1].lower()
    return basename in SUPPORTED_MANIFEST_BASENAMES or basename in {
        "dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
    }


def compute_affected_components(
    change: DetectedFileChange,
    insights_by_path: dict[str, SourceFileInsight],
) -> list[str]:
    """Identify which analysis components are affected by a specific file change."""
    if change.change_type == "UNCHANGED":
        return []

    affected: list[str] = ["file_tree", "languages"]
    path_lower = change.file_path.lower()
    basename = path_lower.rsplit("/", 1)[-1]

    if is_manifest_file(change.file_path):
        affected.extend(["dependencies", "technologies"])
    if basename.startswith("readme"):
        affected.append("readme_summary")
    if change.file_path in insights_by_path or any(
        path_lower.endswith(ext)
        for ext in (".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".cpp", ".c")
    ):
        affected.append("source_insights")
        affected.append("dependency_relationships")

    affected.append("architecture_summary")
    return list(dict.fromkeys(affected))


def build_dependency_relationships(
    *,
    insights: list[SourceFileInsight],
    dependencies: list[ParsedDependency],
    technologies: list[DetectedTechnology],
) -> list[DependencyRelationshipRecord]:
    """Track relationships between source files, imports, manifests, and technologies.

    Clearly distinguishes detected static relationships from inferred ones.
    """
    records: list[DependencyRelationshipRecord] = []

    # 1. Static source-file imports -> detected
    for ins in insights:
        for imp in ins.imports:
            records.append(
                DependencyRelationshipRecord(
                    source_file=ins.file_path,
                    target_module=imp,
                    relationship_type="static_import",
                    evidence_strength="detected",
                )
            )

    # 2. Manifest dependencies -> detected
    for dep in dependencies:
        records.append(
            DependencyRelationshipRecord(
                source_file=dep.source_manifest,
                target_module=dep.name,
                relationship_type="manifest_dependency",
                evidence_strength="detected",
                source_manifest=dep.source_manifest,
            )
        )

    # 3. Technology associations -> inferred when derived from dependency/config heuristics
    for tech in technologies:
        records.append(
            DependencyRelationshipRecord(
                source_file=tech.evidence_file,
                target_module=tech.name,
                relationship_type="inferred_technology",
                evidence_strength="inferred",
                source_manifest=tech.evidence_file,
                detected_technology=tech.name,
            )
        )

    return records
