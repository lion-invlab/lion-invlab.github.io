import copy, json, tempfile, unittest
from pathlib import Path
from stage4_absence import apply_stage4_absence_payload
from prepare_stage4_absence import prepare_stage4_absence
from run_state import initial_run_state, transition_state
from run_stage5 import validate_stage4_absence_sentiment, absence_region_market_comment, determine_stage5_status

CONTEXT={"run_id":"TAC-2026-12-18-TEST","report_date":"2026-12-18","trading_date":"2026-12-17"}
RECEIPT={"status":"SKIPPED_DEADLINE","error_code":"DELIVERY_DEADLINE_EXCEEDED_STAGE4_ABSENT",
 "absence_reason":"Stage 4 editorial handoff was not submitted by the 06:45 Asia/Taipei deadline.",
 "declared_at_taipei":"2026-12-18T06:45:00+08:00",**CONTEXT}

class Stage4AbsenceStage5CompatibilityTests(unittest.TestCase):
    def test_absent_stage4_can_never_be_promoted_to_plain_pass(self):
        stage2 = {"status": "PASS", "pending_rows": []}
        fixture = {"pending_items": []}
        self.assertEqual(
            determine_stage5_status(stage2, fixture, stage4_absent=True),
            "DELIVERED_WITH_NOTES",
        )
        self.assertEqual(
            determine_stage5_status(stage2, fixture, stage4_absent=False),
            "PASS",
        )

    def test_absence_sentiment_needs_marker_and_receipt_metadata_not_error_code_in_prose(self):
        result = validate_stage4_absence_sentiment(
            "本日分析缺席，僅行情與行事曆。本日市場情緒分析缺席。",
            RECEIPT,
        )
        self.assertEqual(result["status"], "ABSENT_DEADLINE")
        self.assertEqual(result["reason"], RECEIPT["absence_reason"])
        with self.assertRaisesRegex(ValueError, "visible marker"):
            validate_stage4_absence_sentiment("市場情緒資料待確認。", RECEIPT)
        with self.assertRaisesRegex(ValueError, "error_code/reason"):
            validate_stage4_absence_sentiment(
                "本日分析缺席，僅行情與行事曆。",
                {**RECEIPT, "error_code": "", "absence_reason": ""},
            )

    def test_absence_region_comment_never_requires_minimum_verified_rows(self):
        formatter = lambda rows: "、".join(f"{name} {value:+.2f}%" for name, value in rows)
        self.assertEqual(
            absence_region_market_comment("美股", [], formatter),
            "美股行情資料待確認；本日分析缺席，不提供市場解讀。",
        )
        self.assertEqual(
            absence_region_market_comment("亞股", [("Nikkei", 1.25)], formatter),
            "亞股已核實行情：Nikkei +1.25%。本日分析缺席，不提供市場解讀。",
        )


class Stage4AbsencePayloadTests(unittest.TestCase):
    def test_populates_explicit_absence_without_any_analysis_or_news(self):
        fixture={"summary_title":"stale title","summary_points":[{"label":"old","text":"old"}],
                 "market_analysis":{"macro":{"paragraphs":["old text"],"sources":[{"url":"https://old.example"}]}},
                 "focus_news":[{"title":"old"}],"headlines":[{"title":"old"}]}
        result=apply_stage4_absence_payload(fixture,RECEIPT,CONTEXT)
        self.assertEqual(result["status"],"APPLIED")
        self.assertEqual(fixture["summary_title"],"本日分析缺席，僅行情與行事曆")
        self.assertIn("本日分析缺席，僅行情與行事曆",fixture["summary_points"][0]["text"])
        self.assertEqual(fixture["editorial_absence"]["error_code"],RECEIPT["error_code"])
        self.assertEqual(fixture["focus_news"],[])
        self.assertEqual(fixture["headlines"],[])
        self.assertEqual(set(fixture["market_analysis"]),{"political","policy_industry","macro","markets","strategy"})
        self.assertTrue(all(x["sources"]==[] for x in fixture["market_analysis"].values()))
        self.assertTrue(all("本日分析缺席" in x["paragraphs"][0] for x in fixture["market_analysis"].values()))
        self.assertEqual(fixture["editorial_absence"]["reason"],RECEIPT["absence_reason"])

    def test_rejects_wrong_run_or_non_deadline_absence(self):
        with self.assertRaisesRegex(ValueError,"run_id"):
            apply_stage4_absence_payload({},RECEIPT,{**CONTEXT,"run_id":"OTHER"})
        with self.assertRaisesRegex(ValueError,"SKIPPED_DEADLINE"):
            apply_stage4_absence_payload({},{**RECEIPT,"status":"FAILED"},CONTEXT)

    def test_does_not_mutate_receipt_or_context(self):
        receipt=copy.deepcopy(RECEIPT); context=copy.deepcopy(CONTEXT)
        apply_stage4_absence_payload({},receipt,context)
        self.assertEqual(receipt,RECEIPT); self.assertEqual(context,CONTEXT)


def build_absent_run(run_dir: Path, *, failed_stage4: bool = True) -> dict:
    run_id = "TAC-2026-12-18-ABSENCE-TEST"
    context = {"run_id": run_id, "report_date": "2026-12-18", "trading_date": "2026-12-17"}
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "run-context.json").write_text(json.dumps(context), encoding="utf-8")
    stage1 = {"run_id": run_id, "status": "PASS"}
    state = initial_run_state(context, stage1, "a" * 64, now="2026-12-18T04:00:00+08:00")
    state = transition_state(state, stage="STAGE_2", expected_version=state["state_version"],
        expected_status="READY", new_status="RUNNING", now="2026-12-18T04:05:00+08:00",
        lease_owner="test", lease_expires_at="2026-12-18T04:35:00+08:00")
    state = transition_state(state, stage="STAGE_2", expected_version=state["state_version"],
        expected_status="RUNNING", new_status="PASS", now="2026-12-18T04:20:00+08:00",
        output_sha256="b" * 64, receipt_path=f"production/runs/{run_id}/stage2-receipt.json")
    state = transition_state(state, stage="STAGE_3", expected_version=state["state_version"],
        expected_status="READY", new_status="RUNNING", now="2026-12-18T04:21:00+08:00",
        lease_owner="test", lease_expires_at="2026-12-18T04:51:00+08:00")
    state = transition_state(state, stage="STAGE_3", expected_version=state["state_version"],
        expected_status="RUNNING", new_status="PASS", now="2026-12-18T04:25:00+08:00",
        output_sha256="c" * 64, receipt_path=f"production/runs/{run_id}/stage3-calendar-receipt.json")
    (run_dir / "stage3-calendar-receipt.json").write_text(
        json.dumps({"run_id": run_id, "status": "PASS"}), encoding="utf-8")
    if failed_stage4:
        state = transition_state(state, stage="STAGE_4", expected_version=state["state_version"],
            expected_status="READY", new_status="RUNNING", now="2026-12-18T04:30:00+08:00",
            lease_owner="test", lease_expires_at="2026-12-18T05:00:00+08:00")
        state = transition_state(state, stage="STAGE_4", expected_version=state["state_version"],
            expected_status="RUNNING", new_status="FAILED", now="2026-12-18T05:01:00+08:00",
            error_code="STAGE4_WORKER_FAILED", reason="Worker failed before submitting editorial content.")
    (run_dir / "run-state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return context


class Stage4AbsenceDeadlineTests(unittest.TestCase):
    def test_absence_requires_deadline_to_have_arrived(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "TAC-2026-12-18-ABSENCE-TEST"
            build_absent_run(run_dir)
            with self.assertRaisesRegex(ValueError, "before 06:45"):
                prepare_stage4_absence(run_dir, now="2026-12-18T06:44:59+08:00")
            self.assertFalse((run_dir / "stage4-absence-receipt.json").exists())

    def test_does_not_supersede_an_active_stage4_lease(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "TAC-2026-12-18-ABSENCE-TEST"
            build_absent_run(run_dir, failed_stage4=False)
            state_path = run_dir / "run-state.json"
            state = json.loads(state_path.read_text(encoding="utf-8"))
            state = transition_state(
                state, stage="STAGE_4", expected_version=state["state_version"],
                expected_status="READY", new_status="RUNNING",
                now="2026-12-18T06:40:00+08:00", lease_owner="active-stage4-worker",
                lease_expires_at="2026-12-18T07:10:00+08:00",
            )
            state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "active or completed state: RUNNING"):
                prepare_stage4_absence(run_dir, now="2026-12-18T06:45:00+08:00")
            self.assertFalse((run_dir / "stage4-absence-receipt.json").exists())

    def test_recovers_when_receipt_was_written_before_state_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "TAC-2026-12-18-ABSENCE-TEST"
            build_absent_run(run_dir)
            receipt_path = run_dir / "stage4-absence-receipt.json"
            context = json.loads((run_dir / "run-context.json").read_text(encoding="utf-8"))
            interrupted_receipt = {
                **RECEIPT,
                "run_id": context["run_id"],
                "deadline": "06:45 Asia/Taipei",
                "market_data_source": "Same-Run Stage 2 frozen market snapshot",
                "calendar_source": "Same-Run Stage 3 calendar receipt",
            }
            receipt_path.write_text(json.dumps(interrupted_receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            original = receipt_path.read_bytes()
            recovered = prepare_stage4_absence(run_dir, now="2026-12-18T06:46:00+08:00")
            state = json.loads((run_dir / "run-state.json").read_text(encoding="utf-8"))
            self.assertEqual(recovered, interrupted_receipt)
            self.assertEqual(state["stages"]["STAGE_4"]["status"], "SKIPPED")
            self.assertEqual(state["stages"]["STAGE_5"]["status"], "READY")
            self.assertEqual(receipt_path.read_bytes(), original)

    def test_deadline_absence_preserves_failure_history_and_unlocks_stage5(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "TAC-2026-12-18-ABSENCE-TEST"
            context = build_absent_run(run_dir)
            receipt = prepare_stage4_absence(run_dir, now="2026-12-18T06:45:00+08:00")
            state = json.loads((run_dir / "run-state.json").read_text(encoding="utf-8"))
            stage4 = state["stages"]["STAGE_4"]
            self.assertEqual(stage4["status"], "SKIPPED")
            self.assertEqual(state["stages"]["STAGE_5"]["status"], "READY")
            self.assertEqual(state["stages"]["STAGE_6"]["status"], "NOT_STARTED")
            self.assertTrue(any(x.get("to_status") == "FAILED" for x in stage4["attempt_history"]))
            self.assertTrue(any(x.get("to_status") == "SKIPPED" for x in stage4["attempt_history"]))
            self.assertEqual(receipt["run_id"], context["run_id"])
            self.assertEqual(receipt["error_code"], "DELIVERY_DEADLINE_EXCEEDED_STAGE4_ABSENT")
            self.assertTrue(receipt["prior_stage4_errors"])
            self.assertEqual(receipt["prior_stage4_errors"][0]["error_code"], "STAGE4_WORKER_FAILED")
            self.assertIn("Worker failed", receipt["prior_stage4_errors"][0]["reason"])
            self.assertIn("STAGE4_WORKER_FAILED", receipt["absence_reason"])
            self.assertIn("Worker failed", receipt["absence_reason"])
            self.assertEqual(receipt["deadline"], "06:45 Asia/Taipei")
            self.assertEqual(receipt["declared_at_taipei"], "2026-12-18T06:45:00+08:00")
            # A repeated wake-up is idempotent and must not rewrite the immutable receipt.
            receipt_bytes = (run_dir / "stage4-absence-receipt.json").read_bytes()
            again = prepare_stage4_absence(run_dir, now="2026-12-18T06:46:00+08:00")
            self.assertEqual(again, receipt)
            self.assertEqual((run_dir / "stage4-absence-receipt.json").read_bytes(), receipt_bytes)

if __name__=="__main__": unittest.main()
