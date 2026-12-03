#!/usr/bin/env python3
import unittest
from datetime import datetime, timezone

from schedule_window_guard import evaluate_schedule_window


class ScheduleWindowGuardTests(unittest.TestCase):
    def test_winter_schedule_runs_at_0445_taipei(self):
        now = datetime(2026, 12, 2, 20, 45, tzinfo=timezone.utc)
        result = evaluate_schedule_window("45 20 * * 1-5", now)
        self.assertTrue(result["should_run"])
        self.assertEqual(result["reason"], "IN_WINDOW")
        self.assertEqual(result["target_taipei"], "2026-12-03T04:45:00+08:00")

    def test_summer_schedule_runs_at_0345_taipei(self):
        now = datetime(2026, 7, 1, 19, 45, tzinfo=timezone.utc)
        result = evaluate_schedule_window("45 19 * * 1-5", now)
        self.assertTrue(result["should_run"])
        self.assertEqual(result["reason"], "IN_WINDOW")
        self.assertEqual(result["target_taipei"], "2026-07-02T03:45:00+08:00")

    def test_early_winter_trigger_is_rejected_even_with_correct_cron(self):
        now = datetime(2026, 12, 2, 16, 25, tzinfo=timezone.utc)
        result = evaluate_schedule_window("45 20 * * 1-5", now)
        self.assertFalse(result["should_run"])
        self.assertEqual(result["reason"], "EARLY_TRIGGER")

    def test_delayed_trigger_within_stage2_handoff_window_is_allowed(self):
        now = datetime(2026, 12, 2, 21, 0, tzinfo=timezone.utc)
        result = evaluate_schedule_window("45 20 * * 1-5", now)
        self.assertTrue(result["should_run"])
        self.assertEqual(result["reason"], "IN_WINDOW")

    def test_trigger_after_stage2_worker_wake_window_is_rejected(self):
        now = datetime(2026, 12, 2, 21, 1, tzinfo=timezone.utc)
        result = evaluate_schedule_window("45 20 * * 1-5", now)
        self.assertFalse(result["should_run"])
        self.assertEqual(result["reason"], "STALE_TRIGGER")

    def test_wrong_dst_cron_is_rejected(self):
        now = datetime(2026, 12, 2, 20, 45, tzinfo=timezone.utc)
        result = evaluate_schedule_window("45 19 * * 1-5", now)
        self.assertFalse(result["should_run"])
        self.assertEqual(result["reason"], "CRON_MISMATCH")

    def test_monday_taipei_is_not_a_production_day(self):
        now = datetime(2026, 12, 6, 20, 45, tzinfo=timezone.utc)
        result = evaluate_schedule_window("45 20 * * 1-5", now)
        self.assertFalse(result["should_run"])
        self.assertEqual(result["reason"], "OUTSIDE_TAIWAN_PRODUCTION_DAYS")

    def test_naive_timestamp_is_rejected(self):
        with self.assertRaises(ValueError):
            evaluate_schedule_window("45 20 * * 1-5", datetime(2026, 12, 2, 20, 45))


if __name__ == "__main__":
    unittest.main()
