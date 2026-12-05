import logging
from datetime import date

from fastapi import APIRouter, HTTPException, Query

from ..services.analytics import AnalyticsDashboard, Granularity, InvalidAnalyticsPeriod, dashboard
from ..services.clickhouse import ClickHouse
from ..services.documents import ProjectNotFound, require_project
from .documents import DatabaseSession, Identifier

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/projects/{project_id}/analytics", tags=["analytics"])


@router.get("", response_model_exclude_none=True)
def project_analytics(
    project_id: Identifier, session: DatabaseSession, days: int = Query(default=30, ge=1, le=1095),
    granularity: Granularity = Granularity.day,
    start_date: date | None = None, end_date: date | None = None,
) -> AnalyticsDashboard:
    try:
        require_project(session, project_id)
    except ProjectNotFound:
        raise HTTPException(404, "Проект не найден.") from None
    try:
        return dashboard(ClickHouse(), project_id, days, granularity, start_date=start_date, end_date=end_date)
    except InvalidAnalyticsPeriod as error:
        raise HTTPException(422, str(error)) from None
    except (OSError, ValueError, KeyError) as error:
        logger.warning("Analytics query unavailable (%s)", type(error).__name__)
        raise HTTPException(503, "Аналитика временно недоступна.") from None
