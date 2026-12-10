from enum import StrEnum

from sqlalchemy import Enum


class UserRole(StrEnum):
    EMPLOYEE = "employee"
    DEPARTMENT_ADMIN = "department_admin"
    ORG_ADMIN = "org_admin"


class DocumentVisibility(StrEnum):
    ALL_STAFF = "all_staff"  # everyone in the organization can access
    DEPARTMENT = "department"  # only members of the department can access


class DocumentStatus(StrEnum):
    UPLOADED = "uploaded"  # file save not processed yet
    PROCESSING = "processing"  # ai pipeline running
    READY = "ready"  # searchable
    FAILED = "failed"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


def enum_column(enum_cls: type[StrEnum]) -> Enum:
    """Helper function to create a SQLAlchemy Enum column from a StrEnum."""
    return Enum(
        enum_cls,
        native_enum=False,
        length=30,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )
