from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin


class AIUsage(IdMixin, TimestampMixin, Base):
    """One row per LLM call: what it was for, which prompt, how many tokens, what it cost."""

    __tablename__ = "ai_usage"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    # Kept when the document is deleted, so cost history stays complete.
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), index=True
    )

    feature: Mapped[str] = mapped_column(String(50))  # e.g. "document_insights"
    prompt_name: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[int]
    # server_default fills existing rows (all Anthropic) when the migration adds this column.
    provider: Mapped[str] = mapped_column(String(30), server_default="anthropic")
    model: Mapped[str] = mapped_column(String(100))

    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    cache_read_tokens: Mapped[int] = mapped_column(default=0)
    cache_write_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))  # None = unknown price
    request_id: Mapped[str | None] = mapped_column(String(100))  # quote it to Anthropic support
