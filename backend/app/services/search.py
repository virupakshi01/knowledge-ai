"""Find the document chunks closest in meaning to a question, among documents the user may see.

Permissions are applied *inside* the query (WHERE ...), before ranking, so a chunk the user
can't see is never a candidate: it can't reach the prompt, the answer or the Sources list.
"""

import math
import uuid
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import Document, DocumentChunk, User
from app.models.enums import DocumentStatus
from app.services.documents import visible_to


@dataclass
class SearchHit:
    document_id: uuid.UUID
    document_title: str
    section: str | None
    content: str
    similarity: float  # cosine similarity: 1 = same meaning, 0 = unrelated


def search_chunks(
    db: Session,
    user: User,
    query_vector: list[float],
    *,
    embedding_model: str,
    limit: int,
    min_similarity: float,
) -> list[SearchHit]:
    """The best `limit` matches with at least `min_similarity`, best first."""
    stmt = (
        select(
            DocumentChunk.document_id,
            Document.title,
            DocumentChunk.section,
            DocumentChunk.content,
            DocumentChunk.embedding,
        )
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            visible_to(user),
            Document.status == DocumentStatus.READY,
            # Vectors from different models can't be compared: after switching models,
            # documents count only once they are re-indexed.
            DocumentChunk.embedding_model == embedding_model,
        )
    )

    if db.get_bind().dialect.name == "postgresql":
        # pgvector computes the distance and uses the HNSW index. "Iterative scan" (pgvector
        # 0.8+) keeps searching the index until enough rows pass the WHERE filter.
        db.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
        distance = DocumentChunk.embedding.cosine_distance(query_vector)
        rows = db.execute(stmt.add_columns(distance).order_by(distance).limit(limit)).all()
        hits = [SearchHit(r[0], r[1], r[2], r[3], similarity=1 - float(r[5])) for r in rows]
    else:
        # SQLite (tests) has no vector support: rank in Python. Fine for small data only.
        rows = db.execute(stmt).all()
        hits = sorted(
            (
                SearchHit(r[0], r[1], r[2], r[3], similarity=_cosine(query_vector, list(r[4])))
                for r in rows
            ),
            key=lambda hit: hit.similarity,
            reverse=True,
        )[:limit]

    return [hit for hit in hits if hit.similarity >= min_similarity]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norms = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norms if norms else 0.0
