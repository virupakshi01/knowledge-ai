"""Model checks that don't need a running database."""

from sqlalchemy.orm import configure_mappers

import app.models  # noqa: F401  (registers every model)
from app.db.base import Base
from app.models import User
from app.models.enums import UserRole


def test_all_tables_registered() -> None:
    assert set(Base.metadata.tables) == {
        "ai_usage",
        "document_chunks",
        "organizations",
        "departments",
        "users",
        "documents",
        "conversations",
        "messages",
    }


def test_relationships_are_valid() -> None:
    # Raises if any relationship / back_populates pair is wrong.
    configure_mappers()


def test_enums_store_values_not_names() -> None:
    role_column = Base.metadata.tables["users"].c.role
    assert role_column.type.enums == ["employee", "department_admin", "org_admin"]


def test_python_defaults() -> None:
    column_default = User.__table__.c.role.default
    assert column_default is not None
    assert column_default.arg == UserRole.EMPLOYEE
