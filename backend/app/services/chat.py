"""Conversations (chat with one document, or "Ask the company"), history, streaming answers.

"Ask the company" answers are built in services/ask.py; the shared pieces live here.

Answers stream to the browser as Server-Sent Events (SSE): a plain HTTP response that stays
open and sends small text events as the model writes:

    event: start   data: {"message_id": "..."}          the question was saved
    event: delta   data: {"text": "Employees get "}     a piece of the answer (many of these)
    event: done    data: {"message_id": "...", "truncated": false}
    event: error   data: {"message": "The AI service is busy..."}
"""

import json
import logging
import uuid
from collections.abc import AsyncIterator, Iterator

import anyio
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload, sessionmaker
from starlette.concurrency import run_in_threadpool

from app.ai.client import AIClient, AIError, ChatDone, ChatMessage
from app.ai.extract import ExtractionError, extract_text
from app.ai.prompts import CHAT_WITH_DOCUMENT_V1
from app.core.config import settings
from app.core.errors import AppError, NotFoundError
from app.models import Conversation, Document, Message, User
from app.models.enums import DocumentStatus, MessageFeedback, MessageRole
from app.schemas.conversation import ConversationDetail
from app.services.documents import can_view, get_visible_document, visible_to
from app.services.storage import Storage
from app.services.usage import record_usage

logger = logging.getLogger(__name__)

STOPPED_NOTE = "\n\n(Answer stopped)"


# ---------- conversations ----------


ASK_TITLE = "Ask the company"


def create_conversation(db: Session, user: User, document_id: uuid.UUID | None) -> Conversation:
    if document_id is None:
        conversation = Conversation(user_id=user.id, document_id=None, title=ASK_TITLE)
    else:
        document = get_visible_document(db, user, document_id)
        if document.status != DocumentStatus.READY:
            raise AppError("This document isn't ready for chat yet. Wait for its summary.")
        conversation = Conversation(user_id=user.id, document_id=document.id, title=document.title)
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


def list_conversations(db: Session, user: User) -> list[Conversation]:
    stmt = (
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .options(selectinload(Conversation.document))  # one extra query, not one per row
        .order_by(Conversation.updated_at.desc())
    )
    # Hide chats about documents the user can no longer see (e.g. moved to another department).
    return [c for c in db.scalars(stmt) if _may_open(user, c)]


def _may_open(user: User, conversation: Conversation) -> bool:
    if conversation.user_id != user.id:
        return False
    return conversation.document is None or can_view(user, conversation.document)


def get_conversation(db: Session, user: User, conversation_id: uuid.UUID) -> Conversation:
    """Only the owner, and only while they can still see the document. Otherwise 404."""
    conversation = db.get(Conversation, conversation_id)
    if conversation is None or not _may_open(user, conversation):
        raise NotFoundError("Conversation not found")
    return conversation


def conversation_detail(db: Session, user: User, conversation: Conversation) -> ConversationDetail:
    """The conversation for the API, without sources the user may no longer see.

    Saved answers keep quotes from their sources. If a document was deleted, or moved to a
    department the user isn't in, its quotes must not stay readable in old conversations.
    """
    detail = ConversationDetail.model_validate(conversation)
    ids = {s.document_id for m in detail.messages for s in m.sources or []}
    if ids:
        stmt = select(Document.id).where(Document.id.in_(ids), visible_to(user))
        visible = set(db.scalars(stmt))
        for message in detail.messages:
            if message.sources:
                message.sources = [s for s in message.sources if s.document_id in visible]
    return detail


def delete_conversation(db: Session, user: User, conversation_id: uuid.UUID) -> None:
    db.delete(get_conversation(db, user, conversation_id))
    db.commit()


def check_can_chat(conversation: Conversation) -> None:
    document = conversation.document
    if document is not None and document.status != DocumentStatus.READY:
        raise AppError("This document is being updated. Try again when it's ready.")


def set_feedback(
    db: Session,
    user: User,
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    rating: MessageFeedback | None,
) -> Message:
    """Thumbs up / down on one of the assistant's answers in the user's own conversation."""
    conversation = get_conversation(db, user, conversation_id)
    message = db.get(Message, message_id)
    if message is None or message.conversation_id != conversation.id:
        raise NotFoundError("Message not found")
    if message.role != MessageRole.ASSISTANT:
        raise AppError("Only answers can be rated")
    message.feedback = rating
    db.commit()
    return message


# ---------- answering ----------


def sse(event: str, data: dict) -> str:
    """Format one Server-Sent Event. The blank line at the end separates events."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _document_text(db: Session, storage: Storage, document: Document) -> str:
    """The document's text, extracted once and kept (older documents are extracted now)."""
    if document.extracted_text is None:
        with storage.open(document.storage_path) as file:
            document.extracted_text = extract_text(file.read(), document.content_type)
        db.commit()
    return document.extracted_text


def recent_history(db: Session, conversation_id: uuid.UUID) -> list[ChatMessage]:
    """The most recent turns, oldest first. Older turns are dropped to bound cost."""
    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(settings.chat_history_messages)
    )
    turns = [
        ChatMessage(role=m.role.value, content=m.content) for m in reversed(db.scalars(stmt).all())
    ]
    while turns and turns[0].role == "assistant":  # models expect the user to speak first
        turns.pop(0)
    return turns


def stream_reply(
    conversation_id: uuid.UUID,
    question: str,
    *,
    session_factory: sessionmaker[Session],
    storage: Storage,
    ai: AIClient,
) -> Iterator[str]:
    """Save the question, stream the answer as SSE, save the answer and its cost.

    Runs while the response is being sent, after the request's own DB session may be gone,
    so it opens its own session.
    """
    with session_factory() as db:
        conversation = db.get(Conversation, conversation_id)
        document = conversation.document
        try:
            text = _document_text(db, storage, document)
        except ExtractionError as exc:
            yield sse("error", {"message": str(exc)})
            return

        history = recent_history(db, conversation_id)
        question_message = Message(
            conversation_id=conversation_id, role=MessageRole.USER, content=question
        )
        db.add(question_message)
        db.commit()
        yield sse("start", {"message_id": str(question_message.id)})

        system = CHAT_WITH_DOCUMENT_V1.render_system(title=document.title, text=text)
        chat = ai.stream_chat(system, [*history, ChatMessage(role="user", content=question)])
        parts: list[str] = []
        done: ChatDone | None = None
        try:
            for item in chat:
                if isinstance(item, ChatDone):
                    done = item
                else:
                    parts.append(item)
                    yield sse("delta", {"text": item})
        except GeneratorExit:
            # The browser went away (Stop button, closed tab). Keep what the user already saw.
            chat.close()
            if parts:
                _save_answer(db, conversation, "".join(parts) + STOPPED_NOTE)
            else:
                db.delete(question_message)
                db.commit()
            raise
        except AIError as exc:
            # Remove the unanswered question so history stays clean and they can just retry.
            db.delete(question_message)
            db.commit()
            yield sse("error", {"message": str(exc)})
            return
        except Exception:
            logger.exception("Chat failed for conversation %s", conversation_id)
            db.delete(question_message)
            db.commit()
            yield sse("error", {"message": "Something went wrong. Please try again."})
            return

        answer = _save_answer(db, conversation, "".join(parts).strip() or "(No answer)", done)
        yield sse(
            "done", {"message_id": str(answer.id), "truncated": bool(done and done.truncated)}
        )


async def close_on_disconnect(events: Iterator[str]) -> AsyncIterator[str]:
    """Run a sync event generator for StreamingResponse, and close it if the client leaves.

    Starlette pulls a plain generator from a worker thread and simply stops pulling when the
    browser disconnects (Stop button, closed tab): the generator would stay paused forever,
    never saving the partial answer and never closing the AI request (which keeps costing
    tokens). Wrapped in this async generator, a disconnect cancels us, and `finally` closes
    the generator, which runs its GeneratorExit handler.
    """
    try:
        while True:
            event = await run_in_threadpool(next, events, None)
            if event is None:
                return
            yield event
    finally:
        # Shield: we've just been cancelled, but this cleanup must still run to completion.
        with anyio.CancelScope(shield=True):
            await run_in_threadpool(events.close)


def _save_answer(
    db: Session, conversation: Conversation, content: str, done: ChatDone | None = None
) -> Message:
    answer = Message(conversation_id=conversation.id, role=MessageRole.ASSISTANT, content=content)
    db.add(answer)
    conversation.updated_at = func.now()  # moves the chat to the top of the list
    if done is not None:  # a stopped answer has no final token count
        record_usage(
            db,
            organization_id=conversation.document.organization_id,
            document_id=conversation.document_id,
            feature="chat",
            prompt=CHAT_WITH_DOCUMENT_V1,
            usage=done,
        )
    db.commit()
    return answer
