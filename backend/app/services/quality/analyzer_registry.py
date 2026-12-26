"""Registry of active Phase 6.2 code quality analyzers and their installed versions."""

from __future__ import annotations

from dataclasses import dataclass

from app.services.quality.radon_analyzer import RadonAnalyzer, get_radon_version
from app.services.quality.ruff_analyzer import RuffAnalyzer, get_ruff_version


@dataclass(frozen=True)
class RegisteredAnalyzers:
    """Active analyzers and their resolved runtime versions."""

    radon: RadonAnalyzer
    ruff: RuffAnalyzer

    def get_versions(self) -> dict[str, str]:
        versions: dict[str, str] = {}
        rv = self.radon.get_version() or get_radon_version()
        if rv:
            versions["radon"] = rv
        rfv = self.ruff.get_version() or get_ruff_version()
        if rfv:
            versions["ruff"] = rfv
        return versions

    def names(self) -> tuple[str, ...]:
        return (self.radon.name, self.ruff.name)


_DEFAULT_REGISTRY = RegisteredAnalyzers(
    radon=RadonAnalyzer(),
    ruff=RuffAnalyzer(),
)


def get_analyzer_registry() -> RegisteredAnalyzers:
    """Return the active Phase 6.2 analyzer registry."""
    return _DEFAULT_REGISTRY
