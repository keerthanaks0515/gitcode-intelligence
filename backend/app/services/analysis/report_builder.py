"""Structured repository architecture report builder."""

from __future__ import annotations

from typing import Any

from app.services.analysis.dependency_analyzer import ParsedDependency
from app.services.analysis.file_analyzer import FileAnalysisResult
from app.services.analysis.language_analyzer import DetectedLanguage
from app.services.analysis.source_analyzer import SourceFileInsight
from app.services.analysis.technology_detector import DetectedTechnology


def build_architecture_summary(
    *,
    owner: str,
    name: str,
    description: str | None,
    default_branch: str,
    file_result: FileAnalysisResult,
    languages: list[DetectedLanguage],
    technologies: list[DetectedTechnology],
    dependencies: list[ParsedDependency],
    readme_summary: dict[str, Any],
    insights: list[SourceFileInsight],
    limitations: list[str],
) -> dict[str, Any]:
    """Build an evidence-based architecture report separating facts from observations."""
    important_files = [
        node.path for node in file_result.nodes if node.node_type == "blob" and node.is_important
    ][:25]
    build_files = [
        node.path for node in file_result.nodes if node.node_type == "blob" and node.category == "build"
    ][:20]

    detected_facts: list[str] = [
        f"Repository {owner}/{name} uses default branch '{default_branch}'.",
        f"Analyzed {file_result.total_files} file(s) across {file_result.total_folders} folder(s).",
    ]
    if languages:
        top = languages[0]
        detected_facts.append(
            f"Primary GitHub language by bytes: {top.name} ({top.percentage}%)."
        )
    if technologies:
        detected_facts.append(
            f"Detected {len(technologies)} technology/framework signal(s) from repository manifests."
        )
    if dependencies:
        detected_facts.append(
            f"Parsed {len(dependencies)} dependency entry(ies) from package manifests."
        )

    inferred_observations: list[str] = []
    categories = {t.category for t in technologies}
    if any("Frontend" in c for c in categories) and any("Backend" in c for c in categories):
        inferred_observations.append(
            "Repository appears to follow a full-stack architecture with both frontend and backend frameworks."
        )
    elif any("Backend" in c for c in categories):
        inferred_observations.append(
            "Repository appears to be a backend/API service based on detected backend framework dependencies."
        )
    elif any("Frontend" in c for c in categories):
        inferred_observations.append(
            "Repository appears to be a frontend web application based on detected UI framework dependencies."
        )
    if "Containerization" in categories:
        inferred_observations.append(
            "Containerized deployment/development support is configured via Docker."
        )

    return {
        "project_overview": readme_summary.get("project_purpose")
        or description
        or "Not available",
        "problem_statement": readme_summary.get("problem_statement"),
        "important_files": important_files,
        "build_and_deployment": build_files,
        "source_insights_count": len(insights),
        "detected_facts": detected_facts,
        "inferred_observations": inferred_observations,
        "analysis_limitations": limitations,
    }
