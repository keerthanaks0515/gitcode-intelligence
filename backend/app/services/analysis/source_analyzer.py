"""Safe static source-file inspection (Python AST + lightweight regex, never executes code)."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass

SUPPORTED_SOURCE_EXTENSIONS: dict[str, str] = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".java": "Java",
    ".go": "Go",
    ".cpp": "C++",
    ".c": "C",
}

_JS_IMPORT_RE = re.compile(r"""import\s+(?:.+?\s+from\s+)?['"]([^'"]+)['"]""")
_JS_CLASS_RE = re.compile(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)")
_JS_FUNC_RE = re.compile(r"\b(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_JAVA_CLASS_RE = re.compile(r"\b(?:class|interface|record)\s+([A-Za-z_][A-Za-z0-9_]*)")
_JAVA_IMPORT_RE = re.compile(r"^\s*import\s+([A-Za-z0-9_.*]+);", re.MULTILINE)
_GO_FUNC_RE = re.compile(r"^func\s+(?:\([^)]+\)\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(", re.MULTILINE)
_C_INCLUDE_RE = re.compile(r'^\s*#include\s+[<"]([^>"]+)[>"]', re.MULTILINE)


@dataclass(frozen=True)
class SourceFileInsight:
    """Structural insight extracted from a single source file."""

    file_path: str
    language: str
    imports: list[str]
    classes: list[str]
    functions: list[str]
    methods: list[str]
    entry_points: list[str]
    constructs: list[str]
    relationships: list[str]


def _inspect_python_ast(file_path: str, content: str) -> SourceFileInsight:
    imports: list[str] = []
    classes: list[str] = []
    functions: list[str] = []
    methods: list[str] = []
    entry_points: list[str] = []
    constructs: set[str] = set()
    relationships: list[str] = []

    try:
        tree = ast.parse(content, filename=file_path)
    except SyntaxError:
        return SourceFileInsight(
            file_path=file_path,
            language="Python",
            imports=[],
            classes=[],
            functions=[],
            methods=[],
            entry_points=[],
            constructs=["syntax_parse_skipped"],
            relationships=[],
        )

    class_method_names: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            classes.append(node.name)
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    methods.append(f"{node.name}.{item.name}")
                    class_method_names.add(id(item))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.append(node.module)
        elif isinstance(node, ast.AsyncFunctionDef):
            constructs.add("async_await")
        elif isinstance(node, ast.If):
            # Check for if __name__ == "__main__":
            test_src = ast.unparse(node.test) if hasattr(ast, "unparse") else ""
            if "__name__" in test_src and "__main__" in test_src:
                entry_points.append("__main__")

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and id(node) not in class_method_names:
            functions.append(node.name)
            # Check simple direct recursion
            for inner in ast.walk(node):
                if (
                    isinstance(inner, ast.Call)
                    and isinstance(inner.func, ast.Name)
                    and inner.func.id == node.name
                ):
                    constructs.add("recursion")

    if any(isinstance(n, (ast.ListComp, ast.DictComp, ast.SetComp)) for n in ast.walk(tree)):
        constructs.add("comprehensions")
    if "FastAPI(" in content or "APIRouter(" in content:
        entry_points.append("FastAPI application/router")

    for imp in sorted(set(imports))[:10]:
        if imp.startswith("app.") or imp.startswith("."):
            relationships.append(f"Imports internal module '{imp}'")

    return SourceFileInsight(
        file_path=file_path,
        language="Python",
        imports=sorted(set(imports))[:25],
        classes=classes[:20],
        functions=functions[:30],
        methods=methods[:30],
        entry_points=sorted(set(entry_points)),
        constructs=sorted(constructs),
        relationships=relationships[:15],
    )


def _inspect_lightweight(file_path: str, language: str, content: str) -> SourceFileInsight:
    imports: list[str] = []
    classes: list[str] = []
    functions: list[str] = []
    entry_points: list[str] = []
    constructs: list[str] = []
    relationships: list[str] = []

    if language in {"JavaScript", "TypeScript"}:
        imports = sorted(set(_JS_IMPORT_RE.findall(content)))[:25]
        classes = sorted(set(_JS_CLASS_RE.findall(content)))[:20]
        functions = sorted(set(_JS_FUNC_RE.findall(content)))[:30]
        if "createRoot(" in content or "export default" in content:
            entry_points.append("module_export_or_mount")
        if "async " in content and "await " in content:
            constructs.append("async_await")
        for imp in imports:
            if imp.startswith("."):
                relationships.append(f"Imports relative module '{imp}'")
    elif language == "Java":
        imports = sorted(set(_JAVA_IMPORT_RE.findall(content)))[:25]
        classes = sorted(set(_JAVA_CLASS_RE.findall(content)))[:20]
        if "public static void main(" in content:
            entry_points.append("main(String[])")
    elif language == "Go":
        functions = sorted(set(_GO_FUNC_RE.findall(content)))[:30]
        if "func main()" in content:
            entry_points.append("func main()")
    elif language in {"C", "C++"}:
        imports = sorted(set(_C_INCLUDE_RE.findall(content)))[:25]
        if re.search(r"\bint\s+main\s*\(", content):
            entry_points.append("int main()")

    return SourceFileInsight(
        file_path=file_path,
        language=language,
        imports=imports,
        classes=classes,
        functions=functions,
        methods=[],
        entry_points=entry_points,
        constructs=constructs,
        relationships=relationships[:15],
    )


def analyze_source_files(file_contents: dict[str, str]) -> list[SourceFileInsight]:
    """Inspect supported source files statically without executing any code."""
    insights: list[SourceFileInsight] = []
    for path, content in sorted(file_contents.items()):
        ext = ("." + path.rsplit(".", 1)[-1].lower()) if "." in path else ""
        language = SUPPORTED_SOURCE_EXTENSIONS.get(ext)
        if not language:
            continue
        if language == "Python":
            insights.append(_inspect_python_ast(path, content))
        else:
            insights.append(_inspect_lightweight(path, language, content))
    return insights
