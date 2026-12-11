import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.enums import UserRole


class UserCreate(BaseModel):
    """An org admin adds a new user to their organization."""

    model_config = ConfigDict(from_attributes=True)

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=8, max_length=128)
    role: UserRole = UserRole.EMPLOYEE
    department_id: uuid.UUID | None = None


class UserRead(BaseModel):
    """what the API retuns. No hashed password: response models decid what leaves the server"""

    model_config = ConfigDict(from_attributes=True)  # Build it from a SQLAlchemy object

    id: uuid.UUID
    organization_id: uuid.UUID
    department_id: uuid.UUID | None = None
    email: EmailStr
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime
    updated_at: datetime
