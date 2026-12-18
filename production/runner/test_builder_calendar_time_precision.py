#!/usr/bin/env python3
"""Regression tests for calendar date-only events and Taiwan-local publication cutoffs."""
from __future__ import annotations

import unittest

from build_review_html import classify_calendar_group


CUTOFF = "2026-11-23T05:25:00+08:00"


class CalendarTimePrecisionTests(unittest.TestCase):
    def test_date_only_same_day_is_not_promoted_by_time_known_flag(self):
        item = {
            "status": "upcoming",
            "event_date": "2026-11-23",
            "time_known": True,
        }
        self.assertEqual(classify_calendar_group(item, "2026-11-23", CUTOFF), "today")
        self.assertEqual(item["_calendar_publication_state"], "scheduled")

    def test_date_only_prior_day_remains_publication_unverified(self):
        item = {
            "status": "upcoming",
            "event_date": "2026-11-22",
            "time_known": True,
        }
        self.assertEqual(classify_calendar_group(item, "2026-11-23", CUTOFF), "published")
        self.assertEqual(item["_calendar_publication_state"], "pending_verification")

    def test_explicit_timestamp_before_cutoff_can_be_published_pending_verification(self):
        item = {
            "status": "upcoming",
            "event_date": "2026-11-23T04:00:00+08:00",
            "time_known": True,
        }
        self.assertEqual(classify_calendar_group(item, "2026-11-23", CUTOFF), "published")
        self.assertEqual(item["_calendar_publication_state"], "pending_verification")

    def test_explicit_timestamp_after_cutoff_remains_today(self):
        item = {
            "status": "upcoming",
            "event_date": "2026-11-23T06:00:00+08:00",
            "time_known": True,
        }
        self.assertEqual(classify_calendar_group(item, "2026-11-23", CUTOFF), "today")
        self.assertEqual(item["_calendar_publication_state"], "scheduled")


if __name__ == "__main__":
    unittest.main()
