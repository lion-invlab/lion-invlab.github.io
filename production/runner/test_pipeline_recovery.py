#!/usr/bin/env python3
"""Regression tests for the 2026-12-15 Stage 1 handoff and 2026-12-16 MOVE repair.

Covers the two real failures:
- 2026-12-15: Stage 1 late after checkpoint takeover; Stage 2 recovery must resume.
- 2026-12-16: MOVE non-session enum alias rejected by exact-match validator.
"""
import inspect
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from record_stage_failure import record_failure  # noqa: E402
from run_stage2 import completed_stage2_handoff  # noqa: E402
from run_state import transition_state  # noqa: E402
from validate_chatgpt_web_observations import (  # noqa: E402
    is_move_after_hours_quote,
    normalize_observation_enums,
    normalize_fear_greed_backup_mapping,
    validate_bundle,
)
from watchdog import decide  # noqa: E402
from prepare_stage4_absence import prepare_stage4_absence  # noqa: E402

TAIPEI = ZoneInfo("Asia/Taipei")


def move_row(**overrides):
    row = {
        "group": "risk", "name": "move",
        "source_url": "https://www.tradingview.com/symbols/ICE-MOVE/",
        "source_type": "TRADINGVIEW_HISTORICAL_PAGE",
        "read_status": "PAGE_CONTENT_READ_SUCCESS",
        "quote_basis": "LATEST_NON_SESSION_QUOTE_AS_CLOSE",
        "market_session_status": "NON_SESSION_AFTER_US_CLOSE",
        "observed_date_basis": "LATEST_NON_SESSION_QUOTE_AFTER_US_CLOSE",
        "observed_value": 92.5994, "observed_change": 5.44,
        "observed_value_field": "Price", "observed_change_field": "Change %",
        "target_date": "2026-12-16", "observed_date": "2026-12-16",
        "captured_at_utc": "2026-12-16T21:15:12Z",
        "finished_at_utc": "2026-12-16T21:15:12Z",
    }
    row.update(overrides)
    return row


def make_run(root: Path, run_id="TAC-2026-12-16-49647276645",
             report_date="2026-12-16", trading_date="2026-12-16", stages=None, files=()):
    run_dir = root / "production" / "runs" / run_id
    run_dir.mkdir(parents=True)
    stage_names = ("STAGE_1", "STAGE_2", "STAGE_3", "STAGE_4", "STAGE_5", "STAGE_6")
    defaults = {"STAGE_1": "PASS", "STAGE_2": "READY", "STAGE_3": "NOT_STARTED",
                "STAGE_4": "NOT_STARTED", "STAGE_5": "NOT_STARTED", "STAGE_6": "NOT_STARTED"}
    defaults.update(stages or {})
    state = {
        "schema_version": "1.0", "state_version": 1, "run_id": run_id,
        "report_date": report_date, "production_date": report_date,
        "trading_date": trading_date, "main_commit_sha": "0" * 40,
        "workflow_run_id": "49647276645",
        "created_at": ("2026-12-15T05:06:04Z" if report_date == "2026-12-15" else "2026-12-16T21:06:04Z"),
        "updated_at": ("2026-12-15T05:06:04Z" if report_date == "2026-12-15" else "2026-12-16T21:06:04Z"),
        "current_stage": "STAGE_2", "last_passed_stage": "STAGE_1",
        "overall_status": "RUNNING",
        "stages": {name: {"status": defaults[name], "attempt": 0, "started_at": None,
                          "completed_at": None, "input_sha256": None,
                          "output_sha256": None, "receipt_path": None,
                          "error_code": None, "lease_owner": None,
                          "lease_expires_at": None} for name in stage_names},
    }
    (run_dir / "run-state.json").write_text(json.dumps(state), encoding="utf-8")
    (run_dir / "run-context.json").write_text(json.dumps(
        {"run_id": run_id, "report_date": report_date}), encoding="utf-8")
    for name in files:
        (run_dir / name).write_text("{}", encoding="utf-8")
    return run_dir


class FearGreedBackupMappingTests(unittest.TestCase):
    def setUp(self):
        self.source = {
            "source_role": "BACKUP_1",
            "approved_backup_urls": [
                "https://fgscore.com/en/markets/sp500",
                "https://staging.fcontext.com/en/fear-and-greed",
            ],
        }
        self.row = {
            "group": "risk", "name": "fear_greed",
            "source_url": "https://fgscore.com/en/markets/sp500",
            "observed_value_field": "Score",
            "observed_change_field": "Change to now",
            "observed_headers": ["When", "Score", "Change to now", "Band"],
        }

    def test_adjacent_display_column_is_normalized_to_native_score_band(self):
        normalize_fear_greed_backup_mapping(
            self.row, self.source, "CHATGPT_WEB_OPEN_HISTORICAL_PAGE"
        )
        self.assertEqual(self.row["observed_value_field"], "Score")
        self.assertEqual(self.row["observed_change_field"], "Band")
        self.assertEqual(self.row["source_role"], "BACKUP_1")

    def test_normalization_fails_closed_without_band_header(self):
        self.row["observed_headers"].remove("Band")
        with self.assertRaisesRegex(ValueError, "Score and Band"):
            normalize_fear_greed_backup_mapping(
                self.row, self.source, "CHATGPT_WEB_OPEN_HISTORICAL_PAGE"
            )

    def test_normalization_fails_closed_for_unapproved_url(self):
        self.row["source_url"] = "https://example.com/fear-greed"
        with self.assertRaisesRegex(ValueError, "approved backup URL"):
            normalize_fear_greed_backup_mapping(
                self.row, self.source, "CHATGPT_WEB_OPEN_HISTORICAL_PAGE"
            )

    def test_primary_cnn_dashboard_is_not_rewritten(self):
        original = dict(self.row)
        normalize_fear_greed_backup_mapping(
            self.row, self.source, "CNN_OFFICIAL_CURRENT_DASHBOARD"
        )
        self.assertEqual(self.row, original)


    def test_normalization_runs_before_generic_field_allowlist(self):
        validator_source = inspect.getsource(validate_bundle)
        self.assertLess(
            validator_source.index("normalize_fear_greed_backup_mapping(raw, source, method)"),
            validator_source.index("invalid historical table field mapping"),
        )

class MoveEnumTests(unittest.TestCase):
    def test_alias_accepted_after_close(self):
        row = move_row()
        self.assertTrue(is_move_after_hours_quote(row, "risk", "move"))
        self.assertEqual(row["market_session_status"], "NON_SESSION")
        self.assertEqual(row["market_session_status_raw"], "NON_SESSION_AFTER_US_CLOSE")

    def test_in_session_capture_rejected_despite_label(self):
        row = move_row(captured_at_utc="2026-12-16T18:00:00Z",
                       finished_at_utc="2026-12-16T18:00:00Z")
        self.assertFalse(is_move_after_hours_quote(row, "risk", "move"))

    def test_unknown_enum_not_normalized(self):
        row = normalize_observation_enums({"market_session_status": "WHATEVER"})
        self.assertEqual(row["market_session_status"], "WHATEVER")


class FailurePersistenceTests(unittest.TestCase):
    def test_ready_stage_becomes_deferred(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = make_run(Path(tmp))
            result = record_failure(run_dir, "WORKFLOW_JOB_FAILED_TEST")
            self.assertEqual(result["status"], "FAILED")
            state = json.loads((run_dir / "run-state.json").read_text())
            self.assertEqual(state["stages"]["STAGE_2"]["status"], "FAILED")
            self.assertEqual(state["stages"]["STAGE_2"]["error_code"],
                             "WORKFLOW_JOB_FAILED_TEST")

    def test_submitted_stage_becomes_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = make_run(Path(tmp), stages={"STAGE_2": "SUBMITTED"})
            result = record_failure(run_dir, "VALIDATOR_FAILED")
            self.assertEqual(result["status"], "FAILED")
            state = json.loads((run_dir / "run-state.json").read_text())
            self.assertEqual(state["overall_status"], "FAILED")


class WatchdogTests(unittest.TestCase):
    def at(self, hhmm, day="2026-12-16"):
        return datetime.fromisoformat(f"{day}T{hhmm}:00").replace(tzinfo=TAIPEI)

    def test_20261215_stage1_late_after_checkpoint_takeover_recovers_stage2(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_run(
                Path(tmp), run_id="TAC-2026-12-15-00000000000",
                report_date="2026-12-15", trading_date="2026-12-14",
                stages={"STAGE_2": "SUBMITTED"},
                files=("market-history-web-observations.json",),
            )
            result = decide(Path(tmp), self.at("05:30", day="2026-12-15"))
            self.assertEqual(result["action"], "dispatch_recover")

    def test_20261217_multiple_attempts_reuse_same_run_and_keep_both_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_id="TAC-2026-12-17-49904974589"
            run_dir=make_run(Path(tmp),run_id=run_id,report_date="2026-12-17",trading_date="2026-12-16")
            state=json.loads((run_dir/"run-state.json").read_text())
            def move(old,new,**kwargs):
                nonlocal state
                state=transition_state(state,stage="STAGE_2",expected_version=state["state_version"],
                    expected_status=old,new_status=new,now="2026-12-17T00:00:00Z",**kwargs)
            move("READY","RUNNING",lease_owner="worker-1",lease_expires_at="2026-12-17T00:15:00Z")
            move("RUNNING","FAILED",error_code="DEC17_ATTEMPT_1",reason="first attempt failed")
            move("FAILED","READY",recovery=True)
            move("READY","RUNNING",lease_owner="worker-2",lease_expires_at="2026-12-17T00:30:00Z")
            move("RUNNING","FAILED",error_code="DEC17_ATTEMPT_2",reason="second attempt failed")
            move("FAILED","READY",recovery=True)
            move("READY","RUNNING",lease_owner="worker-3",lease_expires_at="2026-12-17T00:45:00Z")
            move("RUNNING","SUBMITTED",output_sha256="a"*64)
            move("SUBMITTED","PASS",receipt_path="stage2-receipt.json",output_sha256="b"*64)
            state["stages"]["STAGE_3"]["status"]="PASS"
            state["stages"]["STAGE_4"]["status"]="PASS"
            (run_dir/"run-state.json").write_text(json.dumps(state),encoding="utf-8")
            result=decide(Path(tmp),self.at("06:00",day="2026-12-17"))
            self.assertEqual(state["run_id"],run_id)
            self.assertEqual(state["stages"]["STAGE_2"]["attempt"],3)
            failures=[e for e in state["stages"]["STAGE_2"]["attempt_history"] if e["to_status"]=="FAILED"]
            self.assertEqual([e["error_code"] for e in failures],["DEC17_ATTEMPT_1","DEC17_ATTEMPT_2"])
            self.assertEqual(result["run_id"],run_id)
            self.assertEqual(result["action"],"dispatch_continue")

    def test_completed_stage2_wake_is_a_verified_noop_and_preserves_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir=Path(tmp)
            run_id="TAC-2026-12-17-49904974589"
            for status in ("PASS","DELIVERED_WITH_NOTES"):
                receipt={"run_id":run_id,"status":status}
                summary={"run_id":run_id,"status":status}
                (run_dir/"stage2-market-snapshot-receipt.json").write_text(json.dumps(receipt),encoding="utf-8")
                (run_dir/"stage2-run-summary.json").write_text(json.dumps(summary),encoding="utf-8")
                before={(run_dir/name).read_bytes() for name in ("stage2-market-snapshot-receipt.json","stage2-run-summary.json")}
                result=completed_stage2_handoff(run_dir,{"run_id":run_id,"stages":{"STAGE_2":{"status":status}}})
                after={(run_dir/name).read_bytes() for name in ("stage2-market-snapshot-receipt.json","stage2-run-summary.json")}
                self.assertEqual(result["status"],"NOOP_ALREADY_COMPLETE")
                self.assertEqual(before,after)

    def test_0645_deadline_dispatches_delivery_when_stage4_is_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir=make_run(Path(tmp))
            state=json.loads((run_dir/"run-state.json").read_text())
            state["stages"]["STAGE_2"]["status"]="DELIVERED_WITH_NOTES"
            state["stages"]["STAGE_3"]["status"]="PASS"
            state["stages"]["STAGE_4"]["status"]="PASS"
            (run_dir/"run-state.json").write_text(json.dumps(state),encoding="utf-8")
            result=decide(Path(tmp),self.at("06:45"))
            self.assertEqual(result["action"],"dispatch_continue")
            self.assertIn("06:45 delivery deadline",result["reason"])

    def test_0645_deadline_uses_existing_stage4_content_even_before_stage4_state_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir=make_run(Path(tmp))
            (run_dir/"stage4-editorial-content.json").write_text("{}",encoding="utf-8")
            result=decide(Path(tmp),self.at("06:45"))
            self.assertEqual(result["action"],"dispatch_recover")
            self.assertIn("existing Stage 4 content",result["reason"])

    def test_0645_deadline_dispatches_absence_only_when_market_and_calendar_are_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir=make_run(Path(tmp),stages={"STAGE_2":"PASS","STAGE_3":"PASS","STAGE_4":"READY"})
            state=json.loads((run_dir/"run-state.json").read_text())
            state["stages"]["STAGE_2"]["receipt_path"]=f"production/runs/{run_dir.name}/stage2-market-snapshot-qa.json"
            state["stages"]["STAGE_3"]["receipt_path"]=f"production/runs/{run_dir.name}/stage3-calendar-receipt.json"
            (run_dir/"run-state.json").write_text(json.dumps(state),encoding="utf-8")
            (run_dir/"stage2-market-snapshot-qa.json").write_text("{}",encoding="utf-8")
            (run_dir/"stage3-calendar-receipt.json").write_text("{}",encoding="utf-8")
            result=decide(Path(tmp),self.at("06:45"))
            self.assertEqual(result["action"],"dispatch_continue")
            self.assertIn("Stage 4 absent",result["reason"])
            self.assertIn("STAGE_4",result["reason"])

    def test_0645_deadline_fails_closed_when_market_or_calendar_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_run(Path(tmp))
            result=decide(Path(tmp),self.at("06:45"))
            self.assertEqual(result["action"],"deadline_fail")
            self.assertIn("Stage 2 market data or Stage 3 calendar is missing",result["reason"])

    def test_watchdog_detects_failed_stage_before_recovery_shortcuts(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir=make_run(Path(tmp))
            state=json.loads((run_dir/"run-state.json").read_text())
            state["stages"]["STAGE_2"]["status"]="FAILED"
            (run_dir/"run-state.json").write_text(json.dumps(state),encoding="utf-8")
            (run_dir/"market-history-web-observations.json").write_text("{}",encoding="utf-8")
            result=decide(Path(tmp),self.at("06:00"))
            self.assertEqual(result["action"],"alert")
            self.assertIn("FAILED persisted",result["reason"])

    def test_no_run_dispatches_new(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = decide(Path(tmp), self.at("05:30"))
            self.assertEqual(result["action"], "dispatch_new")

    def test_observation_present_dispatches_recover(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_run(Path(tmp), stages={"STAGE_2": "SUBMITTED"},
                     files=("market-history-web-observations.json",))
            result = decide(Path(tmp), self.at("05:30"))
            self.assertEqual(result["action"], "dispatch_recover")

    def test_no_run_after_deadline_does_not_start_late_production(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=decide(Path(tmp),self.at("06:45"))
            self.assertEqual(result["action"],"alert")
            self.assertIn("no Run exists",result["reason"])

    def test_waiting_on_worker_alerts_at_0645_deadline(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_run(Path(tmp))
            result = decide(Path(tmp), self.at("06:45"))
            self.assertEqual(result["action"], "deadline_fail")

    def test_delivered_is_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_run(Path(tmp), stages={"STAGE_2": "PASS", "STAGE_3": "PASS",
                                        "STAGE_4": "PASS", "STAGE_5": "PASS",
                                        "STAGE_6": "PASS"})
            result = decide(Path(tmp), self.at("06:00"))
            self.assertEqual(result["action"], "none")

    def test_stage4_pass_dispatches_continue(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_run(Path(tmp), stages={"STAGE_2": "PASS", "STAGE_3": "PASS",
                                        "STAGE_4": "PASS", "STAGE_5": "READY"})
            result = decide(Path(tmp), self.at("06:00"))
            self.assertEqual(result["action"], "dispatch_continue")


if __name__ == "__main__":
    unittest.main()
