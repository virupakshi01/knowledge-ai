from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IdMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.organizations import Organization  # noqa: F401
    from app.models.user import User  # noqa: F401


class Department(Base, IdMixin, TimestampMixin):
    """SQLAlchemy model for the departments table."""

    """A team inside an organization. e.g. HR or IT control who sees the document."""

    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))

    organization: Mapped[Organization] = relationship(back_populates="departments")
    users: Mapped[list[User]] = relationship(back_populates="department")
