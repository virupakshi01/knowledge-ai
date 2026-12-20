"""Embeddings: turning text into vectors (lists of numbers) so similar meanings are close.

"How many vacation days do I get?" and "Employees receive 25 days of annual leave" share few
words, but their vectors point in nearly the same direction. That's what makes semantic
search work. Claude doesn't offer embeddings, so this is a separate provider (Gemini by
default) behind its own small interface, like AIClient.
"""

import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal, Protocol

from app.ai.client import AIError
from app.core.config import settings

logger = logging.getLogger(__name__)

EmbeddingKind = Literal["document", "query"]


@dataclass
class EmbeddingResult:
    vectors: list[list[float]]  # one per input text, in the same order
    provider: str
    model: str
    input_tokens: int


class Embedder(Protocol):
    model: str
    dimensions: int

    def embed(
        self, texts: list[str], kind: EmbeddingKind, title: str | None = None
    ) -> EmbeddingResult:
        """Embed texts. kind="document" for chunks being stored, "query" for a question.
        Raises AIError."""
        ...


class UnavailableEmbedder:
    """Used when the embedding provider can't be set up (usually a missing API key)."""

    def __init__(self, reason: str, model: str, dimensions: int) -> None:
        self.reason, self.model, self.dimensions = reason, model, dimensions

    def embed(
        self, texts: list[str], kind: EmbeddingKind, title: str | None = None
    ) -> EmbeddingResult:
        raise AIError(self.reason)


@lru_cache
def _cached_embedder(provider: str, model: str, dimensions: int) -> Embedder:
    try:
        if provider == "gemini":
            from app.ai.providers.gemini_embeddings import GeminiEmbedder

            return GeminiEmbedder(
                model=model,
                dimensions=dimensions,
                timeout=settings.ai_timeout_seconds,
                api_key=settings.gemini_api_key,
            )
        raise ValueError(f"Unknown embedding provider: {provider}")
    except Exception as exc:
        logger.error("Could not set up embedding provider %r: %s", provider, exc)
        return UnavailableEmbedder(
            f"Embedding provider '{provider}' is not configured (check its API key)",
            model,
            dimensions,
        )


def get_embedder() -> Embedder | None:
    """FastAPI dependency. None when AI is turned off. Tests override it with a fake."""
    if not settings.ai_enabled:
        return None
    return _cached_embedder(
        settings.embedding_provider, settings.embedding_model, settings.embedding_dimensions
    )
