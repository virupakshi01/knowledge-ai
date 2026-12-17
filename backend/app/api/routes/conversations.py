import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, sessionmaker

from app.ai.client import AIClient, get_chat_ai_client
from app.api.deps import CurrentUser, DbSession
from app.core.errors import AppError
from app.db.session import get_session_factory
from app.models import Conversation
from app.schemas.conversation import (
    ConversationCreate,
    ConversationDetail,
    ConversationRead,
    MessageCreate,
)
from app.services import chat as chat_service
from app.services.storage import Storage, get_storage

router = APIRouter(prefix="/conversations", tags=["chat"])

ChatAIDep = Annotated[AIClient | None, Depends(get_chat_ai_client)]
StorageDep = Annotated[Storage, Depends(get_storage)]
SessionFactoryDep = Annotated[sessionmaker[Session], Depends(get_session_factory)]


@router.post("", response_model=ConversationRead, status_code=status.HTTP_201_CREATED)
def create_conversation(data: ConversationCreate, user: CurrentUser, db: DbSession) -> Conversation:
    """Start a chat about a document the user can see."""
    return chat_service.create_conversation(db, user, data.document_id)


@router.get("", response_model=list[ConversationRead])
def list_conversations(user: CurrentUser, db: DbSession) -> list[Conversation]:
    """The current user's chats, most recent first."""
    return chat_service.list_conversations(db, user)


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Conversation:
    return chat_service.get_conversation(db, user, conversation_id)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    chat_service.delete_conversation(db, user, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{conversation_id}/messages")
def send_message(
    conversation_id: uuid.UUID,
    data: MessageCreate,
    user: CurrentUser,
    db: DbSession,
    ai: ChatAIDep,
    storage: StorageDep,
    session_factory: SessionFactoryDep,
) -> StreamingResponse:
    """Ask a question. The answer streams back as Server-Sent Events (text/event-stream)."""
    # Check everything that can fail *before* streaming starts, so these come back as normal
    # HTTP errors (404, 400) instead of an error event halfway through a stream.
    conversation = chat_service.get_conversation(db, user, conversation_id)
    chat_service.check_can_chat(conversation)
    if ai is None:
        raise AppError("AI is turned off")

    events = chat_service.stream_reply(
        conversation.id,
        data.content.strip(),
        session_factory=session_factory,
        storage=storage,
        ai=ai,
    )
    return StreamingResponse(
        chat_service.close_on_disconnect(events),
        media_type="text/event-stream",
        # Tell browsers and proxies not to buffer or cache: each event should arrive at once.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
