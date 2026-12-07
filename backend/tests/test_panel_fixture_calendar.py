"""Calendar boundaries without Django, services or a changed server clock."""

import unittest
from datetime import UTC, datetime, timedelta, timezone

from .panel_fixture_calendar import eligible_feedback_month


class PanelFixtureCalendarTests(unittest.TestCase):
    def test_first_seven_utc_days_still_use_two_months_ago(self):
        for day in range(1, 8):
            for hour in (0, 23):
                with self.subTest(day=day, hour=hour):
                    now = datetime(2026, 12, day, hour, 59, 59, tzinfo=UTC)
                    self.assertEqual(
                        str(eligible_feedback_month(now, first_month="2026-01")),
                        "2026-10-01",
                    )

    def test_exact_first_eligible_instant(self):
        boundary = datetime(2026, 12, 8, tzinfo=UTC)
        for delta, expected in (
            (timedelta(microseconds=-1), "2026-10-01"),
            (timedelta(0), "2026-11-01"),
            (timedelta(microseconds=1), "2026-11-01"),
        ):
            with self.subTest(delta=delta):
                self.assertEqual(
                    str(
                        eligible_feedback_month(boundary + delta, first_month="2026-01")
                    ),
                    expected,
                )

    def test_month_and_year_rollover(self):
        for instant, expected in (
            ("2026-12-31T23:59:59+00:00", "2026-11-01"),
            ("2027-01-01T00:00:00+00:00", "2026-11-01"),
            ("2027-01-08T00:00:00+00:00", "2026-12-01"),
            ("2028-03-01T00:00:00+00:00", "2028-01-01"),
            ("2028-03-08T00:00:00+00:00", "2028-02-01"),
        ):
            with self.subTest(instant=instant):
                self.assertEqual(
                    str(
                        eligible_feedback_month(
                            datetime.fromisoformat(instant), first_month="2026-01"
                        )
                    ),
                    expected,
                )

    def test_timezone_is_converted_before_calendar_selection(self):
        local = datetime(2027, 1, 7, 21, tzinfo=timezone(timedelta(hours=-3)))
        self.assertEqual(
            str(eligible_feedback_month(local, first_month="2026-01")), "2026-12-01"
        )

    def test_naive_or_unsupported_calendar_is_rejected(self):
        for now in (datetime(2026, 12, 3), datetime(2026, 10, 1, tzinfo=UTC)):
            with self.subTest(now=now), self.assertRaises(ValueError):
                eligible_feedback_month(now, first_month="2026-10")
