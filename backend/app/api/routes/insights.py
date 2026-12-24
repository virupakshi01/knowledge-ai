from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import DbSession, OrgAdmin
from app.schemas.insights import InsightsRead
from app.services.insights import get_insights

router = APIRouter(prefix="/insights", tags=["insights"])


@router.get("", response_model=InsightsRead)
def read_insights(
    admin: OrgAdmin, db: DbSession, days: Annotated[int, Query(ge=1, le=365)] = 30
) -> InsightsRead:
    """Usage, answer quality, AI cost and document health for the admin's organization."""
    return get_insights(db, admin, days)
