import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import DocumentStatus, DocumentVisibility


class DocumentRead(BaseModel):
    """Document metadata. storage_path stays internal: clients download through the API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    filename: str
    content_type: str
    size_bytes: int
    version: int
    visibility: DocumentVisibility
    status: DocumentStatus
    summary: str | None
    tags: list[str] | None
    processing_error: str | None
    chunk_count: int  # sections indexed for search (0 = not searchable yet)
    department_id: uuid.UUID | None
    owner_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class ReindexResult(BaseModel):
    scheduled: int  # how many documents were queued for re-processing
