"""'Ask the company': answer a question from every document the user may see, with citations.

This is RAG (retrieval-augmented generation):
1. embed the question (Gemini, "query" mode)
2. search: the closest chunks among documents the user may see (services/search.py)
3. nothing close enough? answer "I couldn't find this" without calling the chat model
4. otherwise give the model the numbered chunks and stream its answer, which cites them [1]

Events, on top of the ones in services/chat.py:

    event: sources  data: {"sources": [{"number": 1, "document_title": ..., ...}]}
    event: done     data: {..., "sources": [... "cited": true ...], "follow_ups": [...]}
"""

import logging
import uuid
from collections.abc import Iterator
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session, sessionmaker

from app.ai.answer_format import FollowUpSplitter, cited_numbers, strip_citations
from app.ai.client import AIClient, AIError, ChatDone, ChatMessage
from app.ai.embeddings import Embedder
from app.ai.prompts import ASK_COMPANY_V1, NOT_FOUND_ANSWER
from app.core.config import settings
from app.models import Conversation, Message
from app.models.enums import MessageRole
from app.services.chat import ASK_TITLE, STOPPED_NOTE, recent_history, sse
from app.services.search import SearchHit, search_chunks
from app.services.usage import record_embedding_usage, record_usage

logger = logging.getLogger(__name__)


def _search_text(history: list[ChatMessage], question: str) -> str:
    """Follow-ups like "and for part-timers?" mean little alone: add the previous question."""
    previous = [m.content for m in history if m.role == "user"]
    return f"{previous[-1]}\n{question}" if previous else question


def _format_sources(hits: list[SearchHit]) -> str:
    parts = []
    for number, hit in enumerate(hits, start=1):
        where = f" — {hit.section}" if hit.section else ""
        parts.append(
            f'<source number="{number}">\n{hit.document_title}{where}\n\n{hit.content}\n</source>'
        )
    return "\n\n".join(parts)


SNIPPET_CHARS = 280


def _snippet(content: str) -> str:
    """A short quote for the Sources panel, cut at a word boundary."""
    text = " ".join(content.split())  # one line: no headings or blank lines
    if len(text) <= SNIPPET_CHARS:
        return text
    return text[:SNIPPET_CHARS].rsplit(" ", 1)[0] + "…"


def _source_list(hits: list[SearchHit], cited: set[int] | None = None) -> list[dict[str, Any]]:
    return [
        {
            "number": number,
            "document_id": str(hit.document_id),
            "document_title": hit.document_title,
            "section": hit.section,
            "similarity": round(hit.similarity, 3),
            "snippet": _snippet(hit.content),
            "cited": cited is not None and number in cited,
        }
        for number, hit in enumerate(hits, start=1)
    ]


def stream_ask_reply(
    conversation_id: uuid.UUID,
    question: str,
    *,
    session_factory: sessionmaker[Session],
    ai: AIClient,
    embedder: Embedder,
) -> Iterator[str]:
    with session_factory() as db:
        conversation = db.get(Conversation, conversation_id)
        user = conversation.user
        history = [
            ChatMessage(role=m.role, content=strip_citations(m.content))
            for m in recent_history(db, conversation_id)
        ]

        question_message = Message(
            conversation_id=conversation_id, role=MessageRole.USER, content=question
        )
        db.add(question_message)
        if conversation.title == ASK_TITLE:  # name the conversation after its first question
            conversation.title = question[:200]
        db.commit()
        yield sse("start", {"message_id": str(question_message.id)})

        def fail(message: str) -> str:
            # Remove the unanswered question so history stays clean and they can just retry.
            db.delete(question_message)
            db.commit()
            return sse("error", {"message": message})

        # 1-2. Embed the question and search.
        try:
            embedding = embedder.embed([_search_text(history, question)], "query")
        except AIError as exc:
            yield fail(f"Search failed: {exc}")
            return
        record_embedding_usage(
            db,
            organization_id=user.organization_id,
            document_id=None,
            feature="ask_search",
            result=embedding,
        )
        hits = search_chunks(
            db,
            user,
            embedding.vectors[0],
            embedding_model=embedder.model,
            limit=settings.search_top_k,
            min_similarity=settings.search_min_similarity,
        )
        db.commit()
        yield sse("sources", {"sources": _source_list(hits)})

        # 3. Nothing relevant: say so, without paying for a model call that could only guess.
        if not hits:
            answer = _save_answer(db, conversation, NOT_FOUND_ANSWER, [], [])
            yield sse("delta", {"text": NOT_FOUND_ANSWER})
            yield sse(
                "done",
                {"message_id": str(answer.id), "truncated": False, "sources": [], "follow_ups": []},
            )
            return

        # 4. Answer from the sources, streaming.
        user_turn = ASK_COMPANY_V1.render(sources=_format_sources(hits), question=question)
        chat = ai.stream_chat(
            ASK_COMPANY_V1.render_system(),
            [*history, ChatMessage(role="user", content=user_turn)],
        )
        splitter = FollowUpSplitter()
        done: ChatDone | None = None
        try:
            for item in chat:
                if isinstance(item, ChatDone):
                    done = item
                elif shown := splitter.feed(item):
                    yield sse("delta", {"text": shown})
            if rest := splitter.finish():
                yield sse("delta", {"text": rest})
        except GeneratorExit:
            # Stopped by the user: keep what they saw.
            chat.close()
            if splitter.visible:
                text = splitter.visible
                sources = _source_list(hits, cited_numbers(text, len(hits)))
                _save_answer(db, conversation, text + STOPPED_NOTE, sources, [])
            else:
                db.delete(question_message)
                db.commit()
            raise
        except AIError as exc:
            yield fail(str(exc))
            return
        except Exception:
            logger.exception("Ask failed for conversation %s", conversation_id)
            yield fail("Something went wrong. Please try again.")
            return

        text = splitter.visible.strip() or "(No answer)"
        sources = _source_list(hits, cited_numbers(text, len(hits)))
        follow_ups = [] if text == NOT_FOUND_ANSWER else splitter.follow_ups
        answer = _save_answer(db, conversation, text, sources, follow_ups, done)
        yield sse(
            "done",
            {
                "message_id": str(answer.id),
                "truncated": bool(done and done.truncated),
                "sources": sources,
                "follow_ups": follow_ups,
            },
        )


def _save_answer(
    db: Session,
    conversation: Conversation,
    content: str,
    sources: list[dict[str, Any]],
    follow_ups: list[str],
    done: ChatDone | None = None,
) -> Message:
    answer = Message(
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT,
        content=content,
        sources=sources,
        follow_ups=follow_ups,
    )
    db.add(answer)
    conversation.updated_at = func.now()
    if done is not None:
        record_usage(
            db,
            organization_id=conversation.user.organization_id,
            document_id=None,
            feature="ask",
            prompt=ASK_COMPANY_V1,
            usage=done,
        )
    db.commit()
    return answer
