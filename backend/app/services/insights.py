"""Numbers for the admin Insights page: usage, answer quality, cost and document health.

Questions are shown without who asked them: admins see what people look for, not who.
"""

import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.ai.prompts import NOT_FOUND_ANSWER
from app.db.base import utcnow
from app.models import AIUsage, Conversation, Document, Message, User
from app.models.enums import DocumentStatus, MessageFeedback, MessageRole
from app.schemas.insights import (
    DislikedAnswer,
    DocumentHealth,
    FeatureCost,
    InsightsRead,
    UnansweredQuestion,
)

TOP_N = 8
NOT_FOUND_PREFIX = NOT_FOUND_ANSWER[:30]  # "I couldn't find this in the doc"
PREVIEW_CHARS = 160


def _org_messages(organization_id: uuid.UUID, since: datetime) -> Select:
    """Messages in this organization's conversations since a date (a query to extend)."""
    return (
        select(Message, Conversation.document_id)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .join(User, User.id == Conversation.user_id)
        .where(User.organization_id == organization_id, Message.created_at >= since)
    )


def _question_before(db: Session, answers: list[Message]) -> dict[uuid.UUID, str]:
    """For each answer, the question just before it in the same conversation."""
    conversation_ids = {a.conversation_id for a in answers}
    if not conversation_ids:
        return {}
    questions = db.scalars(
        select(Message)
        .where(
            Message.conversation_id.in_(conversation_ids),
            Message.role == MessageRole.USER,
        )
        .order_by(Message.created_at)
    ).all()
    by_conversation: dict[uuid.UUID, list[Message]] = defaultdict(list)
    for q in questions:
        by_conversation[q.conversation_id].append(q)
    result = {}
    for answer in answers:
        earlier = [
            q for q in by_conversation[answer.conversation_id] if q.created_at <= answer.created_at
        ]
        if earlier:
            result[answer.id] = earlier[-1].content
    return result


def get_insights(db: Session, admin: User, days: int) -> InsightsRead:
    since = utcnow() - timedelta(days=days)
    org = admin.organization_id
    rows = db.execute(_org_messages(org, since)).all()
    messages = [row[0] for row in rows]
    is_ask = {row[0].id: row[1] is None for row in rows}

    questions = sum(1 for m in messages if m.role == MessageRole.USER)
    ask_answers = [m for m in messages if m.role == MessageRole.ASSISTANT and is_ask[m.id]]
    not_found = [m for m in ask_answers if m.content.startswith(NOT_FOUND_PREFIX)]
    up = sum(1 for m in messages if m.feedback == MessageFeedback.UP)
    down_messages = [m for m in messages if m.feedback == MessageFeedback.DOWN]

    # Questions nobody's documents could answer, most frequent first.
    asked = _question_before(db, not_found + down_messages)
    grouped: dict[str, UnansweredQuestion] = {}
    for answer in not_found:
        text = asked.get(answer.id)
        if not text:
            continue
        key = " ".join(text.lower().split()).rstrip("?")
        if key in grouped:
            grouped[key].count += 1
            grouped[key].last_asked = max(grouped[key].last_asked, answer.created_at)
        else:
            grouped[key] = UnansweredQuestion(question=text, count=1, last_asked=answer.created_at)
    unanswered = sorted(grouped.values(), key=lambda q: (-q.count, q.question))[:TOP_N]

    disliked = [
        DislikedAnswer(
            question=asked.get(m.id, ""),
            answer=m.content[:PREVIEW_CHARS],
            rated_at=m.updated_at,
        )
        for m in sorted(down_messages, key=lambda m: m.updated_at, reverse=True)[:TOP_N]
    ]

    cost_rows = db.execute(
        select(AIUsage.feature, func.count(), func.coalesce(func.sum(AIUsage.cost_usd), 0))
        .where(AIUsage.organization_id == org, AIUsage.created_at >= since)
        .group_by(AIUsage.feature)
    ).all()
    costs = sorted(
        (FeatureCost(feature=f, calls=n, cost_usd=Decimal(str(c))) for f, n, c in cost_rows),
        key=lambda c: c.cost_usd,
        reverse=True,
    )

    documents = db.scalars(select(Document).where(Document.organization_id == org)).all()
    ready = [d for d in documents if d.status == DocumentStatus.READY]
    health = DocumentHealth(
        total=len(documents),
        searchable=sum(1 for d in ready if d.chunk_count > 0),
        processing=sum(
            1 for d in documents if d.status in (DocumentStatus.PROCESSING, DocumentStatus.UPLOADED)
        ),
        failed=sum(1 for d in documents if d.status == DocumentStatus.FAILED),
        not_indexed=sum(1 for d in ready if d.chunk_count == 0),
    )

    rated = up + len(down_messages)
    return InsightsRead(
        days=days,
        questions=questions,
        answered_rate=(1 - len(not_found) / len(ask_answers)) if ask_answers else None,
        helpful_rate=(up / rated) if rated else None,
        feedback_up=up,
        feedback_down=len(down_messages),
        ai_cost_usd=sum((c.cost_usd for c in costs), Decimal(0)),
        cost_by_feature=costs,
        unanswered=unanswered,
        disliked=disliked,
        documents=health,
    )
