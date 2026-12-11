import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DepartmentCreate(BaseModel):
    """Request model for creating a new department."""

    name: str = Field(min_length=1, max_length=200)


class DepartmentRead(BaseModel):
    """Response model for reading department information."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    created_at: datetime
    updated_at: datetime
