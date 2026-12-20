"""The Gemini embedding adapter: real SDK types, fake embed_content."""

import math

import pytest
from google.genai import errors, types

from app.ai.client import AIError
from app.ai.embeddings import UnavailableEmbedder, _cached_embedder, get_embedder
from app.ai.providers.gemini_embeddings import BATCH_SIZE, GeminiEmbedder
from app.core.config import settings


def fake_gemini(monkeypatch: pytest.MonkeyPatch, model: str, dims: int = 4, error=None):
    embedder = GeminiEmbedder(model=model, dimensions=dims, timeout=10, api_key="test-key")
    calls: list[dict] = []

    def embed_content(**kwargs):
        calls.append(kwargs)
        if error:
            raise error
        contents = kwargs["contents"]
        texts = contents if isinstance(contents, list) else [contents]
        return types.EmbedContentResponse.model_validate(
            {
                "embeddings": [{"values": [3.0, 4.0] + [0.0] * (dims - 2)} for _ in texts],
                "usage_metadata": {"prompt_token_count": 10 * len(texts)},
            }
        )

    monkeypatch.setattr(embedder._client.models, "embed_content", embed_content)
    return embedder, calls


def test_embedding_001_batches_and_normalizes(monkeypatch: pytest.MonkeyPatch) -> None:
    embedder, calls = fake_gemini(monkeypatch, "gemini-embedding-001")
    texts = [f"chunk {i}" for i in range(BATCH_SIZE + 5)]

    result = embedder.embed(texts, "document", title="Leave policy")

    assert len(calls) == 2  # 100 + 5
    assert len(calls[0]["contents"]) == BATCH_SIZE
    config = calls[0]["config"]
    assert (config.task_type, config.output_dimensionality, config.title) == (
        "RETRIEVAL_DOCUMENT",
        4,
        "Leave policy",
    )
    assert len(result.vectors) == len(texts)
    assert result.vectors[0] == [0.6, 0.8, 0.0, 0.0]  # [3, 4] scaled to length 1
    assert math.isclose(sum(x * x for x in result.vectors[0]), 1.0)
    assert result.input_tokens == 10 * len(texts)
    assert (result.provider, result.model) == ("gemini", "gemini-embedding-001")


def test_embedding_001_query_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    embedder, calls = fake_gemini(monkeypatch, "gemini-embedding-001")

    embedder.embed(["How much leave?"], "query")

    assert calls[0]["config"].task_type == "RETRIEVAL_QUERY"
    assert calls[0]["config"].title is None


def test_embedding_2_sends_one_text_per_call_with_task_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    embedder, calls = fake_gemini(monkeypatch, "gemini-embedding-2")

    result = embedder.embed(["first", "second"], "document", title="Leave policy")
    embedder.embed(["How much leave?"], "query")

    assert [c["contents"] for c in calls] == [
        "title: Leave policy | text: first",
        "title: Leave policy | text: second",
        "task: search result | query: How much leave?",
    ]
    assert calls[0]["config"].task_type is None
    assert len(result.vectors) == 2


def test_embedding_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    busy = errors.ClientError(429, {"error": {"code": 429, "message": "slow down"}})
    embedder, _ = fake_gemini(monkeypatch, "gemini-embedding-001", error=busy)

    with pytest.raises(AIError, match="busy"):
        embedder.embed(["x"], "document")


def test_wrong_dimension_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    embedder, _ = fake_gemini(monkeypatch, "gemini-embedding-001", dims=4)
    embedder.dimensions = 8  # the API returned 4 numbers but we expect 8

    with pytest.raises(AIError, match="unexpected"):
        embedder.embed(["x"], "document")


def test_missing_key_gives_unavailable_embedder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "gemini_api_key", None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    _cached_embedder.cache_clear()

    embedder = get_embedder()

    assert isinstance(embedder, UnavailableEmbedder)
    with pytest.raises(AIError, match="not configured"):
        embedder.embed(["x"], "document")
    _cached_embedder.cache_clear()
