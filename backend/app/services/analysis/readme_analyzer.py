"""Deterministic README documentation extractor and summarizer (no LLM required)."""

from __future__ import annotations

import re
from typing import Any

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_CODE_BLOCK_RE = re.compile(r"```.*?```", re.DOTALL)


def _strip_markdown(text: str) -> str:
    cleaned = _CODE_BLOCK_RE.sub("", text)
    cleaned = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"[`*_~>#]", "", cleaned)
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    return " ".join(lines)


def _extract_bullets(text: str, limit: int = 8) -> list[str]:
    bullets: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(("- ", "* ", "+ ")):
            item = _strip_markdown(stripped[2:])
            if item:
                bullets.append(item[:200])
        if len(bullets) >= limit:
            break
    return bullets


def analyze_readme(readme_text: str | None) -> dict[str, Any]:
    """Extract structured sections from README Markdown without inventing missing facts."""
    if not readme_text or not readme_text.strip():
        return {
            "has_readme": False,
            "project_title": None,
            "project_purpose": "Project purpose could not be established from README documentation (no README found).",
            "problem_statement": None,
            "main_features": [],
            "installation_instructions": None,
            "technologies_mentioned": [],
            "usage_information": None,
            "architecture_information": None,
            "extracted_facts": [],
            "inferred_observations": [
                "No README file was found in the repository root."
            ],
        }

    sections: dict[str, str] = {}
    current_heading = "_intro"
    buffer: list[str] = []
    project_title: str | None = None

    for line in readme_text.splitlines():
        match = _HEADING_RE.match(line)
        if match:
            sections[current_heading] = "\n".join(buffer).strip()
            buffer = []
            heading_text = _strip_markdown(match.group(2))
            if project_title is None and len(match.group(1)) == 1:
                project_title = heading_text
            current_heading = heading_text.lower()
        else:
            buffer.append(line)
    sections[current_heading] = "\n".join(buffer).strip()

    def find_section(*keywords: str) -> str | None:
        for heading, body in sections.items():
            if any(kw in heading for kw in keywords) and body.strip():
                return body.strip()
        return None

    intro_text = _strip_markdown(sections.get("_intro", ""))
    if not intro_text and project_title:
        intro_text = _strip_markdown(sections.get(project_title.lower(), ""))

    purpose_raw = find_section("overview", "about", "purpose", "introduction", "summary")
    project_purpose = (
        _strip_markdown(purpose_raw)[:500]
        if purpose_raw
        else (intro_text[:500] if intro_text else None)
    )

    problem_raw = find_section("problem", "motivation", "why", "background")
    problem_statement = _strip_markdown(problem_raw)[:500] if problem_raw else None

    features_raw = find_section("feature", "capabilit", "highlight")
    main_features = _extract_bullets(features_raw) if features_raw else []

    install_raw = find_section("install", "setup", "getting started", "prerequisite")
    installation_instructions = _strip_markdown(install_raw)[:600] if install_raw else None

    usage_raw = find_section("usage", "quick start", "running", "example")
    usage_information = _strip_markdown(usage_raw)[:600] if usage_raw else None

    arch_raw = find_section("architecture", "design", "structure", "how it works")
    architecture_information = _strip_markdown(arch_raw)[:600] if arch_raw else None

    tech_raw = find_section("tech", "stack", "built with", "dependencies")
    technologies_mentioned = _extract_bullets(tech_raw, limit=12) if tech_raw else []

    extracted_facts: list[str] = []
    if project_title:
        extracted_facts.append(f"README title: {project_title}")
    if project_purpose:
        extracted_facts.append("Project purpose extracted from README introduction/overview.")
    if main_features:
        extracted_facts.append(f"Extracted {len(main_features)} feature bullet(s) from README.")
    if installation_instructions:
        extracted_facts.append("Installation/setup section found in README.")

    inferred_observations: list[str] = []
    if not project_purpose:
        inferred_observations.append(
            "README exists but lacks a clear overview/purpose paragraph."
        )

    return {
        "has_readme": True,
        "project_title": project_title,
        "project_purpose": project_purpose,
        "problem_statement": problem_statement,
        "main_features": main_features,
        "installation_instructions": installation_instructions,
        "technologies_mentioned": technologies_mentioned,
        "usage_information": usage_information,
        "architecture_information": architecture_information,
        "extracted_facts": extracted_facts,
        "inferred_observations": inferred_observations,
    }
