"""Programming language detection combining GitHub byte stats with file tree evidence."""

from __future__ import annotations

from dataclasses import dataclass

from app.services.analysis.file_analyzer import AnalyzedTreeNode

EXTENSION_TO_LANGUAGE: dict[str, str] = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".java": "Java",
    ".go": "Go",
    ".rs": "Rust",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".c": "C",
    ".h": "C",
    ".rb": "Ruby",
    ".php": "PHP",
    ".cs": "C#",
    ".kt": "Kotlin",
    ".swift": "Swift",
    ".scala": "Scala",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".sh": "Shell",
    ".ps1": "PowerShell",
    ".sql": "SQL",
}


@dataclass(frozen=True)
class DetectedLanguage:
    """Language metrics combining GitHub byte distribution and tree file count."""

    name: str
    bytes_count: int
    percentage: float
    file_count: int


def analyze_languages(
    github_languages: dict[str, int],
    nodes: list[AnalyzedTreeNode],
) -> list[DetectedLanguage]:
    """Compute byte-based language percentages and attach matching file counts."""
    file_counts_by_lang: dict[str, int] = {}
    for node in nodes:
        if node.node_type != "blob" or not node.extension:
            continue
        lang = EXTENSION_TO_LANGUAGE.get(node.extension.lower())
        if lang:
            file_counts_by_lang[lang] = file_counts_by_lang.get(lang, 0) + 1

    total_bytes = sum(max(0, int(b)) for b in github_languages.values())
    results: list[DetectedLanguage] = []
    seen_names: set[str] = set()

    for name, raw_bytes in sorted(
        github_languages.items(), key=lambda item: item[1], reverse=True
    ):
        bytes_val = max(0, int(raw_bytes))
        pct = round((bytes_val / total_bytes) * 100.0, 2) if total_bytes > 0 else 0.0
        results.append(
            DetectedLanguage(
                name=name,
                bytes_count=bytes_val,
                percentage=pct,
                file_count=file_counts_by_lang.get(name, 0),
            )
        )
        seen_names.add(name.lower())

    # If GitHub's /languages returned empty (e.g. very small/new repo), include tree-only evidence at 0 bytes.
    if not results:
        for lang_name, count in sorted(
            file_counts_by_lang.items(), key=lambda item: item[1], reverse=True
        ):
            if lang_name.lower() not in seen_names:
                results.append(
                    DetectedLanguage(
                        name=lang_name,
                        bytes_count=0,
                        percentage=0.0,
                        file_count=count,
                    )
                )

    return results
