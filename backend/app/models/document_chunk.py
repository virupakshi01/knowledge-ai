from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from pgvector.sqlalchemy import Vector
from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import settings
from app.db.base import Base, IdMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.document import Document


class DocumentChunk(IdMixin, TimestampMixin, Base):
    """One searchable piece of a document, with its embedding vector."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        # HNSW: an approximate nearest-neighbour index, so search stays fast with millions
        # of chunks. vector_cosine_ops = we compare vectors by cosine distance.
        Index(
            "ix_document_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    # Copied from the document so search can filter by organization without a join first.
    # Department and visibility are NOT copied: they're read from the document at search
    # time, so a permission change can never leave stale copies behind.
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    chunk_index: Mapped[int]  # position in the document: 0, 1, 2...
    section: Mapped[str | None] = mapped_column(String(300))  # e.g. "Leave › Carry-over"
    content: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int]
    embedding: Mapped[list[float]] = mapped_column(Vector(settings.embedding_dimensions))
    embedding_model: Mapped[str] = mapped_column(String(100))  # which model made the vector

    document: Mapped[Document] = relationship(back_populates="chunks")
