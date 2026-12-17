import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import accept_stage_submission as acceptor
import prepare_stage_amendment as amendment
from run_state import initial_run_state, transition_state


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def make_run(root):
    run_id = "TAC-2026-11-30-123456-1"
    run = root / "production" / "runs" / run_id
    context = {
        "run_id": run_id, "report_date": "2026-11-30",
        "production_date": "2026-11-28", "trading_date": "2026-11-27",
        "main_commit_sha": "1" * 40, "workflow_run_id": "123456",
    }
    put(run / "run-context.json", context)
    stage1_receipt = {"status": "PASS", "run_id": run_id,
                      "report_date": context["report_date"],
                      "trading_date": context["trading_date"]}
    state = initial_run_state(context, stage1_receipt, "a" * 64,
                              now="2026-11-28T00:00:00Z")
    put(run / "run-state.json", state)
    return run, context


def mark_stage2_and_stage3_pass(run):
    state_path = run / "run-state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state = transition_state(state, stage="STAGE_2", expected_version=state["state_version"],
        expected_status="READY", new_status="RUNNING", lease_owner="test",
        lease_expires_at="2026-11-28T00:10:00Z", now="2026-11-28T00:01:00Z")
    state = transition_state(state, stage="STAGE_2", expected_version=state["state_version"],
        expected_status="RUNNING", new_status="SUBMITTED", output_sha256="a"*64,
        now="2026-11-28T00:02:00Z")
    state = transition_state(state, stage="STAGE_2", expected_version=state["state_version"],
        expected_status="SUBMITTED", new_status="PASS", output_sha256="b"*64,
        receipt_path=f"production/runs/{run.name}/stage2-market-snapshot-receipt.json",
        now="2026-11-28T00:03:00Z")
    state = transition_state(state, stage="STAGE_3", expected_version=state["state_version"],
        expected_status="READY", new_status="RUNNING", lease_owner="test",
        lease_expires_at="2026-11-28T00:10:00Z", now="2026-11-28T00:04:00Z")
    state = transition_state(state, stage="STAGE_3", expected_version=state["state_version"],
        expected_status="RUNNING", new_status="PASS",
        receipt_path=f"production/runs/{run.name}/stage3-calendar-receipt.json",
        now="2026-11-28T00:05:00Z")
    put(state_path, state)
    candidates=[{"id":f"n{i}","title":f"News {i}","source":"Reuters","date":"2026-11-30",
                 "link":f"https://www.reuters.com/markets/{i}"} for i in range(1,16)]
    put(run/"stage4-research-bundle.json",{"candidate_news":candidates,"earnings":{"current_week":[],"previous_week":[]}})
    put(run/"stage2-run-summary.json",{"market_snapshot_sha256":"a"*64})
    put(run/"stage4-research-bundle-receipt.json",{"bundle_sha256":"b"*64})


def editorial_min_payload():
    return {"summary":"昨日市場窄幅反彈，主因為科技股回補；基調審慎，等待市場廣度確認。",
      "quick_read":["科技領漲但廣度不足。","殖利率牽動估值。","美元走強壓抑非美資產。","能源消息增加波動。","等待通膨與Fed訊號。"],
      "key_points":[{"event":f"事件{i}","inference":f"推論{i}","response":f"應對{i}"} for i in range(5)],
      "news_selection":{"focus_news":[f"n{i}" for i in range(1,6)],"headlines":[f"n{i}" for i in range(6,16)]},
      "earnings_judgment":[]}


class AcceptStageSubmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.run, self.context = make_run(self.root)
        self.patcher = patch.object(acceptor, "ROOT", self.root)
        self.patcher.start()
        self.amendment_patcher = patch.object(amendment, 'ROOT', self.root)
        self.amendment_patcher.start()

    def tearDown(self):
        self.amendment_patcher.stop()
        self.patcher.stop()
        self.temp.cleanup()

    def test_stage2_acceptance_checks_only_run_identity_and_dates(self):
        payload = {
            "run_id": self.context["run_id"],
            "report_date": self.context["report_date"],
            "trading_date": self.context["trading_date"],
            "observations": [{"group": "partial", "name": "incomplete"}],
        }
        put(self.run / "market-history-web-observations.json", payload)
        result = acceptor.accept_stage_submission(self.run, "STAGE_2")
        state = json.loads((self.run / "run-state.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "SUBMITTED")
        self.assertEqual(state["stages"]["STAGE_2"]["status"], "SUBMITTED")

    def test_stage2_corrected_submission_can_be_reaccepted_before_processing(self):
        artifact = self.run / "market-history-web-observations.json"
        payload = {"run_id":self.context["run_id"],"report_date":self.context["report_date"],
                   "trading_date":self.context["trading_date"]}
        put(artifact, payload)
        acceptor.accept_stage_submission(self.run, "STAGE_2")
        payload["revision"] = 2
        put(artifact, payload)
        result = acceptor.accept_stage_submission(self.run, "STAGE_2")
        state = json.loads((self.run / "run-state.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "SUBMITTED")
        self.assertEqual(state["stages"]["STAGE_2"]["status"], "SUBMITTED")
        self.assertEqual(state["stages"]["STAGE_2"]["attempt"], 2)

    def test_stage2_rejects_artifact_from_another_run(self):
        put(self.run / "market-history-web-observations.json", {
            "run_id": "TAC-OTHER-RUN",
            "report_date": self.context["report_date"],
            "trading_date": self.context["trading_date"],
        })
        with self.assertRaisesRegex(ValueError, "run_id"):
            acceptor.accept_stage_submission(self.run, "STAGE_2")

    def test_stage4_acceptance_checks_run_identity_after_stage3_completes(self):
        mark_stage2_and_stage3_pass(self.run)
        put(self.run / "stage4-editorial-content.json", editorial_min_payload())
        result = acceptor.accept_stage_submission(self.run, "STAGE_4")
        state = json.loads((self.run / "run-state.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "SUBMITTED")
        self.assertEqual(state["stages"]["STAGE_4"]["status"], "SUBMITTED")

    def test_stage4_corrected_submission_can_be_reaccepted_before_processing(self):
        mark_stage2_and_stage3_pass(self.run)
        artifact = self.run / "stage4-editorial-content.json"
        payload = editorial_min_payload()
        put(artifact, payload)
        acceptor.accept_stage_submission(self.run, "STAGE_4")
        payload["summary"] += "修訂。"
        put(artifact, payload)
        result = acceptor.accept_stage_submission(self.run, "STAGE_4")
        state = json.loads((self.run / "run-state.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "SUBMITTED")
        self.assertEqual(state["stages"]["STAGE_4"]["status"], "SUBMITTED")
        self.assertEqual(state["stages"]["STAGE_4"]["attempt"], 2)

    def test_stage4_corrected_submission_after_pass_is_audited_and_reaccepted(self):
        mark_stage2_and_stage3_pass(self.run)
        artifact = self.run / "stage4-editorial-content.json"
        payload = editorial_min_payload()
        put(artifact, payload)
        acceptor.accept_stage_submission(self.run, "STAGE_4")
        receipt = self.run / "stage4-analysis-receipt.json"
        put(receipt, {"status": "PASS", "revision": 1})
        state_path = self.run / "run-state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state = transition_state(state, stage="STAGE_4", expected_version=state["state_version"],
            expected_status="SUBMITTED", new_status="PASS",
            receipt_path=f"production/runs/{self.run.name}/stage4-analysis-receipt.json",
            output_sha256="c"*64, now="2026-11-28T00:06:00Z")
        put(state_path, state)
        amendment_result = amendment.prepare_amendment(
            self.run, "STAGE_4", "correct editorial content after Stage 4 PASS"
        )
        self.assertEqual(amendment_result["reopened_stages"], ["STAGE_4", "STAGE_5", "STAGE_6"])
        payload["summary"] += "修訂。"
        put(artifact, payload)
        result = acceptor.accept_stage_submission(self.run, "STAGE_4")
        state = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "SUBMITTED")
        self.assertEqual(state["stages"]["STAGE_4"]["status"], "SUBMITTED")
        self.assertEqual(state["stages"]["STAGE_4"]["attempt"], 2)
        self.assertEqual(len(state["amendment_history"]), 1)
        self.assertTrue((self.run / "stage4-revisions" / "revision-001.json").is_file())

    def test_stage4_rejects_wrong_run_identity(self):
        mark_stage2_and_stage3_pass(self.run)
        payload=editorial_min_payload()
        put(self.run / "stage4-editorial-content.json", {
            "run_id":"TAC-OTHER-RUN","report_date":self.context["report_date"],
            "trading_date":self.context["trading_date"],"editorial_min":payload
        })
        with self.assertRaisesRegex(ValueError, "run_id"):
            acceptor.accept_stage_submission(self.run, "STAGE_4")


    def test_20261217_four_rejections_are_written_together_and_self_repaired_in_three_rounds(self):
        mark_stage2_and_stage3_pass(self.run)
        bundle_path=self.run/"stage4-research-bundle.json"
        bundle=json.loads(bundle_path.read_text(encoding="utf-8"))
        bundle["candidate_news"].append({
            "id":"n16","title":"Valid alternate candidate","source":"Reuters","date":"2026-11-30",
            "link":"https://www.reuters.com/markets/valid-alternate"
        })
        bundle["candidate_news"][4]["link"]="https://unapproved.example/story"
        put(bundle_path,bundle)
        artifact=self.run/"stage4-editorial-content.json"

        # Round 1 recreates the four 12/17 rejection classes in one submission.
        round1=editorial_min_payload()
        round1["political_scan"]={"findings":[{"source_url":"model supplied binding"}]}
        round1["key_points"]=round1["key_points"][:4]
        round1["summary_title"]="模型自填鎖定標題"
        round1["summary"]="  昨日市場先定性，再說明主因與應對。  "
        round1["news_selection"]["focus_news"][0]=" n1 "
        put(artifact,round1)
        with self.assertRaisesRegex(ValueError,"all errors written"):
            acceptor.accept_stage_submission(self.run,"STAGE_4")
        task=json.loads((self.run/"task-stage4.json").read_text(encoding="utf-8"))
        rejected={item["item_id"] for item in task["rejected_items"]}
        self.assertTrue({"political_scan","core_observation","summary_title","n5"}.issubset(rejected),rejected)
        self.assertEqual(task["repair_round"],1)
        self.assertEqual(task["retry_status"],"AUTO_RETRY_REQUIRED")
        self.assertTrue(task["preserve_valid_sections"])

        # Round 2 repairs three classes; the only remaining rejection is point count.
        round2=editorial_min_payload()
        round2["key_points"]=round2["key_points"][:4]
        round2["news_selection"]["focus_news"][-1]="n16"
        put(artifact,round2)
        with self.assertRaisesRegex(ValueError,"all errors written"):
            acceptor.accept_stage_submission(self.run,"STAGE_4")
        task=json.loads((self.run/"task-stage4.json").read_text(encoding="utf-8"))
        self.assertEqual(task["repair_round"],2)
        self.assertEqual([item["item_id"] for item in task["rejected_items"]],["core_observation"])

        # Round 3 succeeds; whitespace and padded IDs are normalized by the program.
        round3=editorial_min_payload()
        round3["summary"]="  昨日市場先定性，再說明主因與應對。  "
        round3["news_selection"]["focus_news"][0]=" n1 "
        round3["news_selection"]["focus_news"][-1]=" n16 "
        put(artifact,round3)
        result=acceptor.accept_stage_submission(self.run,"STAGE_4")
        accepted=json.loads(artifact.read_text(encoding="utf-8"))
        task=json.loads((self.run/"task-stage4.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"],"SUBMITTED")
        self.assertEqual(accepted["editorial_min"]["summary"],"昨日市場先定性，再說明主因與應對。")
        self.assertEqual(accepted["editorial_min"]["news_selection"]["focus_news"][0],"n1")
        self.assertEqual(accepted["editorial_min"]["news_selection"]["focus_news"][-1],"n16")
        self.assertEqual(task["repair_round"],2)
        self.assertEqual(task["status"],"ACCEPTED")
        self.assertEqual(task["rejected_items"],[])


if __name__ == "__main__":
    unittest.main()
