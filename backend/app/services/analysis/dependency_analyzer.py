"""Dependency manifest parser supporting major ecosystems without executing code."""

from __future__ import annotations

import json
import re
import tomllib
import xml.etree.ElementTree as ET
from dataclasses import dataclass

SUPPORTED_MANIFEST_BASENAMES = frozenset(
    {
        "package.json",
        "requirements.txt",
        "pyproject.toml",
        "pom.xml",
        "go.mod",
        "cargo.toml",
    }
)

UNSUPPORTED_MANIFEST_BASENAMES = frozenset(
    {
        "pipfile",
        "build.gradle",
        "build.gradle.kts",
        "composer.json",
        "gemfile",
    }
)

_REQ_LINE_RE = re.compile(
    r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*(?:\[[A-Za-z0-9_,.-]+\])?)\s*(.*)$"
)
_PEP508_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(.*)$")


@dataclass(frozen=True)
class ParsedDependency:
    """Single dependency parsed from a repository manifest."""

    name: str
    version_requirement: str | None
    scope: str  # production | development | unknown
    ecosystem: str
    source_manifest: str


@dataclass(frozen=True)
class DependencyAnalysisResult:
    """All parsed dependencies plus manifest-level warnings."""

    dependencies: list[ParsedDependency]
    warnings: list[str]


def _parse_package_json(path: str, content: str) -> list[ParsedDependency]:
    data = json.loads(content)
    if not isinstance(data, dict):
        raise ValueError("package.json root must be a JSON object")

    deps: list[ParsedDependency] = []
    for section, scope in (("dependencies", "production"), ("devDependencies", "development")):
        mapping = data.get(section)
        if isinstance(mapping, dict):
            for name, ver in mapping.items():
                deps.append(
                    ParsedDependency(
                        name=str(name)[:200],
                        version_requirement=str(ver)[:120] if ver is not None else None,
                        scope=scope,
                        ecosystem="npm",
                        source_manifest=path,
                    )
                )
    return deps


def _parse_requirements_txt(path: str, content: str) -> list[ParsedDependency]:
    deps: list[ParsedDependency] = []
    for raw_line in content.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or line.startswith(("-", "--", "git+", "http://", "https://")):
            continue
        match = _REQ_LINE_RE.match(line)
        if not match:
            continue
        name, rest = match.group(1), match.group(2).strip()
        # Strip environment markers after ';' for clean version requirement
        version_req = rest.split(";", 1)[0].strip() or None
        deps.append(
            ParsedDependency(
                name=name[:200],
                version_requirement=version_req[:120] if version_req else None,
                scope="production",
                ecosystem="pypi",
                source_manifest=path,
            )
        )
    return deps


def _parse_pep508_item(item: str) -> tuple[str, str | None] | None:
    cleaned = item.split(";", 1)[0].strip()
    match = _PEP508_RE.match(cleaned)
    if not match:
        return None
    name = match.group(1)
    rest = match.group(2).strip()
    if rest.startswith("["):
        end_idx = rest.find("]")
        if end_idx != -1:
            rest = rest[end_idx + 1 :].strip()
    return name[:200], (rest[:120] if rest else None)


def _parse_pyproject_toml(path: str, content: str) -> list[ParsedDependency]:
    data = tomllib.loads(content)
    deps: list[ParsedDependency] = []

    # PEP 621 [project] dependencies
    project = data.get("project")
    if isinstance(project, dict):
        prod_list = project.get("dependencies")
        if isinstance(prod_list, list):
            for item in prod_list:
                if isinstance(item, str):
                    parsed = _parse_pep508_item(item)
                    if parsed:
                        deps.append(
                            ParsedDependency(
                                name=parsed[0],
                                version_requirement=parsed[1],
                                scope="production",
                                ecosystem="pypi",
                                source_manifest=path,
                            )
                        )
        opt = project.get("optional-dependencies")
        if isinstance(opt, dict):
            for group_name, group_items in opt.items():
                scope = (
                    "development"
                    if str(group_name).lower() in {"dev", "test", "tests", "lint", "docs"}
                    else "production"
                )
                if isinstance(group_items, list):
                    for item in group_items:
                        if isinstance(item, str):
                            parsed = _parse_pep508_item(item)
                            if parsed:
                                deps.append(
                                    ParsedDependency(
                                        name=parsed[0],
                                        version_requirement=parsed[1],
                                        scope=scope,
                                        ecosystem="pypi",
                                        source_manifest=path,
                                    )
                                )

    # Poetry [tool.poetry.dependencies]
    poetry = data.get("tool", {}).get("poetry", {}) if isinstance(data.get("tool"), dict) else {}
    if isinstance(poetry, dict):
        for section, scope in (
            ("dependencies", "production"),
            ("dev-dependencies", "development"),
        ):
            mapping = poetry.get(section)
            if isinstance(mapping, dict):
                for name, spec in mapping.items():
                    if str(name).lower() == "python":
                        continue
                    ver = spec if isinstance(spec, str) else None
                    deps.append(
                        ParsedDependency(
                            name=str(name)[:200],
                            version_requirement=ver[:120] if ver else None,
                            scope=scope,
                            ecosystem="pypi",
                            source_manifest=path,
                        )
                    )
    return deps


def _parse_pom_xml(path: str, content: str) -> list[ParsedDependency]:
    root = ET.fromstring(content)
    deps: list[ParsedDependency] = []
    for elem in root.iter():
        if elem.tag.endswith("dependency"):
            group_id = ""
            artifact_id = ""
            version = None
            scope = "production"
            for child in elem:
                tag = child.tag.split("}", 1)[-1]
                text_val = (child.text or "").strip()
                if tag == "groupId":
                    group_id = text_val
                elif tag == "artifactId":
                    artifact_id = text_val
                elif tag == "version" and text_val:
                    version = text_val
                elif tag == "scope" and text_val.lower() == "test":
                    scope = "development"
            if artifact_id:
                full_name = f"{group_id}:{artifact_id}" if group_id else artifact_id
                deps.append(
                    ParsedDependency(
                        name=full_name[:200],
                        version_requirement=version[:120] if version else None,
                        scope=scope,
                        ecosystem="maven",
                        source_manifest=path,
                    )
                )
    return deps


def _parse_go_mod(path: str, content: str) -> list[ParsedDependency]:
    deps: list[ParsedDependency] = []
    in_require_block = False
    for raw_line in content.splitlines():
        line = raw_line.split("//", 1)[0].strip()
        if not line:
            continue
        if line.startswith("require ("):
            in_require_block = True
            continue
        if in_require_block and line == ")":
            in_require_block = False
            continue
        if line.startswith("require "):
            line = line[len("require ") :].strip()
        elif not in_require_block:
            continue

        parts = line.split()
        if len(parts) >= 2:
            deps.append(
                ParsedDependency(
                    name=parts[0][:200],
                    version_requirement=parts[1][:120],
                    scope="production",
                    ecosystem="go",
                    source_manifest=path,
                )
            )
    return deps


def _parse_cargo_toml(path: str, content: str) -> list[ParsedDependency]:
    data = tomllib.loads(content)
    deps: list[ParsedDependency] = []
    for section, scope in (
        ("dependencies", "production"),
        ("dev-dependencies", "development"),
    ):
        mapping = data.get(section)
        if isinstance(mapping, dict):
            for name, spec in mapping.items():
                if isinstance(spec, str):
                    ver = spec
                elif isinstance(spec, dict) and isinstance(spec.get("version"), str):
                    ver = spec["version"]
                else:
                    ver = None
                deps.append(
                    ParsedDependency(
                        name=str(name)[:200],
                        version_requirement=ver[:120] if ver else None,
                        scope=scope,
                        ecosystem="cargo",
                        source_manifest=path,
                    )
                )
    return deps


def analyze_dependencies(
    file_contents: dict[str, str],
    all_file_paths: list[str],
) -> DependencyAnalysisResult:
    """Parse supported package manifests and report unsupported or invalid ones."""
    dependencies: list[ParsedDependency] = []
    warnings: list[str] = []

    for path, content in sorted(file_contents.items()):
        basename = path.rsplit("/", 1)[-1].lower()
        try:
            if basename == "package.json":
                dependencies.extend(_parse_package_json(path, content))
            elif basename == "requirements.txt":
                dependencies.extend(_parse_requirements_txt(path, content))
            elif basename == "pyproject.toml":
                dependencies.extend(_parse_pyproject_toml(path, content))
            elif basename == "pom.xml":
                dependencies.extend(_parse_pom_xml(path, content))
            elif basename == "go.mod":
                dependencies.extend(_parse_go_mod(path, content))
            elif basename == "cargo.toml":
                dependencies.extend(_parse_cargo_toml(path, content))
        except Exception:
            warnings.append(f"Failed to parse manifest '{path}' due to invalid syntax.")

    for path in sorted(all_file_paths):
        basename = path.rsplit("/", 1)[-1].lower()
        if basename in UNSUPPORTED_MANIFEST_BASENAMES:
            warnings.append(
                f"Manifest '{path}' was detected, but dependency parsing for '{basename}' is not supported in Phase 2."
            )

    return DependencyAnalysisResult(dependencies=dependencies, warnings=warnings)
