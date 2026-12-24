"""Abstract LLM & Embedding provider interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelInformation:
    """Non-secret metadata describing the active LLM and embedding models."""

    provider: str
    llm_model: str
    embedding_provider: str
    embedding_model: str
    embedding_dimensions: int
    configured: bool


class AIProvider(ABC):
    """Provider abstraction so the RAG layer is decoupled from any single LLM vendor."""

    @abstractmethod
    def generate_answer(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_output_tokens: int,
    ) -> str:
        """Generate a grounded text answer given system and user prompts."""

    @abstractmethod
    def generate_embedding(self, texts: list[str]) -> list[list[float]]:
        """Generate vector embeddings for a batch of text chunks."""

    @abstractmethod
    def validate_connection(self) -> bool:
        """Return True when the provider is configured and ready for requests."""

    @abstractmethod
    def get_model_information(self) -> ModelInformation:
        """Return safe model metadata without exposing any API keys."""
