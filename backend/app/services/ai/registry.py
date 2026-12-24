"""AI provider factory resolving the configured LLM/embedding provider."""

from __future__ import annotations

from app.core.config import get_settings
from app.core.exceptions import AIConfigurationError
from app.services.ai.base import AIProvider
from app.services.ai.gemini_provider import GeminiProvider


def get_ai_provider() -> AIProvider:
    """Return the configured AIProvider instance."""
    settings = get_settings()
    provider_name = settings.ai_provider.strip().lower()
    if provider_name == "gemini":
        return GeminiProvider(settings)
    raise AIConfigurationError(
        f"Unsupported AI_PROVIDER '{settings.ai_provider}'. Supported providers: gemini."
    )
