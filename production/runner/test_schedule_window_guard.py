"""Deterministic tests for the seasonal TAC schedule startup gate."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from schedule_window_guard import (
    SUMMER_CRON,
    WINTER_CRON,
    evaluate_schedule,
    expected_report_date,
)


class ScheduleWindowGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "production" / "runs").mkdir(parents=True)

    def tearDown(self):
        self.temp.cleanup()

    def evaluate(self, cron, timestamp):
        return evaluate_schedule(
            cron,
            datetime.fromisoformat(timestamp.replace("Z", "+00:00")),
            self.root,
        )

    def test_summer_schedule_accepted_in_taiwan_window(self):
        result = self.evaluate(SUMMER_CRON, "2026-07-06T19:46:00Z")
        self.assertTrue(result["should_run"])
        self.assertEqual(result["report_date"], "2026-07-07")

    def test_winter_schedule_accepted_in_taiwan_window(self):
        result = self.evaluate(WINTER_CRON, "2026-12-04T20:46:00Z")
        self.assertTrue(result["should_run"])
        self.assertEqual(result["report_date"], "2026-12-07")

    def test_retry_at_ten_minutes_is_accepted(self):
        result = self.evaluate(WINTER_CRON, "2026-12-04T20:55:00Z")
        self.assertTrue(result["should_run"])
        self.assertEqual(result["delay_minutes"], 10.0)

    def test_event_at_fifteen_minutes_is_rejected(self):
        result = self.evaluate(WINTER_CRON, "2026-12-04T21:00:00Z")
        self.assertFalse(result["should_run"])
        self.assertEqual(result["reason"], "OUTSIDE_TAIWAN_ACCEPTANCE_WINDOW")

    def test_wrong_seasonal_cron_is_rejected(self):
        result = self.evaluate(WINTER_CRON, "2026-07-06T19:46:00Z")
        self.assertFalse(result["should_run"])
        self.assertEqual(result["reason"], "WRONG_SEASONAL_CRON")

    def test_weekend_outside_production_days_is_rejected(self):
        result = self.evaluate(SUMMER_CRON, "2026-07-05T19:46:00Z")
        self.assertFalse(result["should_run"])
        self.assertEqual(result["reason"], "OUTSIDE_TAIWAN_PRODUCTION_DAYS")

    def test_saturday_production_maps_to_monday_report(self):
        self.assertEqual(
            expected_report_date(datetime(2026, 12, 5).date()).isoformat(),
            "2026-12-07",
        )

    def test_existing_report_run_blocks_duplicate_schedule(self):
        run_dir = self.root / "production" / "runs" / "TAC-2026-12-07-123456"
        run_dir.mkdir()
        (run_dir / "run-context.json").write_text(
            '{"report_date":"2026-12-07","run_id":"TAC-2026-12-07-123456"}',
            encoding="utf-8",
        )
        (run_dir / "run-state.json").write_text('{"run_id":"TAC-2026-12-07-123456","report_date":"2026-12-07"}', encoding="utf-8")
        result = self.evaluate(WINTER_CRON, "2026-12-04T20:46:00Z")
        self.assertFalse(result["should_run"])
        self.assertEqual(result["reason"], "REPORT_RUN_ALREADY_EXISTS")

    def test_legacy_context_without_run_state_does_not_block_new_blank_first_run(self):
        run_dir = self.root / "production" / "runs" / "TAC-2026-12-07-legacy"
        run_dir.mkdir()
        (run_dir / "run-context.json").write_text(
            '{"report_date":"2026-12-07","run_id":"TAC-2026-12-07-legacy"}',
            encoding="utf-8",
        )
        result = self.evaluate(WINTER_CRON, "2026-12-04T20:46:00Z")
        self.assertTrue(result["should_run"])
        self.assertEqual(result["reason"], "VALID_SEASONAL_SCHEDULE")

    def test_late_delayed_event_is_rejected_even_with_matching_cron(self):
        result = self.evaluate(WINTER_CRON, "2026-12-05T10:00:00Z")
        self.assertFalse(result["should_run"])
        self.assertEqual(result["reason"], "OUTSIDE_TAIWAN_ACCEPTANCE_WINDOW")


    def test_state_without_context_blocks_duplicate_schedule(self):
        run_dir = self.root / "production" / "runs" / "TAC-2026-12-07-state-only"
        run_dir.mkdir()
        (run_dir / "run-state.json").write_text(
            '{"run_id":"TAC-2026-12-07-state-only","report_date":"2026-12-07"}',
            encoding="utf-8",
        )
        result = self.evaluate(WINTER_CRON, "2026-12-04T20:46:00Z")
        self.assertFalse(result["should_run"])
        self.assertEqual(result["reason"], "REPORT_RUN_ALREADY_EXISTS")

    def test_malformed_state_fails_closed(self):
        run_dir = self.root / "production" / "runs" / "TAC-2026-12-07-bad-state"
        run_dir.mkdir()
        (run_dir / "run-state.json").write_text("{broken", encoding="utf-8")
        result = self.evaluate(WINTER_CRON, "2026-12-04T20:46:00Z")
        self.assertFalse(result["should_run"])
        self.assertEqual(result["reason"], "RUN_LEDGER_UNREADABLE")

    def test_state_run_id_mismatch_fails_closed(self):
        run_dir = self.root / "production" / "runs" / "TAC-2026-12-07-mismatch"
        run_dir.mkdir()
        (run_dir / "run-state.json").write_text(
            '{"run_id":"TAC-2026-12-07-other","report_date":"2026-12-07"}',
            encoding="utf-8",
        )
        result = self.evaluate(WINTER_CRON, "2026-12-04T20:46:00Z")
        self.assertFalse(result["should_run"])
        self.assertEqual(result["reason"], "RUN_LEDGER_UNREADABLE")

    def test_context_run_id_mismatch_fails_closed(self):
        run_dir = self.root / "production" / "runs" / "TAC-2026-12-07-context-mismatch"
        run_dir.mkdir()
        (run_dir / "run-context.json").write_text(
            '{"run_id":"TAC-2026-12-07-other","report_date":"2026-12-07"}',
            encoding="utf-8",
        )
        result = self.evaluate(WINTER_CRON, "2026-12-04T20:46:00Z")
        self.assertFalse(result["should_run"])
        self.assertEqual(result["reason"], "RUN_LEDGER_UNREADABLE")

    def test_unclassified_same_date_directory_fails_closed(self):
        run_dir = self.root / "production" / "runs" / "TAC-2026-12-07-empty"
        run_dir.mkdir()
        result = self.evaluate(WINTER_CRON, "2026-12-04T20:46:00Z")
        self.assertFalse(result["should_run"])
        self.assertEqual(result["reason"], "RUN_LEDGER_UNREADABLE")


if __name__ == "__main__":
    unittest.main()
