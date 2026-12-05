import logging

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from ..models.analytics import AnalyticsOutbox
from ..services.clickhouse import ClickHouse

logger = logging.getLogger(__name__)
BATCH_SIZE = 200
RETRY_DELAY = 15


def publish_analytics(factory: sessionmaker[Session], clickhouse: ClickHouse) -> int:
    with factory() as session:
        batch = session.execute(
            select(AnalyticsOutbox.id, AnalyticsOutbox.payload)
            .order_by(AnalyticsOutbox.id)
            .limit(BATCH_SIZE)
        ).all()
    if not batch:
        return 2
    try:
        clickhouse.insert_events([event for _, event in batch])
    except OSError as error:
        logger.warning("Analytics delivery deferred (%s)", type(error).__name__)
        return RETRY_DELAY
    with factory.begin() as session:
        session.execute(delete(AnalyticsOutbox).where(AnalyticsOutbox.id.in_([key for key, _ in batch])))
    return 0 if len(batch) == BATCH_SIZE else 2
