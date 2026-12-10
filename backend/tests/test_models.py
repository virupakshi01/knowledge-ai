from sqlalchemy.orm import configure_mappers

import app.models  # noqa: F401
from app.db.base import Base
from app.models import User
from app.models.enums import UserRole


def test_all_tables_registered():
    """Test that all tables are registered in the metadata."""
    assert set(Base.metadata.tables) == {
        "organizations",
        "departments",
        "users",
        "documents",
        "conversations",
        "messages",
    }


def test_relationships_are_valid():
    """Test that all relationships are valid and mappers can be configured."""
    configure_mappers()


def test_python_defaults() -> None:
    """Test that the default values for UserRole are set correctly."""
    column_default = User.__table__.c.role.default
    assert column_default is not None, "Default value for UserRole is not set."
    assert column_default.arg == UserRole.EMPLOYEE
