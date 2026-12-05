from datetime import date, datetime
from unittest import TestCase

from src.services.analytics import Granularity, bucket_starts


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
