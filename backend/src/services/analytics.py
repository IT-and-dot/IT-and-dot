import json
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from .clickhouse import ClickHouse

MOSCOW = ZoneInfo("Europe/Moscow")


class Granularity(StrEnum):
    hour = "hour"
    day = "day"
    week = "week"
    month = "month"
    year = "year"


MAX_PERIOD_DAYS = {
    Granularity.hour: 7,
    Granularity.day: 365,
    Granularity.week: 1095,
    Granularity.month: 1095,
    Granularity.year: 1095,
}
MIN_ANALYTICS_DATE = date(1970, 1, 1)


class InvalidAnalyticsPeriod(ValueError):
    pass

DASHBOARD_QUERY = """
SELECT
    formatDateTime(
        toDateTime64(dateTrunc({granularity:String}, occurred_at, 'Europe/Moscow'), 3, 'Europe/Moscow'),
        '%Y-%m-%dT%H:%i:%S', 'Europe/Moscow'
    ) AS bucket_start,
    if(event_type = 'comparison', model, '') AS comparison_model,
    countIf(event_type = 'preparation' AND status = 'succeeded') AS preparations,
    countIf(event_type = 'comparison' AND status = 'succeeded') AS comparisons,
    countIf(event_type = 'comparison' AND status = 'succeeded' AND analytics_events.conflicts > 0) AS comparisons_with_conflicts,
    countIf(event_type IN ('preparation', 'comparison') AND status = 'failed') AS failed_jobs,
    countIf(event_type IN ('preparation', 'comparison') AND attempts > 1) AS retried_jobs,
    sumIf(duration_ms, event_type = 'preparation' AND status = 'succeeded') AS preparation_duration_ms,
    sumIf(duration_ms, event_type = 'comparison' AND status = 'succeeded') AS comparison_duration_ms,
    sumIf(analytics_events.findings, event_type = 'comparison' AND status = 'succeeded') AS findings,
    sumIf(analytics_events.conflicts, event_type = 'comparison' AND status = 'succeeded') AS conflicts,
    countIf(event_type = 'review' AND status = 'accepted') AS accepted,
    countIf(event_type = 'review' AND status = 'edited') AS edited,
    countIf(event_type = 'review' AND status = 'rejected') AS rejected,
    sumIf(duration_ms, event_type = 'review') AS review_duration_ms
FROM analytics_events FINAL
WHERE project_id = {project_id:UInt64}
    AND occurred_at >= toDateTime64({first_day:String}, 3, 'Europe/Moscow')
    AND occurred_at < toDateTime64({next_day:String}, 3, 'Europe/Moscow')
GROUP BY bucket_start, comparison_model
ORDER BY bucket_start, comparison_model
FORMAT JSONEachRow
"""


class AnalyticsMetrics(BaseModel):
    preparations: int = 0
    comparisons: int = 0
    comparisons_with_conflicts: int = 0
    failed_jobs: int = 0
    retried_jobs: int = 0
    preparation_duration_ms: int = 0
    comparison_duration_ms: int = 0
    findings: int = 0
    conflicts: int = 0
    accepted: int = 0
    edited: int = 0
    rejected: int = 0
    review_duration_ms: int = 0


class AnalyticsDay(AnalyticsMetrics):
    day: date


class AnalyticsBucket(AnalyticsMetrics):
    start: datetime


class ModelMetrics(BaseModel):
    model: str
    comparisons: int
    comparisons_with_conflicts: int
    comparison_duration_ms: int


class AnalyticsDashboard(BaseModel):
    totals: AnalyticsMetrics
    granularity: Granularity
    buckets: list[AnalyticsBucket]
    days: list[AnalyticsDay] | None = None
    models: list[ModelMetrics]


def bucket_starts(first_day: date, next_day: date, granularity: Granularity) -> Iterator[datetime]:
    if granularity == Granularity.week:
        first_day -= timedelta(days=first_day.weekday())
    elif granularity == Granularity.month:
        first_day = first_day.replace(day=1)
    elif granularity == Granularity.year:
        first_day = first_day.replace(month=1, day=1)

    start = datetime.combine(first_day, time.min)
    while start.date() < next_day:
        yield start
        if granularity == Granularity.month:
            start = (start + timedelta(days=32)).replace(day=1)
        elif granularity == Granularity.year:
            start = start.replace(year=start.year + 1)
        elif granularity == Granularity.hour:
            start += timedelta(hours=1)
        else:
            start += timedelta(days=7 if granularity == Granularity.week else 1)


def dashboard(
    clickhouse: ClickHouse, project_id: int, days: int, granularity: Granularity = Granularity.day,
    *, start_date: date | None = None, end_date: date | None = None,
) -> AnalyticsDashboard:
    today = datetime.now(MOSCOW).date()
    if start_date is None and end_date is None:
        end_date = today
        start_date = end_date - timedelta(days=days - 1)
    if start_date is None or end_date is None:
        raise InvalidAnalyticsPeriod("Выберите даты начала и окончания периода.")
    if start_date > end_date:
        raise InvalidAnalyticsPeriod("Дата начала должна быть не позже даты окончания.")
    if start_date < MIN_ANALYTICS_DATE or end_date > today:
        raise InvalidAnalyticsPeriod("Выберите даты с 1 января 1970 года по сегодняшний день.")
    if (end_date - start_date).days + 1 > MAX_PERIOD_DAYS[granularity]:
        raise InvalidAnalyticsPeriod("Выберите меньший период для этой гранулярности.")
    first_day = start_date
    next_day = end_date + timedelta(days=1)
    raw = clickhouse.request(
        DASHBOARD_QUERY, param_project_id=project_id, param_granularity=granularity.value,
        param_first_day=f"{first_day} 00:00:00", param_next_day=f"{next_day} 00:00:00",
    )
    totals: Counter = Counter()
    timeline: dict[datetime, Counter] = defaultdict(Counter)
    models: dict[str, Counter] = defaultdict(Counter)
    for line in raw.splitlines():
        row = json.loads(line)
        model = row.pop("comparison_model")
        start = datetime.fromisoformat(row.pop("bucket_start"))
        metrics = AnalyticsMetrics.model_validate(row).model_dump()
        totals.update(metrics)
        timeline[start].update(metrics)
        if model and metrics["comparisons"]:
            models[model].update(metrics)
    return AnalyticsDashboard(
        totals=AnalyticsMetrics.model_validate(totals),
        granularity=granularity,
        buckets=[
            AnalyticsBucket(start=start.replace(tzinfo=MOSCOW), **timeline[start])
            for start in bucket_starts(first_day, next_day, granularity)
        ],
        days=[
            AnalyticsDay(day=start.date(), **timeline[start])
            for start in bucket_starts(first_day, next_day, granularity)
        ] if granularity == Granularity.day else None,
        models=[
            ModelMetrics(model=model, **metrics)
            for model, metrics in sorted(models.items(), key=lambda entry: (-entry[1]["comparisons"], entry[0]))
        ],
    )
