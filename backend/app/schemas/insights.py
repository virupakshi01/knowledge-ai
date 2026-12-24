from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class FeatureCost(BaseModel):
    feature: str  # e.g. "ask", "chat", "document_insights"
    calls: int
    cost_usd: Decimal


class UnansweredQuestion(BaseModel):
    question: str
    count: int
    last_asked: datetime


class DislikedAnswer(BaseModel):
    question: str
    answer: str  # the start of the answer
    rated_at: datetime


class DocumentHealth(BaseModel):
    total: int
    searchable: int
    processing: int
    failed: int
    not_indexed: int  # ready, but no search chunks yet (needs Re-index all)


class InsightsRead(BaseModel):
    days: int
    questions: int
    answered_rate: float | None  # share of "Ask the company" answers that found something
    helpful_rate: float | None  # 👍 / (👍 + 👎); None until someone rates
    feedback_up: int
    feedback_down: int
    ai_cost_usd: Decimal
    cost_by_feature: list[FeatureCost]
    unanswered: list[UnansweredQuestion]
    disliked: list[DislikedAnswer]
    documents: DocumentHealth
