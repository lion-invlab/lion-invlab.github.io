#!/usr/bin/env python3
"""Regression tests for Stage 5's exact ten-headline current-date contract."""
import unittest

from run_stage5 import normalize_builder_headlines_to_trading_date


class BuilderHeadlineWindowTests(unittest.TestCase):
    def test_excludes_only_pre_trading_date_items_and_preserves_ten_current_headlines(self):
        records=[
            {"title":f"Current {i}","published_at":"2026-12-01T12:00:00Z"}
            for i in range(10)
        ]+[ 
            {"title":"Older A","published_at":"2026-11-30T14:00:00Z"},
            {"title":"Older B","published_at":"2026-11-30"},
        ]
        original=[dict(item) for item in records]
        retained,receipt=normalize_builder_headlines_to_trading_date(records,"2026-12-01")
        self.assertEqual(len(retained),10)
        self.assertEqual([item["title"] for item in retained],[f"Current {i}" for i in range(10)])
        self.assertEqual(receipt["status"],"FILTERED_OUTSIDE_TRADING_DATE")
        self.assertEqual(receipt["excluded_count"],2)
        self.assertEqual([item["title"] for item in receipt["excluded"]],["Older A","Older B"])
        self.assertEqual(records,original)

    def test_date_only_current_trading_date_is_retained_without_time_invention(self):
        records=[{"title":f"Headline {i}","published_at":"2026-12-01"} for i in range(10)]
        retained,receipt=normalize_builder_headlines_to_trading_date(records,"2026-12-01")
        self.assertEqual(len(retained),10)
        self.assertEqual(retained[0]["published_at"],"2026-12-01")
        self.assertEqual(receipt["excluded_count"],0)
        self.assertEqual(receipt["status"],"NOT_REQUIRED")

    def test_offset_timestamp_uses_taipei_calendar_date_and_preserves_source_value(self):
        records=[
            {"title":f"Headline {i}","published_at":"2026-12-04T08:00:00-05:00"}
            for i in range(10)
        ]+[{"title":"India RBI","published_at":"2026-12-03T23:35:00-05:00"}]
        original=[dict(item) for item in records]
        retained,receipt=normalize_builder_headlines_to_trading_date(records,"2026-12-04")
        self.assertEqual(len(retained),10)
        self.assertEqual(receipt["excluded_count"],1)
        self.assertEqual(records,original)
        self.assertEqual(retained[0]["published_at"],"2026-12-04T08:00:00-05:00")

    def test_offset_timestamp_crossing_midnight_is_kept_on_taipei_trading_date(self):
        records=[
            {"title":f"Headline {i}","published_at":"2026-12-04T08:00:00-05:00"}
            for i in range(9)
        ]+[{"title":"India RBI","published_at":"2026-12-03T23:35:00-05:00"}]
        retained,receipt=normalize_builder_headlines_to_trading_date(records,"2026-12-04")
        self.assertEqual(len(retained),10)
        self.assertEqual(retained[-1]["title"],"India RBI")
        self.assertEqual(receipt["excluded_count"],0)

    def test_rejects_more_than_ten_current_date_headlines_instead_of_silently_truncating(self):
        records=[{"title":f"Headline {i}","published_at":"2026-12-01T12:00:00Z"} for i in range(11)]
        with self.assertRaisesRegex(ValueError,"requires exactly 10"):
            normalize_builder_headlines_to_trading_date(records,"2026-12-01")

    def test_rejects_invalid_publication_date(self):
        records=[{"title":f"Headline {i}","published_at":"2026-02-30"} for i in range(10)]
        with self.assertRaisesRegex(ValueError,"invalid publication date"):
            normalize_builder_headlines_to_trading_date(records,"2026-12-01")


if __name__=="__main__":
    unittest.main(verbosity=2)
