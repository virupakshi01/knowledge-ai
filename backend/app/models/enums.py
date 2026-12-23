"""Fixed sets of values used by the models.

StrEnum members are real strings, so UserRole.ORG_ADMIN == "org_admin" is True
and they turn into plain JSON strings in API responses.
"""

from enum import StrEnum

from sqlalchemy import Enum


class UserRole(StrEnum):
    EMPLOYEE = "employee"
    DEPARTMENT_ADMIN = "department_admin"
    ORG_ADMIN = "org_admin"


class DocumentVisibility(StrEnum):
    ALL_STAFF = "all_staff"  # everyone in the organization
    DEPARTMENT = "department"  # only members of the document's department


class DocumentStatus(StrEnum):
    UPLOADED = "uploaded"  # file saved, not processed yet
    PROCESSING = "processing"  # AI pipeline running (Phase 2/3)
    READY = "ready"  # searchable
    FAILED = "failed"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class MessageFeedback(StrEnum):
    UP = "up"  # helpful
    DOWN = "down"  # wrong or not helpful


def enum_column(enum_cls: type[StrEnum]) -> Enum:
    """Store an enum as a plain VARCHAR holding its value ("org_admin").

    native_enum=False avoids Postgres ENUM types, which are awkward to change in migrations.
    values_callable stores the value ("org_admin") instead of the name ("ORG_ADMIN").
    """
    return Enum(
        enum_cls,
        native_enum=False,
        length=30,
        values_callable=lambda members: [m.value for m in members],
        validate_strings=True,
    )
