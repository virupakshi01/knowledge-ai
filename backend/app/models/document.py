from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import JSON, BigInteger, CheckConstraint, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IdMixin, TimestampMixin
from app.models.enums import DocumentStatus, DocumentVisibility, enum_column

if TYPE_CHECKING:
    from app.models.department import Department
    from app.models.document_chunk import DocumentChunk
    from app.models.user import User


class Document(IdMixin, TimestampMixin, Base):
    """An uploaded file's metadata. The file itself lives on disk or in S3 (storage_path)."""

    __tablename__ = "documents"
    __table_args__ = (
        # A department-only document must say which department.
        CheckConstraint(
            "visibility <> 'department' OR department_id IS NOT NULL",
            name="department_required",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("departments.id", ondelete="SET NULL"), index=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)

    title: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str] = mapped_column(String(255))  # original name, e.g. "leave-policy.pdf"
    content_type: Mapped[str] = mapped_column(String(100))  # e.g. "application/pdf"
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    storage_path: Mapped[str] = mapped_column(String(500))  # where the file is stored
    version: Mapped[int] = mapped_column(default=1)

    visibility: Mapped[DocumentVisibility] = mapped_column(
        enum_column(DocumentVisibility), default=DocumentVisibility.ALL_STAFF
    )
    status: Mapped[DocumentStatus] = mapped_column(
        enum_column(DocumentStatus), default=DocumentStatus.UPLOADED
    )

    # Filled in by the AI pipeline (step 7).
    summary: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[list[str] | None] = mapped_column(JSON)
    processing_error: Mapped[str | None] = mapped_column(String(500))  # why status is "failed"
    # Plain text pulled out of the file during processing; chat reads it instead of
    # re-parsing the PDF/DOCX on every question.
    extracted_text: Mapped[str | None] = mapped_column(Text, deferred=True)
    # How many search chunks the document has (0 = not indexed yet).
    chunk_count: Mapped[int] = mapped_column(default=0, server_default="0")

    owner: Mapped[User] = relationship()
    department: Mapped[Department | None] = relationship()
    # Deleting a document deletes its chunks (Postgres does it via ON DELETE CASCADE).
    chunks: Mapped[list[DocumentChunk]] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True
    )
