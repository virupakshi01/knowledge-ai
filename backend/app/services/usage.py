"""Write one ai_usage row per AI call: feature, prompt version, provider, tokens, cost."""

import uuid
from typing import Protocol

from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingResult
from app.ai.pricing import estimate_cost
from app.ai.prompts import PromptTemplate
from app.models import AIUsage


class UsageInfo(Protocol):
    """Both AIResult (summaries) and ChatDone (chat) carry these fields."""

    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    request_id: str | None


def record_usage(
    db: Session,
    *,
    organization_id: uuid.UUID,
    document_id: uuid.UUID | None,
    feature: str,
    prompt: PromptTemplate,
    usage: UsageInfo,
) -> None:
    """Add the row to the session; the caller commits."""
    db.add(
        AIUsage(
            organization_id=organization_id,
            document_id=document_id,
            feature=feature,
            prompt_name=prompt.name,
            prompt_version=prompt.version,
            provider=usage.provider,
            model=usage.model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_tokens,
            cache_write_tokens=usage.cache_write_tokens,
            cost_usd=estimate_cost(
                usage.model,
                usage.input_tokens,
                usage.output_tokens,
                usage.cache_read_tokens,
                usage.cache_write_tokens,
            ),
            request_id=usage.request_id,
        )
    )


def record_embedding_usage(
    db: Session,
    *,
    organization_id: uuid.UUID,
    document_id: uuid.UUID | None,
    feature: str,
    result: EmbeddingResult,
) -> None:
    """Embeddings have input tokens only, and no prompt template."""
    db.add(
        AIUsage(
            organization_id=organization_id,
            document_id=document_id,
            feature=feature,
            prompt_name="embedding",
            prompt_version=0,
            provider=result.provider,
            model=result.model,
            input_tokens=result.input_tokens,
            output_tokens=0,
            cost_usd=estimate_cost(result.model, result.input_tokens, 0),
            request_id=None,
        )
    )
