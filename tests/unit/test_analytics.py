from datetime import date, datetime
from unittest import TestCase
from unittest.mock import Mock

from src.services.analytics import Granularity, InvalidAnalyticsPeriod, bucket_starts, dashboard


class AnalyticsCalendarTests(TestCase):
    def test_calendar_buckets_include_partial_intervals_at_year_boundary(self):
        first_day = date(2025, 12, 31)
        next_day = date(2026, 1, 7)
        expected = {
            Granularity.week: [datetime(2025, 12, 29), datetime(2026, 1, 5)],
            Granularity.month: [datetime(2025, 12, 1), datetime(2026, 1, 1)],
            Granularity.year: [datetime(2025, 1, 1), datetime(2026, 1, 1)],
        }
        for granularity, starts in expected.items():
            with self.subTest(granularity=granularity):
                self.assertEqual(list(bucket_starts(first_day, next_day, granularity)), starts)

    def test_hourly_buckets_stop_at_the_next_day(self):
        starts = list(bucket_starts(date(2024, 2, 29), date(2024, 3, 1), Granularity.hour))
        self.assertEqual(starts, [datetime(2024, 2, 29, hour) for hour in range(24)])

    def test_selected_period_includes_both_dates(self):
        source = Mock()
        source.request.return_value = ""
        result = dashboard(source, 1, 30, start_date=date(2024, 2, 28), end_date=date(2024, 2, 29))
        params = source.request.call_args.kwargs
        self.assertEqual(params["param_first_day"], "2024-02-28 00:00:00")
        self.assertEqual(params["param_next_day"], "2024-03-01 00:00:00")
        self.assertEqual([bucket.start.day for bucket in result.buckets], [28, 29])

    def test_invalid_period_does_not_query_clickhouse(self):
        source = Mock()
        for start, end in [(date(2024, 3, 1), None), (date(2024, 3, 1), date(2024, 2, 29)),
                           (date(2024, 3, 1), date(2024, 3, 8))]:
            with self.subTest(start=start, end=end), self.assertRaises(InvalidAnalyticsPeriod):
                dashboard(source, 1, 30, Granularity.hour, start_date=start, end_date=end)
        source.request.assert_not_called()
