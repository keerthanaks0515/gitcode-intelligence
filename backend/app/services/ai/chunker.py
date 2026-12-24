"""Secure document & source-code ingestion filtering and semantic chunking engine."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass

from app.services.analysis.file_analyzer import BINARY_EXTENSIONS, GENERATED_DIRS

ELIGIBLE_SOURCE_EXTENSIONS = frozenset(
    {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".cpp", ".cc", ".c", ".h"}
)
ELIGIBLE_DOC_EXTENSIONS = frozenset({".md", ".mdx", ".rst", ".txt"})
ELIGIBLE_CONFIG_FILENAMES = frozenset(
    {
        "package.json",
        "requirements.txt",
        "pyproject.toml",
        "pom.xml",
        "go.mod",
        "cargo.toml",
        "dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
        "tsconfig.json",
    }
)

EXCLUDED_SECRET_FILENAMES = frozenset(
    {".env", ".npmrc", ".pypirc", ".netrc", "id_rsa", "id_ed25519", "credentials.json"}
)
EXCLUDED_SECRET_EXTENSIONS = frozenset({".pem", ".key", ".p12", ".pfx", ".crt", ".jks", ".keystore"})
EXCLUDED_LOCK_FILENAMES = frozenset(
    {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "cargo.lock"}
)

_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_CODE_BOUNDARY_RE = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?(?:function|class|interface|type|func|public\s+class|private\s+class)\s+([A-Za-z_][A-Za-z0-9_]*)"
)


@dataclass(frozen=True)
class SemanticChunk:
    """A semantic code or documentation chunk preserving exact source location."""

    file_path: str
    chunk_index: int
    chunk_content: str
    language: str
    symbol_name: str | None
    heading: str | None
    imports: list[str]
    line_start: int
    line_end: int
    content_sha256: str


def is_file_eligible_for_rag(file_path: str, size_bytes: int | None, max_bytes: int) -> bool:
    """Strictly exclude secrets, .env, keys, binaries, generated dirs, lockfiles, and oversized files."""
    clean = file_path.strip().lstrip("/")
    if not clean:
        return False
    parts = [p.lower() for p in clean.split("/") if p]
    if any(part in GENERATED_DIRS for part in parts):
        return False

    basename = parts[-1]
    if (
        basename in EXCLUDED_SECRET_FILENAMES
        or basename.startswith(".env")
        or basename in EXCLUDED_LOCK_FILENAMES
        or "secret" in basename
        or "credential" in basename
    ):
        return False

    ext = ("." + basename.rsplit(".", 1)[-1]) if "." in basename else ""
    if ext in EXCLUDED_SECRET_EXTENSIONS or ext in BINARY_EXTENSIONS:
        return False

    if size_bytes is not None and size_bytes > max_bytes:
        return False

    return (
        ext in ELIGIBLE_SOURCE_EXTENSIONS
        or ext in ELIGIBLE_DOC_EXTENSIONS
        or basename in ELIGIBLE_CONFIG_FILENAMES
        or basename.startswith("readme")
    )


def _split_with_overlap(
    lines: list[str],
    *,
    start_line_no: int,
    max_chars: int,
    overlap_chars: int,
) -> list[tuple[int, int, str]]:
    """Split a large block of lines into bounded chunks with optional line overlap."""
    chunks: list[tuple[int, int, str]] = []
    idx = 0
    total = len(lines)
    while idx < total:
        char_count = 0
        end_idx = idx
        while end_idx < total:
            line_len = len(lines[end_idx]) + 1
            if end_idx > idx and char_count + line_len > max_chars:
                break
            char_count += line_len
            end_idx += 1

        text = "\n".join(lines[idx:end_idx]).strip()
        if text:
            chunks.append((start_line_no + idx, start_line_no + end_idx - 1, text))

        if end_idx >= total:
            break

        # Step back by overlap_chars
        back_chars = 0
        next_idx = end_idx
        while next_idx > idx + 1 and back_chars < overlap_chars:
            next_idx -= 1
            back_chars += len(lines[next_idx]) + 1
        idx = next_idx if next_idx > idx else end_idx

    return chunks


def _chunk_python_file(
    file_path: str,
    content: str,
    content_sha256: str,
    *,
    chunk_size: int,
    chunk_overlap: int,
) -> list[SemanticChunk]:
    lines = content.splitlines()
    try:
        tree = ast.parse(content, filename=file_path)
    except SyntaxError:
        return _chunk_generic_file(
            file_path,
            content,
            "Python",
            content_sha256,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

    imports: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)
    imports = sorted(set(imports))[:25]

    raw_chunks: list[SemanticChunk] = []
    covered_ranges: list[tuple[int, int]] = []
    idx_counter = 0

    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            start = node.lineno
            end = getattr(node, "end_lineno", start) or start
            covered_ranges.append((start, end))
            segment_lines = lines[start - 1 : end]
            sub_parts = _split_with_overlap(
                segment_lines,
                start_line_no=start,
                max_chars=chunk_size,
                overlap_chars=chunk_overlap,
            )
            for l_start, l_end, text in sub_parts:
                raw_chunks.append(
                    SemanticChunk(
                        file_path=file_path,
                        chunk_index=idx_counter,
                        chunk_content=text,
                        language="Python",
                        symbol_name=node.name,
                        heading=None,
                        imports=imports,
                        line_start=l_start,
                        line_end=l_end,
                        content_sha256=content_sha256,
                    )
                )
                idx_counter += 1

    # Capture module-level code outside classes/functions if any
    if not raw_chunks:
        for l_start, l_end, text in _split_with_overlap(
            lines, start_line_no=1, max_chars=chunk_size, overlap_chars=chunk_overlap
        ):
            raw_chunks.append(
                SemanticChunk(
                    file_path=file_path,
                    chunk_index=idx_counter,
                    chunk_content=text,
                    language="Python",
                    symbol_name=None,
                    heading=None,
                    imports=imports,
                    line_start=l_start,
                    line_end=l_end,
                    content_sha256=content_sha256,
                )
            )
            idx_counter += 1

    return raw_chunks


def _chunk_markdown_file(
    file_path: str,
    content: str,
    content_sha256: str,
    *,
    chunk_size: int,
    chunk_overlap: int,
) -> list[SemanticChunk]:
    lines = content.splitlines()
    sections: list[tuple[str | None, int, int, list[str]]] = []
    heading_stack: list[tuple[int, str]] = []
    current_heading: str | None = None
    buf: list[str] = []
    sec_start = 1

    for idx, line in enumerate(lines, start=1):
        match = _MD_HEADING_RE.match(line)
        if match:
            if buf:
                sections.append((current_heading, sec_start, idx - 1, buf))
                buf = []
            level = len(match.group(1))
            title = match.group(2).strip()
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, title))
            current_heading = " > ".join(h[1] for h in heading_stack)[:255]
            sec_start = idx
        buf.append(line)

    if buf:
        sections.append((current_heading, sec_start, len(lines), buf))

    chunks: list[SemanticChunk] = []
    chunk_idx = 0
    for heading, s_start, _s_end, sec_lines in sections:
        for l_start, l_end, text in _split_with_overlap(
            sec_lines,
            start_line_no=s_start,
            max_chars=chunk_size,
            overlap_chars=chunk_overlap,
        ):
            chunks.append(
                SemanticChunk(
                    file_path=file_path,
                    chunk_index=chunk_idx,
                    chunk_content=text,
                    language="Markdown",
                    symbol_name=None,
                    heading=heading,
                    imports=[],
                    line_start=l_start,
                    line_end=l_end,
                    content_sha256=content_sha256,
                )
            )
            chunk_idx += 1
    return chunks


def _chunk_generic_file(
    file_path: str,
    content: str,
    language: str,
    content_sha256: str,
    *,
    chunk_size: int,
    chunk_overlap: int,
) -> list[SemanticChunk]:
    lines = content.splitlines()
    chunks: list[SemanticChunk] = []
    chunk_idx = 0
    for l_start, l_end, text in _split_with_overlap(
        lines,
        start_line_no=1,
        max_chars=chunk_size,
        overlap_chars=chunk_overlap,
    ):
        symbol_name: str | None = None
        for line in text.splitlines()[:5]:
            m = _CODE_BOUNDARY_RE.match(line)
            if m:
                symbol_name = m.group(1)
                break
        chunks.append(
            SemanticChunk(
                file_path=file_path,
                chunk_index=chunk_idx,
                chunk_content=text,
                language=language,
                symbol_name=symbol_name,
                heading=None,
                imports=[],
                line_start=l_start,
                line_end=l_end,
                content_sha256=content_sha256,
            )
        )
        chunk_idx += 1
    return chunks


def chunk_repository_file(
    *,
    file_path: str,
    content: str,
    content_sha256: str,
    chunk_size: int = 1500,
    chunk_overlap: int = 200,
) -> list[SemanticChunk]:
    """Semantically chunk a single repository file preserving location metadata."""
    if not content.strip():
        return []
    lower = file_path.lower()
    ext = ("." + lower.rsplit(".", 1)[-1]) if "." in lower else ""

    if ext == ".py":
        return _chunk_python_file(
            file_path,
            content,
            content_sha256,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
    if ext in {".md", ".mdx"} or lower.rsplit("/", 1)[-1].startswith("readme"):
        return _chunk_markdown_file(
            file_path,
            content,
            content_sha256,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

    lang_map = {
        ".js": "JavaScript",
        ".jsx": "JavaScript",
        ".ts": "TypeScript",
        ".tsx": "TypeScript",
        ".java": "Java",
        ".go": "Go",
        ".cpp": "C++",
        ".cc": "C++",
        ".c": "C",
        ".h": "C",
        ".json": "JSON",
        ".toml": "TOML",
        ".yml": "YAML",
        ".yaml": "YAML",
        ".xml": "XML",
    }
    language = lang_map.get(ext, "text")
    return _chunk_generic_file(
        file_path,
        content,
        language,
        content_sha256,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
