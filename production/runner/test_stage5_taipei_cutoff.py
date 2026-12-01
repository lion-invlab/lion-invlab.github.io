#!/usr/bin/env python3
"""Regression tests for Taipei-local news cutoff normalization."""
import unittest

from run_stage5 import normalize_taipei_cutoff


class TaipeiCutoffTests(unittest.TestCase):
    def test_iso_taipei_wall_clock_without_offset_is_preserved(self):
        self.assertEqual(normalize_taipei_cutoff("2026-12-02T05:25"), "2026-12-02 05:25")

    def test_space_separated_taipei_wall_clock_is_preserved(self):
        self.assertEqual(normalize_taipei_cutoff("2026-12-02 05:25"), "2026-12-02 05:25")

    def test_explicit_utc_timestamp_is_converted_to_taipei(self):
        self.assertEqual(normalize_taipei_cutoff("2026-12-01T21:25:00Z"), "2026-12-02 05:25")

    def test_explicit_offset_timestamp_is_converted_to_taipei(self):
        self.assertEqual(normalize_taipei_cutoff("2026-12-02T05:25:00+08:00"), "2026-12-02 05:25")

    def test_empty_value_is_rejected(self):
        with self.assertRaisesRegex(ValueError,"empty"):
            normalize_taipei_cutoff("")


if __name__=="__main__":
    unittest.main(verbosity=2)
