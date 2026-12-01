import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import prepare_stage_amendment as amendment
from run_state import initial_run_state, transition_state


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")


def make_run(root):
    run_id = "TAC-2026-12-01-123456"
    run = root / "production" / "runs" / run_id
    context = {
        "run_id": run_id, "report_date": "2026-12-01",
        "production_date": "2026-12-01", "trading_date": "2026-11-30",
        "main_commit_sha": "1" * 40, "workflow_run_id": "123456",
    }
    put(run / "run-context.json", context)
    receipt = {"status": "PASS", "run_id": run_id}
    state = initial_run_state(context, receipt, "a" * 64, now="2026-12-01T00:00:00Z")
    put(run / "run-state.json", state)
    return run


def pass_stage(state, stage, receipt):
    state = transition_state(state, stage=stage,
        expected_version=state["state_version"], expected_status="READY",
        new_status="RUNNING", lease_owner="test",
        lease_expires_at="2026-12-01T00:10:00Z", now="2026-12-01T00:01:00Z")
    return transition_state(state, stage=stage,
        expected_version=state["state_version"], expected_status="RUNNING",
        new_status="PASS", receipt_path=receipt, output_sha256="b" * 64,
        now="2026-12-01T00:02:00Z")


def stage2_and_stage3_pass(run):
    path = run / "run-state.json"
    state = json.loads(path.read_text())
    state = pass_stage(state, "STAGE_2", f"production/runs/{run.name}/stage2-market-snapshot-receipt.json")
    state = pass_stage(state, "STAGE_3", f"production/runs/{run.name}/stage3-calendar-receipt.json")
    put(path, state)


def stage4_pass(run):
    stage2_and_stage3_pass(run)
    path = run / "run-state.json"
    state = json.loads(path.read_text())
    state = transition_state(state, stage="STAGE_4",
        expected_version=state["state_version"], expected_status="READY",
        new_status="RUNNING", lease_owner="test",
        lease_expires_at="2026-12-01T00:10:00Z", now="2026-12-01T00:03:00Z")
    state = transition_state(state, stage="STAGE_4",
        expected_version=state["state_version"], expected_status="RUNNING",
        new_status="SUBMITTED", output_sha256="c" * 64,
        now="2026-12-01T00:04:00Z")
    state = transition_state(state, stage="STAGE_4",
        expected_version=state["state_version"], expected_status="SUBMITTED",
        new_status="PASS", receipt_path=f"production/runs/{run.name}/stage4-analysis-receipt.json",
        output_sha256="d" * 64, now="2026-12-01T00:05:00Z")
    put(path, state)


class PrepareStageAmendmentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.run = make_run(self.root)
        self.patch = patch.object(amendment, "ROOT", self.root)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_stage2_amendment_preserves_stage1_and_reopens_stage2_to_stage6(self):
        stage2_and_stage3_pass(self.run)
        put(self.run / "market-history-web-observations.json", {"revision": 1})
        put(self.run / "stage2-market-snapshot-receipt.json", {"status": "PASS"})
        put(self.run / "stage3-calendar-receipt.json", {"status": "PASS"})
        result = amendment.prepare_amendment(self.run, "STAGE_2", "correct market observation")
        state = json.loads((self.run / "run-state.json").read_text())
        self.assertEqual(result["reopened_stages"], ["STAGE_2", "STAGE_3", "STAGE_4", "STAGE_5", "STAGE_6"])
        self.assertEqual(state["stages"]["STAGE_1"]["status"], "PASS")
        self.assertEqual(state["stages"]["STAGE_2"]["status"], "READY")
        self.assertEqual(state["stages"]["STAGE_3"]["status"], "NOT_STARTED")
        self.assertFalse((self.run / "market-history-web-observations.json").exists())
        self.assertTrue((self.run / "stage2-revisions/revision-001-artifacts/market-history-web-observations.json").is_file())

    def test_stage4_amendment_preserves_stage1_to_stage3(self):
        stage4_pass(self.run)
        put(self.run / "stage4-editorial-content.json", {"revision": 1})
        put(self.run / "stage4-analysis-receipt.json", {"status": "PASS"})
        put(self.run / "stage5-render-qa-receipt.json", {"status": "FAILED"})
        result = amendment.prepare_amendment(self.run, "STAGE_4", "fix editorial handoff")
        state = json.loads((self.run / "run-state.json").read_text())
        self.assertEqual(result["reopened_stages"], ["STAGE_4", "STAGE_5", "STAGE_6"])
        for name in ("STAGE_1", "STAGE_2", "STAGE_3"):
            self.assertEqual(state["stages"][name]["status"], "PASS")
        self.assertEqual(state["stages"]["STAGE_4"]["status"], "READY")
        self.assertEqual(state["stages"]["STAGE_5"]["status"], "NOT_STARTED")
        self.assertTrue((self.run / "stage4-revisions/revision-001-artifacts/stage5-render-qa-receipt.json").is_file())

    def test_delivered_run_is_immutable(self):
        stage4_pass(self.run)
        state_path = self.run / "run-state.json"
        state = json.loads(state_path.read_text())
        state = pass_stage(state, "STAGE_5", f"production/runs/{self.run.name}/stage5-render-qa-receipt.json")
        state = pass_stage(state, "STAGE_6", f"production/runs/{self.run.name}/stage6-delivery-receipt.json")
        put(state_path, state)
        with self.assertRaisesRegex(ValueError, "delivered Run is immutable"):
            amendment.prepare_amendment(self.run, "STAGE_4", "late correction")

    def test_rolls_back_archive_and_revision_record_when_state_write_fails(self):
        stage4_pass(self.run)
        artifact = self.run / "stage4-editorial-content.json"
        put(artifact, {"revision": 1})
        original_atomic_json = amendment.atomic_json
        calls = {"count": 0}

        def fail_second_write(path, value):
            calls["count"] += 1
            if calls["count"] == 2:
                raise OSError("simulated state persistence failure")
            return original_atomic_json(path, value)

        with patch.object(amendment, "atomic_json", side_effect=fail_second_write):
            with self.assertRaisesRegex(OSError, "simulated"):
                amendment.prepare_amendment(self.run, "STAGE_4", "test rollback")
        self.assertTrue(artifact.is_file())
        self.assertFalse((self.run / "stage4-revisions/revision-001.json").exists())
        self.assertFalse((self.run / "stage4-revisions/revision-001-artifacts").exists())
        state = json.loads((self.run / "run-state.json").read_text())
        self.assertEqual(state["stages"]["STAGE_4"]["status"], "PASS")

    def test_refuses_while_a_stage_is_running(self):
        state_path = self.run / "run-state.json"
        state = json.loads(state_path.read_text())
        state = transition_state(state, stage="STAGE_2",
            expected_version=state["state_version"], expected_status="READY",
            new_status="RUNNING", lease_owner="worker",
            lease_expires_at="2026-12-01T00:10:00Z")
        put(state_path, state)
        with self.assertRaisesRegex(ValueError, "RUNNING"):
            amendment.prepare_amendment(self.run, "STAGE_2", "correct source")

    def test_requires_reason(self):
        with self.assertRaisesRegex(ValueError, "reason"):
            amendment.prepare_amendment(self.run, "STAGE_2", " ")

if __name__ == "__main__":
    unittest.main()
