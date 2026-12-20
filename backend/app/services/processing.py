"""Background job: read an uploaded document, summarize it, and index it for search.

Runs after the upload response has been sent, so users don't wait for the AI.
Status goes uploaded → processing → ready (or failed, with processing_error saying why).
A new version re-runs everything and replaces the old chunks; deleting a document deletes
its chunks (ON DELETE CASCADE). So search never returns text from an old version.
"""

import logging
import uuid

from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from app.ai.chunking import Chunk, chunk_text
from app.ai.client import AIClient, AIError, AIResult
from app.ai.embeddings import Embedder, EmbeddingResult
from app.ai.extract import ExtractionError, extract_text
from app.ai.prompts import DOCUMENT_INSIGHTS_V1
from app.ai.schemas import DocumentInsights
from app.core.config import settings
from app.models import Document, DocumentChunk
from app.models.enums import DocumentStatus
from app.services.storage import Storage
from app.services.usage import record_embedding_usage, record_usage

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


def _record_costs(
    db: Session,
    organization_id: uuid.UUID,
    document: Document | None,
    summary: AIResult | None,
    embedding: EmbeddingResult | None,
) -> None:
    """Log every AI call that ran, even if its result is no longer needed: it was paid for."""
    document_id = document.id if document else None
    if summary is not None:
        record_usage(
            db,
            organization_id=organization_id,
            document_id=document_id,
            feature="document_insights",
            prompt=DOCUMENT_INSIGHTS_V1,
            usage=summary,
        )
    if embedding is not None:
        record_embedding_usage(
            db,
            organization_id=organization_id,
            document_id=document_id,
            feature="document_indexing",
            result=embedding,
        )


def _mark_failed(
    db: Session,
    document_id: uuid.UUID,
    organization_id: uuid.UUID,
    version: int,
    message: str,
    summary: AIResult | None = None,
) -> None:
    document = _reload(db, document_id)
    _record_costs(db, organization_id, document, summary, None)
    if document is not None and document.version == version:  # else: deleted or replaced
        document.status = DocumentStatus.FAILED
        document.processing_error = message[:500]
    db.commit()


def process_document(
    document_id: uuid.UUID,
    *,
    session_factory: sessionmaker[Session],
    storage: Storage,
    ai: AIClient,
    embedder: Embedder | None = None,
) -> None:
    """Extract text → summary + tags → split into chunks → embed → save it all at once."""
    with session_factory() as db:
        document = db.get(Document, document_id)
        if document is None:
            return
        document.status = DocumentStatus.PROCESSING
        document.processing_error = None
        db.commit()
        version, organization_id = document.version, document.organization_id

        summary: AIResult | None = None
        embedding: EmbeddingResult | None = None
        chunks: list[Chunk] = []
        try:
            with storage.open(document.storage_path) as file:
                text = extract_text(file.read(), document.content_type)
            if len(text) > settings.ai_max_document_chars:
                # Never cut a document short silently: a summary of half a policy misleads.
                raise ProcessingError(
                    f"Document is too long to summarize ({len(text):,} characters, "
                    f"limit {settings.ai_max_document_chars:,})"
                )
            summary = ai.generate_structured(
                DOCUMENT_INSIGHTS_V1, DocumentInsights, title=document.title, text=text
            )
            if embedder is not None:
                chunks = chunk_text(text, settings.chunk_size_tokens, settings.chunk_overlap_tokens)
                try:
                    embedding = embedder.embed(
                        [c.text for c in chunks], "document", title=document.title
                    )
                except AIError as exc:
                    raise AIError(f"Indexing for search failed: {exc}") from exc
        except (ExtractionError, ProcessingError, AIError) as exc:
            logger.warning("Processing document %s failed: %s", document_id, exc)
            _mark_failed(db, document_id, organization_id, version, str(exc), summary)
            return
        except Exception:
            logger.exception("Unexpected error processing document %s", document_id)
            _mark_failed(
                db, document_id, organization_id, version, "Unexpected error while processing"
            )
            return

        document = _reload(db, document_id)
        _record_costs(db, organization_id, document, summary, embedding)
        if document is not None and document.version == version:
            document.summary = summary.output.summary.strip()
            document.tags = clean_tags(summary.output.tags)
            document.extracted_text = text  # chat reads this instead of re-parsing the file
            if embedding is not None:
                _replace_chunks(db, document, chunks, embedding)
            document.status = DocumentStatus.READY
        db.commit()  # one transaction: search never sees a half-indexed document


def _replace_chunks(
    db: Session, document: Document, chunks: list[Chunk], embedding: EmbeddingResult
) -> None:
    """Swap the old version's chunks for the new ones, so answers never cite old text."""
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    db.add_all(
        DocumentChunk(
            document_id=document.id,
            organization_id=document.organization_id,
            chunk_index=chunk.index,
            section=chunk.section[:300] if chunk.section else None,
            content=chunk.text,
            token_count=chunk.token_count,
            embedding=vector,
            embedding_model=embedding.model,
        )
        for chunk, vector in zip(chunks, embedding.vectors, strict=True)
    )
    document.chunk_count = len(chunks)
