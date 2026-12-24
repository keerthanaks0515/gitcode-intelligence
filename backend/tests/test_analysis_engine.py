"""Unit tests for Phase 2 file, language, technology, dependency, README, and source analyzers."""

from __future__ import annotations

from app.services.analysis.dependency_analyzer import analyze_dependencies
from app.services.analysis.file_analyzer import analyze_file_tree
from app.services.analysis.language_analyzer import analyze_languages
from app.services.analysis.readme_analyzer import analyze_readme
from app.services.analysis.source_analyzer import analyze_source_files
from app.services.analysis.technology_detector import detect_technologies


def test_file_tree_excludes_generated_binary_oversized_and_enforces_limit() -> None:
    entries = [
        {"path": "src", "type": "tree"},
        {"path": "src/main.py", "type": "blob", "size": 500},
        {"path": "tests/test_main.py", "type": "blob", "size": 400},
        {"path": "README.md", "type": "blob", "size": 300},
        {"path": "Dockerfile", "type": "blob", "size": 200},
        {"path": "node_modules/react/index.js", "type": "blob", "size": 100},
        {"path": "dist/bundle.js", "type": "blob", "size": 100},
        {"path": "build/output.txt", "type": "blob", "size": 100},
        {"path": ".git/HEAD", "type": "blob", "size": 50},
        {"path": "app/__pycache__/main.cpython-312.pyc", "type": "blob", "size": 100},
        {"path": "assets/logo.png", "type": "blob", "size": 1024},
        {"path": "data/huge.json", "type": "blob", "size": 500_000},
        {"path": "extra/one.py", "type": "blob", "size": 100},
        {"path": "extra/two.py", "type": "blob", "size": 100},
    ]

    result = analyze_file_tree(
        entries,
        tree_truncated=False,
        max_files=5,
        max_file_bytes=200_000,
    )

    paths = [n.path for n in result.nodes]
    assert "src/main.py" in paths
    assert "tests/test_main.py" in paths
    assert "README.md" in paths
    assert "Dockerfile" in paths

    # Generated, binary, and oversized excluded
    assert not any("node_modules" in p for p in paths)
    assert not any(p.startswith("dist/") for p in paths)
    assert not any(p.startswith("build/") for p in paths)
    assert not any(p.startswith(".git/") for p in paths)
    assert not any("__pycache__" in p for p in paths)
    assert "assets/logo.png" not in paths
    assert "data/huge.json" not in paths

    # File limit reached -> partial analysis
    assert result.is_partial is True
    assert len(result.nodes) == 5
    assert any("limit of 5 entries" in lim for lim in result.limitations)


def test_file_tree_handles_truncated_github_response() -> None:
    entries = [{"path": "README.md", "type": "blob", "size": 120}]
    result = analyze_file_tree(entries, tree_truncated=True)
    assert result.truncated_tree is True
    assert result.is_partial is True
    assert any("truncated" in lim.lower() for lim in result.limitations)


def test_language_analyzer_separates_bytes_percentage_and_file_count() -> None:
    file_res = analyze_file_tree(
        [
            {"path": "app.py", "type": "blob", "size": 100},
            {"path": "utils.py", "type": "blob", "size": 100},
            {"path": "web.ts", "type": "blob", "size": 100},
        ]
    )
    langs = analyze_languages({"Python": 800, "TypeScript": 200}, file_res.nodes)
    assert langs[0].name == "Python"
    assert langs[0].bytes_count == 800
    assert langs[0].percentage == 80.0
    assert langs[0].file_count == 2
    assert langs[1].name == "TypeScript"
    assert langs[1].percentage == 20.0
    assert langs[1].file_count == 1


def test_dependency_and_technology_detection_for_supported_and_unsupported_manifests() -> None:
    contents = {
        "frontend/package.json": '{"dependencies": {"react": "^18.3.1"}, "devDependencies": {"vite": "^6.0.0"}}',
        "backend/requirements.txt": "fastapi>=0.115.0\npsycopg[binary]>=3.2.0\n# comment\n",
        "backend/pyproject.toml": '[project]\nname = "demo"\ndependencies = ["pydantic>=2.9.0"]\n[project.optional-dependencies]\ndev = ["pytest>=8.0.0"]\n',
        "docker-compose.yml": "services:\n  db:\n    image: postgres:16-alpine\n",
        "broken/package.json": "{invalid json",
    }
    all_paths = list(contents.keys()) + ["Dockerfile", "legacy/Pipfile"]

    dep_res = analyze_dependencies(contents, all_paths)
    dep_names = {d.name for d in dep_res.dependencies}
    assert {"react", "vite", "fastapi", "psycopg[binary]", "pydantic", "pytest"} <= dep_names
    assert any("broken/package.json" in w for w in dep_res.warnings)
    assert any("Pipfile" in w and "not supported" in w for w in dep_res.warnings)

    techs = detect_technologies(
        all_file_paths=all_paths,
        file_contents=contents,
        dependencies=dep_res.dependencies,
    )
    tech_names = {t.name for t in techs}
    assert {"React", "Vite", "FastAPI", "PostgreSQL", "Docker", "Docker Compose", "pytest"} <= tech_names


def test_readme_and_source_ast_analyzers() -> None:
    readme = analyze_readme(
        "# Demo Platform\n\n## Overview\nAnalyzes code safely.\n\n## Features\n- Fast API\n- Safe AST\n"
    )
    assert readme["has_readme"] is True
    assert readme["project_title"] == "Demo Platform"
    assert "Analyzes code safely." in readme["project_purpose"]
    assert readme["main_features"] == ["Fast API", "Safe AST"]

    missing = analyze_readme(None)
    assert missing["has_readme"] is False
    assert "could not be established" in missing["project_purpose"].lower()

    py_src = (
        "import os\n"
        "class Analyzer:\n"
        "    def run(self):\n"
        "        return 1\n"
        "def factorial(n):\n"
        "    return 1 if n <= 1 else n * factorial(n - 1)\n"
        "if __name__ == '__main__':\n"
        "    Analyzer().run()\n"
    )
    insights = analyze_source_files({"app/main.py": py_src})
    assert len(insights) == 1
    ins = insights[0]
    assert ins.language == "Python"
    assert "os" in ins.imports
    assert "Analyzer" in ins.classes
    assert "Analyzer.run" in ins.methods
    assert "factorial" in ins.functions
    assert "__main__" in ins.entry_points
    assert "recursion" in ins.constructs
