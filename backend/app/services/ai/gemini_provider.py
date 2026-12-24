"""Google Gemini API provider implemented using the official google-genai SDK."""

from __future__ import annotations

import logging
import re

from app.core.config import Settings
from app.core.exceptions import (
    AIConfigurationError,
    ExternalServiceError,
    RateLimitError,
    ValidationError,
)
from app.services.ai.base import AIProvider, ModelInformation

logger = logging.getLogger(__name__)

_RETRY_IN_RE = re.compile(r"retry\s+(?:in|after)\s+(\d+(?:\.\d+)?)\s*(?:s|sec|seconds)?", re.IGNORECASE)


def _extract_retry_after(exc: Exception) -> float | None:
    """Extract Retry-After seconds from HTTP headers or error message if present."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) if response is not None else None
    if headers:
        raw_header = headers.get("retry-after") or headers.get("Retry-After")
        if raw_header is not None:
            try:
                val = float(raw_header)
                if val > 0:
                    return val
            except (TypeError, ValueError):
                pass
    match = _RETRY_IN_RE.search(str(exc))
    if match:
        try:
            val = float(match.group(1))
            if val > 0:
                return val
        except ValueError:
            pass
    return None


class GeminiProvider(AIProvider):
    """Hosted LLM and embedding provider backed by the official google-genai SDK."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = None

    def _get_client(self):
        if not self._settings.ai_enabled:
            raise AIConfigurationError(
                "AI features are disabled (AI_ENABLED=false). Enable AI_ENABLED=true and configure GEMINI_API_KEY."
            )
        if not self._settings.gemini_api_key:
            raise AIConfigurationError(
                "GEMINI_API_KEY is not configured. Add GEMINI_API_KEY in environment variables to enable Gemini."
            )
        if self._client is None:
            try:
                from google import genai
                from google.genai import types
            except ImportError as exc:
                raise ExternalServiceError(
                    "google-genai SDK is not installed in this environment."
                ) from exc

            timeout_ms = int(self._settings.ai_request_timeout * 1000)
            self._client = genai.Client(
                api_key=self._settings.gemini_api_key,
                http_options=types.HttpOptions(timeout=timeout_ms),
            )
        return self._client

    def _translate_sdk_error(self, exc: Exception, operation: str) -> Exception:
        msg = str(exc).lower()
        code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
        logger.warning("Gemini %s failed: %s (code=%s)", operation, exc.__class__.__name__, code)

        if (
            code == 429
            or "429" in msg
            or "quota" in msg
            or "rate" in msg
            or "resource_exhausted" in msg
        ):
            retry_after = _extract_retry_after(exc)
            return RateLimitError(
                "Gemini API rate limit or quota exceeded. Please wait and resume indexing.",
                retry_after_seconds=retry_after,
            )
        if (
            code in {401, 403}
            or "401" in msg
            or "403" in msg
            or "api_key" in msg
            or "api key" in msg
            or "permission" in msg
            or "unauthenticated" in msg
        ):
            return AIConfigurationError(
                "Gemini API rejected the configured credentials. Verify GEMINI_API_KEY."
            )
        if code == 404 or "not_found" in msg or "is not found" in msg:
            return ExternalServiceError(
                f"Configured Gemini model is unavailable or not found during {operation}."
            )
        if code == 400 or "invalid_argument" in msg or "bad request" in msg:
            return ValidationError(
                f"Gemini API rejected the {operation} request as invalid."
            )
        return ExternalServiceError(
            f"Gemini API failed during {operation}. Please try again later."
        )

    def generate_answer(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_output_tokens: int,
    ) -> str:
        client = self._get_client()
        from google.genai import types

        try:
            response = client.models.generate_content(
                model=self._settings.gemini_model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    max_output_tokens=max_output_tokens,
                    temperature=0.2,
                ),
            )
            text = (getattr(response, "text", None) or "").strip()
            if not text:
                raise ExternalServiceError("Gemini returned an empty response.")
            return text
        except (AIConfigurationError, ValidationError, RateLimitError, ExternalServiceError):
            raise
        except Exception as exc:
            raise self._translate_sdk_error(exc, "text generation") from exc

    def generate_embedding(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        client = self._get_client()
        from google.genai import types

        try:
            response = client.models.embed_content(
                model=self._settings.embedding_model,
                contents=texts,
                config=types.EmbedContentConfig(
                    output_dimensionality=self._settings.embedding_dimensions,
                ),
            )
            embeddings = getattr(response, "embeddings", None) or []
            vectors: list[list[float]] = []
            for emb in embeddings:
                values = getattr(emb, "values", None)
                if not values:
                    raise ExternalServiceError("Gemini embedding response was missing vector values.")
                vectors.append([float(v) for v in values])
            if len(vectors) != len(texts):
                raise ExternalServiceError("Gemini embedding count did not match input batch size.")
            return vectors
        except (AIConfigurationError, ValidationError, RateLimitError, ExternalServiceError):
            raise
        except Exception as exc:
            raise self._translate_sdk_error(exc, "embedding generation") from exc

    def validate_connection(self) -> bool:
        return bool(self._settings.ai_enabled and self._settings.gemini_api_key)

    def get_model_information(self) -> ModelInformation:
        return ModelInformation(
            provider="gemini",
            llm_model=self._settings.gemini_model,
            embedding_provider=self._settings.embedding_provider,
            embedding_model=self._settings.embedding_model,
            embedding_dimensions=self._settings.embedding_dimensions,
            configured=self.validate_connection(),
        )
