import logging

from fastapi import APIRouter, HTTPException, Query

from ..services.analytics import MAX_PERIOD_DAYS, AnalyticsDashboard, Granularity, dashboard
from ..services.clickhouse import ClickHouse
from ..services.documents import ProjectNotFound, require_project
from .documents import DatabaseSession, Identifier

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/projects/{project_id}/analytics", tags=["analytics"])


@router.get("", response_model_exclude_none=True)
def project_analytics(
    project_id: Identifier, session: DatabaseSession, days: int = Query(default=30, ge=1, le=1095),
    granularity: Granularity = Granularity.day,
) -> AnalyticsDashboard:
    try:
        require_project(session, project_id)
    except ProjectNotFound:
        raise HTTPException(404, "Проект не найден.") from None
    if days > MAX_PERIOD_DAYS[granularity]:
        raise HTTPException(422, "Выберите меньший период для этой гранулярности.")
    try:
        return dashboard(ClickHouse(), project_id, days, granularity)
    except (OSError, ValueError, KeyError) as error:
        logger.warning("Analytics query unavailable (%s)", type(error).__name__)
        raise HTTPException(503, "Аналитика временно недоступна.") from None
