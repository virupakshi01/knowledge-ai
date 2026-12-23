from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IdMixin, TimestampMixin
from app.models.enums import MessageFeedback, MessageRole, enum_column

if TYPE_CHECKING:
    from app.models.conversation import Conversation


class Message(IdMixin, TimestampMixin, Base):
    """One message in a conversation: a question from the user or an answer from the AI."""

    __tablename__ = "messages"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[MessageRole] = mapped_column(enum_column(MessageRole))
    content: Mapped[str] = mapped_column(Text)  # Text = no length limit
    # "Ask the company" answers only: the documents found ([{"number": 1, "document_id":
    # ..., "document_title": ..., "section": ..., "similarity": 0.81, "cited": true}]),
    # suggested next questions, and the user's thumbs up / down.
    sources: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    follow_ups: Mapped[list[str] | None] = mapped_column(JSON)
    feedback: Mapped[MessageFeedback | None] = mapped_column(enum_column(MessageFeedback))

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
