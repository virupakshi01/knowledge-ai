from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IdMixin, TimestampMixin
from app.models.enums import DocumentStatus, DocumentVisibility, enum_column

if TYPE_CHECKING:
    from app.models.department import Department  # noqa: F401
    from app.models.user import User  # noqa: F401


class Document(Base, IdMixin, TimestampMixin):
    """SQLAlchemy model for the documents table."""

    """A file or piece of content that belongs to an organization."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(
            "visibility <> 'department' OR department_id IS NOT NULL", name="department_required"
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"), index=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("departments.id", ondelete="SET NULL"), index=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)

    title: Mapped[str] = mapped_column(String(200))
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    storage_path: Mapped[str] = mapped_column(String(500))
    version: Mapped[int] = mapped_column(default=1)

    visibility: Mapped[DocumentVisibility] = mapped_column(
        enum_column(DocumentVisibility), default=DocumentVisibility.ALL_STAFF
    )
    status: Mapped[DocumentStatus] = mapped_column(
        enum_column(DocumentStatus), default=DocumentStatus.UPLOADED
    )

    owner: Mapped[User] = relationship()
    department: Mapped[Department | None] = relationship()
