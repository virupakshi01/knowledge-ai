import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import MessageFeedback, MessageRole


class ConversationCreate(BaseModel):
    # Leave out (or null) to "Ask the company": questions answered from all your documents.
    document_id: uuid.UUID | None = None


class ConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    document_id: uuid.UUID | None  # None = "Ask the company"
    document_title: str | None  # read from the model's @property
    created_at: datetime
    updated_at: datetime


class SourceRead(BaseModel):
    number: int  # the [n] used in the answer
    document_id: uuid.UUID
    document_title: str
    section: str | None
    similarity: float
    snippet: str | None = None  # a short quote from the chunk (older answers: none)
    cited: bool  # the answer refers to it


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: MessageRole
    content: str
    sources: list[SourceRead] | None = None
    follow_ups: list[str] | None = None
    feedback: MessageFeedback | None = None
    created_at: datetime


class ConversationDetail(ConversationRead):
    messages: list[MessageRead]


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class FeedbackUpdate(BaseModel):
    rating: MessageFeedback | None  # null removes the feedback
