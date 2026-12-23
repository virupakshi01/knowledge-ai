from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IdMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.message import Message
    from app.models.user import User


class Conversation(IdMixin, TimestampMixin, Base):
    """One chat thread between a user and the AI assistant.

    With a document: "chat with this document". Without (document_id is NULL): "Ask the
    company", answered from every document the user may see.
    """

    __tablename__ = "conversations"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # Deleting the document deletes its chats: they make no sense without it.
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200), default="New conversation")

    user: Mapped[User] = relationship(back_populates="conversations")
    document: Mapped[Document | None] = relationship()
    # Messages come back oldest first; deleting a conversation deletes its messages.
    messages: Mapped[list[Message]] = relationship(
        back_populates="conversation",
        order_by="Message.created_at",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    @property
    def document_title(self) -> str | None:
        return self.document.title if self.document else None
