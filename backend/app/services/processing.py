"""Background job: read an uploaded document, ask the AI for a summary and tags, save them.

Runs after the upload response has been sent, so users don't wait for the AI.
Status goes uploaded → processing → ready (or failed, with processing_error saying why).
"""

import logging
import uuid

from sqlalchemy.orm import Session, sessionmaker

from app.ai.client import AIClient, AIError, AIResult
from app.ai.extract import ExtractionError, extract_text
from app.ai.pricing import estimate_cost
from app.ai.prompts import DOCUMENT_INSIGHTS_V1
from app.ai.schemas import DocumentInsights
from app.core.config import get_settings
from app.models import AIUsage, Document
from app.models.enums import DocumentStatus
from app.services.storage import Storage

logger = logging.getLogger(__name__)

MAX_TAGS = 8


class ProcessingError(Exception):
    pass


def clean_tags(tags: list[str]) -> list[str]:
    """Lowercase, trim, drop blanks and duplicates, keep the model's order."""
    seen: list[str] = []
    for tag in tags:
        tag = tag.strip().lower()[:40]
        if tag and tag not in seen:
            seen.append(tag)
    return seen[:MAX_TAGS]


def _reload(db: Session, document_id: uuid.UUID) -> Document | None:
    """Fetch the latest row: it may have changed or been deleted while the AI was working."""
    db.expire_all()
    return db.get(Document, document_id)


def _mark_failed(db: Session, document_id: uuid.UUID, version: int, message: str) -> None:
    document = _reload(db, document_id)
    if document is None or document.version != version:
        return  # deleted, or a newer upload has its own job
    document.status = DocumentStatus.FAILED
    document.processing_error = message[:500]
    db.commit()


def _record_usage(
    db: Session, organization_id: uuid.UUID, document_id: uuid.UUID | None, result: AIResult
) -> None:
    db.add(
        AIUsage(
            organization_id=organization_id,
            document_id=document_id,
            feature="document_insights",
            prompt_name=DOCUMENT_INSIGHTS_V1.name,
            prompt_version=DOCUMENT_INSIGHTS_V1.version,
            provider=result.provider,
            model=result.model,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cache_read_tokens=result.cache_read_tokens,
            cache_write_tokens=result.cache_write_tokens,
            cost_usd=estimate_cost(
                result.model,
                result.input_tokens,
                result.output_tokens,
                result.cache_read_tokens,
                result.cache_write_tokens,
            ),
            request_id=result.request_id,
        )
    )


def process_document(
    document_id: uuid.UUID,
    *,
    session_factory: sessionmaker[Session],
    storage: Storage,
    ai: AIClient,
) -> None:
    with session_factory() as db:
        document = db.get(Document, document_id)
        if document is None:
            return
        document.status = DocumentStatus.PROCESSING
        document.processing_error = None
        db.commit()
        version, organization_id = document.version, document.organization_id

        try:
            with storage.open(document.storage_path) as file:
                text = extract_text(file.read(), document.content_type)
            if len(text) > get_settings().ai_max_document_chars:
                # Never cut a document short silently: a summary of half a policy misleads.
                raise ProcessingError(
                    f"Document is too long to summarize ({len(text):,} characters, "
                    f"limit {get_settings().ai_max_document_chars:,})"
                )
            result = ai.generate_structured(
                DOCUMENT_INSIGHTS_V1, DocumentInsights, title=document.title, text=text
            )
        except (ExtractionError, ProcessingError, AIError) as exc:
            logger.warning("Processing document %s failed: %s", document_id, exc)
            _mark_failed(db, document_id, version, str(exc))
            return
        except Exception:
            logger.exception("Unexpected error processing document %s", document_id)
            _mark_failed(db, document_id, version, "Unexpected error while processing")
            return

        document = _reload(db, document_id)
        # Log the cost even if the result is no longer needed: the call was still paid for.
        _record_usage(db, organization_id, document.id if document else None, result)
        if document is not None and document.version == version:
            document.summary = result.output.summary.strip()
            document.tags = clean_tags(result.output.tags)
            document.status = DocumentStatus.READY
        db.commit()
