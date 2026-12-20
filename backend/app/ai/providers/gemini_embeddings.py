"""Gemini embeddings, through the official `google-genai` SDK.

Two model generations behave differently (Gemini API docs, checked December 2026):
- gemini-embedding-001: a list of texts → one vector each (we send up to 100 per request).
  Supports task_type (RETRIEVAL_DOCUMENT / RETRIEVAL_QUERY). At sizes below 3072 the
  vectors must be normalized by the caller, which we do.
- gemini-embedding-2 and later: a list of texts → ONE combined vector, so we send one text
  per request. No task_type: the task goes into the text itself, and vectors come back
  normalized.
"""

import math
from typing import Any

from google import genai
from google.genai import errors, types

from app.ai.client import AIError
from app.ai.embeddings import EmbeddingKind, EmbeddingResult
from app.ai.providers.gemini import _to_ai_error

BATCH_SIZE = 100
TASK_TYPES = {"document": "RETRIEVAL_DOCUMENT", "query": "RETRIEVAL_QUERY"}


def _normalize(vector: list[float]) -> list[float]:
    """Scale to length 1, so cosine similarity compares direction only."""
    length = math.sqrt(sum(x * x for x in vector))
    return [x / length for x in vector] if length else vector


def _token_count(response: types.EmbedContentResponse, texts: list[str]) -> int:
    if response.usage_metadata and response.usage_metadata.prompt_token_count:
        return response.usage_metadata.prompt_token_count
    counted = [
        e.statistics.token_count
        for e in response.embeddings or []
        if e.statistics and e.statistics.token_count
    ]
    if counted:
        return int(sum(counted))
    return sum(len(t) for t in texts) // 4  # rough estimate: ~4 characters per token


class GeminiEmbedder:
    def __init__(
        self, model: str, dimensions: int, timeout: float, api_key: str | None = None
    ) -> None:
        self.model = model
        self.dimensions = dimensions
        options: dict[str, Any] = {"http_options": types.HttpOptions(timeout=int(timeout * 1000))}
        if api_key:
            options["api_key"] = api_key  # otherwise the SDK reads GEMINI_API_KEY
        self._client = genai.Client(**options)

    @property
    def _batches_texts(self) -> bool:
        return self.model.startswith("gemini-embedding-001")

    def embed(
        self, texts: list[str], kind: EmbeddingKind, title: str | None = None
    ) -> EmbeddingResult:
        vectors: list[list[float]] = []
        tokens = 0
        try:
            if self._batches_texts:
                for start in range(0, len(texts), BATCH_SIZE):
                    batch = texts[start : start + BATCH_SIZE]
                    response = self._client.models.embed_content(
                        model=self.model,
                        contents=batch,
                        config=types.EmbedContentConfig(
                            task_type=TASK_TYPES[kind],
                            output_dimensionality=self.dimensions,
                            title=title if kind == "document" else None,
                        ),
                    )
                    vectors += [_normalize(e.values or []) for e in response.embeddings or []]
                    tokens += _token_count(response, batch)
            else:
                for text in texts:
                    prefixed = (
                        f"title: {title or 'none'} | text: {text}"
                        if kind == "document"
                        else f"task: search result | query: {text}"
                    )
                    response = self._client.models.embed_content(
                        model=self.model,
                        contents=prefixed,
                        config=types.EmbedContentConfig(output_dimensionality=self.dimensions),
                    )
                    vectors += [e.values or [] for e in response.embeddings or []]
                    tokens += _token_count(response, [prefixed])
        except errors.APIError as exc:
            raise _to_ai_error(exc) from exc

        if len(vectors) != len(texts) or any(len(v) != self.dimensions for v in vectors):
            raise AIError("The embedding service returned an unexpected result")
        return EmbeddingResult(
            vectors=vectors, provider="gemini", model=self.model, input_tokens=tokens
        )
