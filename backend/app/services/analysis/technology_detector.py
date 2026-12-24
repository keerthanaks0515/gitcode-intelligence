"""Deterministic evidence-based framework and technology detector."""

from __future__ import annotations

from dataclasses import dataclass

from app.services.analysis.dependency_analyzer import ParsedDependency


@dataclass(frozen=True)
class DetectedTechnology:
    """Detected technology backed by a concrete repository file or manifest."""

    name: str
    category: str
    evidence_file: str
    detection_method: str
    confidence: str  # high | medium


_NPM_TECH_MAP: dict[str, tuple[str, str]] = {
    "react": ("React", "Frontend Framework"),
    "react-dom": ("React", "Frontend Framework"),
    "next": ("Next.js", "Fullstack Framework"),
    "vite": ("Vite", "Build Tool"),
    "vue": ("Vue", "Frontend Framework"),
    "@angular/core": ("Angular", "Frontend Framework"),
    "express": ("Express", "Backend Framework"),
    "tailwindcss": ("Tailwind CSS", "Styling"),
    "typescript": ("TypeScript", "Language Tooling"),
    "vitest": ("Vitest", "Testing"),
}

_PYPI_TECH_MAP: dict[str, tuple[str, str]] = {
    "fastapi": ("FastAPI", "Backend Framework"),
    "django": ("Django", "Backend Framework"),
    "flask": ("Flask", "Backend Framework"),
    "sqlalchemy": ("SQLAlchemy", "ORM / Database"),
    "pydantic": ("Pydantic", "Validation"),
    "psycopg": ("PostgreSQL", "Database"),
    "psycopg2": ("PostgreSQL", "Database"),
    "psycopg2-binary": ("PostgreSQL", "Database"),
    "asyncpg": ("PostgreSQL", "Database"),
    "pymongo": ("MongoDB", "Database"),
    "motor": ("MongoDB", "Database"),
    "pytest": ("pytest", "Testing"),
}


def detect_technologies(
    *,
    all_file_paths: list[str],
    file_contents: dict[str, str],
    dependencies: list[ParsedDependency],
) -> list[DetectedTechnology]:
    """Detect frameworks, databases, and tools solely from manifest/config evidence."""
    found: dict[tuple[str, str], DetectedTechnology] = {}

    def add(
        name: str,
        category: str,
        evidence_file: str,
        detection_method: str,
        confidence: str = "high",
    ) -> None:
        key = (name, evidence_file)
        if key not in found:
            found[key] = DetectedTechnology(
                name=name,
                category=category,
                evidence_file=evidence_file,
                detection_method=detection_method,
                confidence=confidence,
            )

    # 1. File presence evidence (configs & containers)
    for path in sorted(all_file_paths):
        basename = path.rsplit("/", 1)[-1].lower()
        if basename == "dockerfile":
            add("Docker", "Containerization", path, "Dockerfile presence")
        elif basename in {"docker-compose.yml", "docker-compose.yaml"}:
            add("Docker Compose", "Containerization", path, "Compose file presence")
            compose_text = file_contents.get(path, "").lower()
            if "postgres" in compose_text:
                add("PostgreSQL", "Database", path, "Docker Compose service image")
            if "mongo" in compose_text:
                add("MongoDB", "Database", path, "Docker Compose service image")
        elif basename == "tsconfig.json":
            add("TypeScript", "Language Tooling", path, "tsconfig.json presence")
        elif basename.startswith("vite.config."):
            add("Vite", "Build Tool", path, "Vite config presence")
        elif basename.startswith("next.config."):
            add("Next.js", "Fullstack Framework", path, "Next.js config presence")
        elif basename == "angular.json":
            add("Angular", "Frontend Framework", path, "angular.json presence")
        elif basename == "package.json":
            add("Node.js", "Runtime / Ecosystem", path, "package.json presence", "medium")
        elif basename == "go.mod":
            add("Go", "Runtime / Ecosystem", path, "go.mod presence")
        elif basename == "cargo.toml":
            add("Rust", "Runtime / Ecosystem", path, "Cargo.toml presence")

    # 2. Dependency evidence
    for dep in dependencies:
        dep_key = dep.name.lower().split("[", 1)[0]
        if dep.ecosystem == "npm" and dep_key in _NPM_TECH_MAP:
            tech_name, category = _NPM_TECH_MAP[dep_key]
            add(tech_name, category, dep.source_manifest, f"npm dependency '{dep.name}'")
        elif dep.ecosystem == "pypi" and dep_key in _PYPI_TECH_MAP:
            tech_name, category = _PYPI_TECH_MAP[dep_key]
            add(tech_name, category, dep.source_manifest, f"PyPI dependency '{dep.name}'")
        elif dep.ecosystem == "maven" and "spring-boot" in dep_key:
            add("Spring Boot", "Backend Framework", dep.source_manifest, f"Maven dependency '{dep.name}'")
        elif dep.ecosystem == "maven" and "postgresql" in dep_key:
            add("PostgreSQL", "Database", dep.source_manifest, f"Maven dependency '{dep.name}'")

    return sorted(found.values(), key=lambda t: (t.category, t.name, t.evidence_file))
