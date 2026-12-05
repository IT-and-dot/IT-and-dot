import json
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from .clickhouse import ClickHouse

MOSCOW = ZoneInfo("Europe/Moscow")

DASHBOARD_QUERY = """
SELECT
    toDate(occurred_at, 'Europe/Moscow') AS day,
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
    AND occurred_at >= toDateTime({first_day:Date}, 'Europe/Moscow')
    AND occurred_at < toDateTime({next_day:Date}, 'Europe/Moscow')
GROUP BY day, comparison_model
ORDER BY day, comparison_model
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


class ModelMetrics(BaseModel):
    model: str
    comparisons: int
    comparisons_with_conflicts: int
    comparison_duration_ms: int


class AnalyticsDashboard(BaseModel):
    totals: AnalyticsMetrics
    days: list[AnalyticsDay]
    models: list[ModelMetrics]


def dashboard(clickhouse: ClickHouse, project_id: int, days: int) -> AnalyticsDashboard:
    today = datetime.now(MOSCOW).date()
    first_day = today - timedelta(days=days - 1)
    raw = clickhouse.request(
        DASHBOARD_QUERY, param_project_id=project_id,
        param_first_day=first_day.isoformat(), param_next_day=(today + timedelta(days=1)).isoformat(),
    )
    totals: Counter = Counter()
    timeline: dict[date, Counter] = defaultdict(Counter)
    models: dict[str, Counter] = defaultdict(Counter)
    for line in raw.splitlines():
        row = json.loads(line)
        model = row.pop("comparison_model")
        day = date.fromisoformat(row.pop("day"))
        metrics = AnalyticsMetrics.model_validate(row).model_dump()
        totals.update(metrics)
        timeline[day].update(metrics)
        if model and metrics["comparisons"]:
            models[model].update(metrics)
    return AnalyticsDashboard(
        totals=AnalyticsMetrics.model_validate(totals),
        days=[
            AnalyticsDay(day=day, **timeline[day])
            for day in (first_day + timedelta(days=offset) for offset in range(days))
        ],
        models=[
            ModelMetrics(model=model, **metrics)
            for model, metrics in sorted(models.items(), key=lambda entry: (-entry[1]["comparisons"], entry[0]))
        ],
    )
