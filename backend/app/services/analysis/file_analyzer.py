"""File and folder structure analyzer with strict safety and size limits."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

GENERATED_DIRS = frozenset(
    {
        "node_modules",
        "dist",
        "build",
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".next",
        "target",
        "coverage",
        "vendor",
        ".idea",
        ".vscode",
    }
)

BINARY_EXTENSIONS = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".bmp",
        ".tiff",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".otf",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".xz",
        ".7z",
        ".rar",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".bin",
        ".pyc",
        ".pyo",
        ".class",
        ".jar",
        ".war",
        ".wasm",
        ".mp3",
        ".mp4",
        ".mov",
        ".avi",
        ".wav",
        ".sqlite",
        ".db",
        ".lockb",
    }
)

SOURCE_EXTENSIONS = frozenset(
    {
        ".py",
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".java",
        ".go",
        ".rs",
        ".cpp",
        ".cc",
        ".cxx",
        ".c",
        ".h",
        ".hpp",
        ".rb",
        ".php",
        ".cs",
        ".kt",
        ".swift",
        ".scala",
        ".sql",
        ".sh",
        ".ps1",
        ".html",
        ".css",
        ".scss",
    }
)

CONFIG_EXTENSIONS = frozenset(
    {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".env", ".xml"}
)

DOC_EXTENSIONS = frozenset({".md", ".mdx", ".rst", ".txt", ".adoc"})

IMPORTANT_FILENAMES = frozenset(
    {
        "readme.md",
        "readme.rst",
        "readme.txt",
        "readme",
        "package.json",
        "requirements.txt",
        "pyproject.toml",
        "pipfile",
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "cargo.toml",
        "go.mod",
        "composer.json",
        "gemfile",
        "dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
        "tsconfig.json",
        "angular.json",
        "makefile",
        "main.py",
        "app.py",
        "manage.py",
        "index.ts",
        "index.tsx",
        "index.js",
        "app.tsx",
        "app.jsx",
        "main.go",
        "main.rs",
    }
)


@dataclass(frozen=True)
class AnalyzedTreeNode:
    """Normalized file or folder entry produced from GitHub's Git tree."""

    path: str
    name: str
    node_type: str  # blob | tree
    extension: str | None
    size_bytes: int | None
    category: str
    is_important: bool
    skipped_reason: str | None = None


@dataclass(frozen=True)
class FileAnalysisResult:
    """Aggregated file-tree analysis with partial-analysis metadata."""

    nodes: list[AnalyzedTreeNode]
    total_files: int
    total_folders: int
    truncated_tree: bool
    is_partial: bool
    limitations: list[str]
    extension_counts: dict[str, int]


def _has_generated_segment(path: str) -> bool:
    parts = [part.lower() for part in path.split("/") if part]
    return any(part in GENERATED_DIRS for part in parts)


def _classify_file(path: str, name: str, extension: str | None) -> tuple[str, bool]:
    lower_path = path.lower()
    lower_name = name.lower()

    is_important = lower_name in IMPORTANT_FILENAMES or lower_name.startswith(
        ("vite.config.", "next.config.", "tailwind.config.")
    )

    if (
        lower_name == "dockerfile"
        or lower_name.startswith("docker-compose.")
        or lower_name == "makefile"
        or "/.github/workflows/" in f"/{lower_path}"
        or lower_path.startswith(".github/workflows/")
    ):
        return "build", True

    if (
        "/test/" in f"/{lower_path}"
        or "/tests/" in f"/{lower_path}"
        or "/__tests__/" in f"/{lower_path}"
        or lower_name.startswith("test_")
        or ".test." in lower_name
        or ".spec." in lower_name
        or lower_name.endswith("_test.py")
        or lower_name.endswith("_test.go")
    ):
        return "test", is_important

    if lower_name.startswith("readme") or extension in DOC_EXTENSIONS or "/docs/" in f"/{lower_path}":
        return "documentation", is_important

    if (
        extension in CONFIG_EXTENSIONS
        or lower_name.startswith(".")
        or lower_name in IMPORTANT_FILENAMES
        and extension not in SOURCE_EXTENSIONS
    ):
        return "config", is_important

    if extension in SOURCE_EXTENSIONS:
        return "source", is_important

    return "other", is_important


def analyze_file_tree(
    tree_entries: list[dict[str, Any]],
    *,
    tree_truncated: bool = False,
    max_files: int = 500,
    max_file_bytes: int = 200000,
) -> FileAnalysisResult:
    """Parse GitHub's recursive Git tree while enforcing safety and size limits."""
    nodes: list[AnalyzedTreeNode] = []
    seen_paths: set[str] = set()
    extension_counts: dict[str, int] = {}
    limitations: list[str] = []

    total_files = 0
    total_folders = 0
    excluded_generated = 0
    excluded_binary = 0
    excluded_oversized = 0
    hit_file_limit = False

    if tree_truncated:
        limitations.append(
            "GitHub truncated the recursive Git tree response because the repository is very large."
        )

    for entry in tree_entries:
        raw_path = str(entry.get("path") or "").strip().lstrip("/")
        node_type = str(entry.get("type") or "").strip().lower()
        if not raw_path or node_type not in {"blob", "tree"}:
            continue
        if raw_path in seen_paths:
            continue

        if _has_generated_segment(raw_path):
            excluded_generated += 1
            continue

        posix = PurePosixPath(raw_path)
        name = posix.name or raw_path

        if node_type == "tree":
            if len(nodes) >= max_files:
                hit_file_limit = True
                continue
            seen_paths.add(raw_path)
            total_folders += 1
            nodes.append(
                AnalyzedTreeNode(
                    path=raw_path,
                    name=name,
                    node_type="tree",
                    extension=None,
                    size_bytes=None,
                    category="other",
                    is_important=False,
                )
            )
            continue

        # Blob (file)
        size_raw = entry.get("size")
        size_bytes = int(size_raw) if isinstance(size_raw, (int, float)) else None
        ext = posix.suffix.lower() if posix.suffix else None

        if ext and ext in BINARY_EXTENSIONS:
            excluded_binary += 1
            continue

        if size_bytes is not None and size_bytes > max_file_bytes:
            excluded_oversized += 1
            continue

        if len(nodes) >= max_files:
            hit_file_limit = True
            continue

        seen_paths.add(raw_path)
        total_files += 1
        if ext:
            extension_counts[ext] = extension_counts.get(ext, 0) + 1

        category, is_important = _classify_file(raw_path, name, ext)
        nodes.append(
            AnalyzedTreeNode(
                path=raw_path,
                name=name,
                node_type="blob",
                extension=ext,
                size_bytes=size_bytes,
                category=category,
                is_important=is_important,
            )
        )

    if hit_file_limit:
        limitations.append(
            f"Tree analysis reached the configured limit of {max_files} entries; remaining files were omitted."
        )
    if excluded_generated:
        limitations.append(
            f"Excluded {excluded_generated} entries inside generated/vendor directories (e.g., node_modules, dist, build, .git, __pycache__)."
        )
    if excluded_binary:
        limitations.append(f"Excluded {excluded_binary} binary files.")
    if excluded_oversized:
        limitations.append(
            f"Excluded {excluded_oversized} files exceeding {max_file_bytes:,} bytes."
        )

    is_partial = bool(tree_truncated or hit_file_limit)
    return FileAnalysisResult(
        nodes=nodes,
        total_files=total_files,
        total_folders=total_folders,
        truncated_tree=tree_truncated,
        is_partial=is_partial,
        limitations=limitations,
        extension_counts=extension_counts,
    )
