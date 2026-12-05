import logging

from fastapi import APIRouter, HTTPException, Query

from ..services.analytics import AnalyticsDashboard, dashboard
from ..services.clickhouse import ClickHouse
from ..services.documents import ProjectNotFound, require_project
from .documents import DatabaseSession, Identifier

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/projects/{project_id}/analytics", tags=["analytics"])


@router.get("")
def project_analytics(
    project_id: Identifier, session: DatabaseSession, days: int = Query(default=30, ge=7, le=90),
) -> AnalyticsDashboard:
    try:
        require_project(session, project_id)
    except ProjectNotFound:
        raise HTTPException(404, "Проект не найден.") from None
    try:
        return dashboard(ClickHouse(), project_id, days)
    except (OSError, ValueError, KeyError) as error:
        logger.warning("Analytics query unavailable (%s)", type(error).__name__)
        raise HTTPException(503, "Аналитика временно недоступна.") from None
