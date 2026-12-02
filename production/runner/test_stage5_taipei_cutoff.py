#!/usr/bin/env python3
"""Regression tests for Taipei-local news cutoff normalization."""
import unittest

from run_stage5 import normalize_taipei_cutoff, normalize_news_publication_timestamp


class TaipeiCutoffTests(unittest.TestCase):
    def test_iso_taipei_wall_clock_without_offset_is_preserved(self):
        self.assertEqual(normalize_taipei_cutoff("2026-12-02T05:25"), "2026-12-02 05:25")

    def test_space_separated_taipei_wall_clock_is_preserved(self):
        self.assertEqual(normalize_taipei_cutoff("2026-12-02 05:25"), "2026-12-02 05:25")

    def test_explicit_utc_timestamp_is_converted_to_taipei(self):
        self.assertEqual(normalize_taipei_cutoff("2026-12-01T21:25:00Z"), "2026-12-02 05:25")

    def test_explicit_offset_timestamp_is_converted_to_taipei(self):
        self.assertEqual(normalize_taipei_cutoff("2026-12-02T05:25:00+08:00"), "2026-12-02 05:25")

    def test_date_only_publication_preserves_date_without_inventing_time_or_timezone(self):
        self.assertEqual(normalize_news_publication_timestamp("2026-12-01"), {
            "published_at_tw":"2026-12-01",
            "published_at_source":"2026-12-01",
            "source_timezone":"DATE_ONLY",
            "publication_time_precision":"DATE_ONLY",
        })

    def test_explicit_timestamp_publication_converts_to_taipei(self):
        result=normalize_news_publication_timestamp("2026-12-01T21:12:00Z")
        self.assertEqual(result["published_at_tw"], "2026-12-02 05:12")
        self.assertEqual(result["source_timezone"], "UTC")
        self.assertEqual(result["publication_time_precision"], "MINUTE")

    def test_naive_datetime_publication_is_still_rejected(self):
        with self.assertRaisesRegex(ValueError,"explicit UTC offset"):
            normalize_news_publication_timestamp("2026-12-01T09:00:00")

    def test_invalid_date_only_publication_is_rejected(self):
        with self.assertRaises(ValueError):
            normalize_news_publication_timestamp("2026-02-30")

    def test_empty_value_is_rejected(self):
        with self.assertRaisesRegex(ValueError,"empty"):
            normalize_taipei_cutoff("")


if __name__=="__main__":
    unittest.main(verbosity=2)
