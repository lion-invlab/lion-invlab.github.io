import json
import tempfile
import unittest
from pathlib import Path
from builder_approval import require_approved_builder, verify_governance_snapshot, GOVERNANCE_PATHS
from governance_compatibility import evaluate_compatibility
import run_stage5
import run_stage6
from accept_stage_submission import write_state_atomic

class BuilderApprovalTests(unittest.TestCase):
    def write(self, path, doc):
        path.write_text(json.dumps(doc),encoding="utf-8")
    def test_candidate_is_not_approved(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"approval.json"
            self.write(p,{"status":"CANDIDATE_PENDING_OWNER_APPROVAL","approved_by_owner":False,
                          "builder_path":"production/runner/build_review_html.py","builder_blob_sha":"abc"})
            with self.assertRaisesRegex(ValueError,"pending explicit owner approval"):
                require_approved_builder(approval_path=p,actual_sha="abc")
    def test_exact_sha_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"approval.json"
            self.write(p,{"status":"APPROVED_MAIN","approved_by_owner":True,
                          "builder_path":"production/runner/build_review_html.py","builder_blob_sha":"old"})
            with self.assertRaisesRegex(ValueError,"exact current Builder blob SHA"):
                require_approved_builder(approval_path=p,actual_sha="new")
    def test_governance_paths_all_exist_in_current_main_commit(self):
        import subprocess
        from pathlib import Path
        root=Path(__file__).resolve().parents[2]
        missing=[]
        for path in GOVERNANCE_PATHS:
            result=subprocess.run(["git","cat-file","-e",f"HEAD:{path}"],cwd=root,
                                  capture_output=True,text=True)
            if result.returncode:
                missing.append(path)
        self.assertEqual(missing,[],f"Governance paths missing from HEAD: {missing}")

    def test_governance_snapshot_requires_every_pinned_file(self):
        context={"main_commit_sha":"commit","governance":{"commit_sha":"commit","blob_shas":{path:"sha" for path in GOVERNANCE_PATHS}}}
        result=verify_governance_snapshot(context,actual_blobs={path:"sha" for path in GOVERNANCE_PATHS})
        self.assertEqual(result["status"],"PASS")
        self.assertEqual(result["file_count"],len(GOVERNANCE_PATHS))
    def test_governance_snapshot_rejects_changed_file(self):
        pinned={path:"sha" for path in GOVERNANCE_PATHS}
        actual=dict(pinned); actual["production/MASTER_WR.md"]="changed"
        with self.assertRaisesRegex(ValueError,"No unique compatibility entry"):
            verify_governance_snapshot({"main_commit_sha":"commit","run_id":"run-1","governance":{"commit_sha":"commit","blob_shas":pinned}},actual_blobs=actual)
    def test_approved_exact_sha_passes(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"approval.json"
            self.write(p,{"status":"APPROVED_MAIN","approved_by_owner":True,
                          "builder_path":"production/runner/build_review_html.py","builder_blob_sha":"abc",
                          "approved_at":"2026-11-26T12:00:00+08:00"})
            result=require_approved_builder(approval_path=p,actual_sha="abc")
            self.assertEqual(result["status"],"APPROVED_MAIN")
            self.assertEqual(result["builder_blob_sha"],"abc")


    def test_exact_stage5_successor_is_accepted_without_changing_baseline(self):
        pinned={path:"old-"+str(i) for i,path in enumerate(GOVERNANCE_PATHS)}
        actual=dict(pinned)
        allowed=[
            "production/stages/STAGE_5_RENDER_QA.md",
            "production/runner/stage_wr_loader.py",
            "production/runner/builder_approval.py",
            "production/runner/run_stage5.py",
            "production/runner/interaction_smoke.mjs",
        ]
        changes=[]
        for path in allowed:
            actual[path]="new-"+path
            changes.append({"path":path,"from_blob_sha":pinned[path],"to_blob_sha":actual[path],"scope":"STAGE_5_ONLY","reason":"test"})
        context={"run_id":"run-1","report_date":"2026-11-30","main_commit_sha":"commit","governance":{"commit_sha":"commit","blob_shas":pinned}}
        registry={"schema_version":"1.0","status":"APPROVED","entries":[{
            "run_id":"run-1","report_date":"2026-11-30","baseline_commit_sha":"commit","scope":"STAGE_5_ONLY","changes":changes,
            "approval":{"status":"APPROVED","approved_by_owner":True,"evidence":"owner-approved exact mapping"}
        }]}
        result=evaluate_compatibility(context,actual,registry)
        self.assertEqual(result["status"],"APPROVED_COMPATIBLE_SUCCESSOR")
        self.assertEqual(set(result["approved_paths"]),set(allowed))
        self.assertEqual(context["governance"]["blob_shas"],pinned)

    def test_stage4_change_cannot_be_covered_by_stage5_compatibility(self):
        pinned={path:"old-"+str(i) for i,path in enumerate(GOVERNANCE_PATHS)}
        actual=dict(pinned)
        actual["production/stages/STAGE_4_NEWS_ANALYSIS.md"]="new-stage4"
        context={"run_id":"run-1","report_date":"2026-11-30","main_commit_sha":"commit","governance":{"commit_sha":"commit","blob_shas":pinned}}
        registry={"schema_version":"1.0","status":"APPROVED","entries":[{
            "run_id":"run-1","report_date":"2026-11-30","baseline_commit_sha":"commit","scope":"STAGE_5_ONLY","changes":[{
                "path":"production/stages/STAGE_4_NEWS_ANALYSIS.md","from_blob_sha":pinned["production/stages/STAGE_4_NEWS_ANALYSIS.md"],
                "to_blob_sha":"new-stage4","scope":"STAGE_5_ONLY"}],
            "approval":{"status":"APPROVED","approved_by_owner":True,"evidence":"test"}
        }]}
        with self.assertRaisesRegex(ValueError,"out-of-scope path"):
            evaluate_compatibility(context,actual,registry)

    def test_compatibility_requires_exact_complete_mismatch_set(self):
        pinned={path:"old-"+str(i) for i,path in enumerate(GOVERNANCE_PATHS)}
        actual=dict(pinned)
        actual["production/MASTER_WR.md"]="new-master"
        context={"run_id":"run-1","report_date":"2026-11-30","main_commit_sha":"commit","governance":{"commit_sha":"commit","blob_shas":pinned}}
        registry={"schema_version":"1.0","status":"APPROVED","entries":[{
            "run_id":"run-1","report_date":"2026-11-30","baseline_commit_sha":"commit","scope":"STAGE_5_ONLY","changes":[],
            "approval":{"status":"APPROVED","approved_by_owner":True,"evidence":"test"}
        }]}
        with self.assertRaisesRegex(ValueError,"does not exactly match"):
            evaluate_compatibility(context,actual,registry)


    def test_stage5_state_transitions_use_shared_atomic_writer(self):
        source=Path(run_stage5.__file__).read_text(encoding="utf-8")
        self.assertEqual(source.count("write_state_atomic(state_path,state)"),2)
        self.assertNotIn("state_path.write_text",source)


    def test_shared_atomic_writer_emits_parseable_json_and_real_newline(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"run-state.json"
            write_state_atomic(path,{"status":"RUNNING","stage":"STAGE_5"})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")),{"status":"RUNNING","stage":"STAGE_5"})
            self.assertTrue(path.read_bytes().endswith(b"\n"))


    def test_stage6_successor_requires_separate_stage6_scope(self):
        pinned={path:"old-"+str(i) for i,path in enumerate(GOVERNANCE_PATHS)}
        actual=dict(pinned)
        stage5_paths=[
            "production/stages/STAGE_5_RENDER_QA.md",
            "production/runner/stage_wr_loader.py",
            "production/runner/builder_approval.py",
            "production/runner/run_stage5.py",
            "production/runner/interaction_smoke.mjs",
        ]
        changes=[]
        for path in stage5_paths:
            actual[path]="new-"+path
            changes.append({"path":path,"from_blob_sha":pinned[path],"to_blob_sha":actual[path],
                            "scope":"STAGE_5_ONLY","reason":"Stage 5 test"})
        actual["production/MASTER_WR.md"]="new-master"
        changes.append({"path":"production/MASTER_WR.md","from_blob_sha":pinned["production/MASTER_WR.md"],
                        "to_blob_sha":"new-master","scope":"STAGE_5_AND_STAGE_6","reason":"Shared governance policy"})
        actual["production/runner/run_stage6.py"]="new-stage6"
        changes.append({"path":"production/runner/run_stage6.py","from_blob_sha":pinned["production/runner/run_stage6.py"],
                        "to_blob_sha":"new-stage6","scope":"STAGE_6_ONLY","reason":"Stage 6 delivery finalization"})
        context={"run_id":"run-1","report_date":"2026-11-30","main_commit_sha":"commit",
                 "governance":{"commit_sha":"commit","blob_shas":pinned}}
        registry={"schema_version":"1.0","status":"APPROVED","entries":[{
            "run_id":"run-1","report_date":"2026-11-30","baseline_commit_sha":"commit",
            "scope":"STAGE_5_AND_STAGE_6","changes":changes,
            "approval":{"status":"APPROVED","approved_by_owner":True,"evidence":"owner-approved exact Stage 5 and Stage 6 scopes"}
        }]}
        result=evaluate_compatibility(context,actual,registry)
        self.assertEqual(result["status"],"APPROVED_COMPATIBLE_SUCCESSOR")
        self.assertEqual(set(result["approved_paths"]),set(stage5_paths+["production/MASTER_WR.md","production/runner/run_stage6.py"]))

    def test_stage6_runner_hashes_receipt_bytes_and_uses_atomic_state_writer(self):
        source=Path(run_stage6.__file__).read_text(encoding="utf-8")
        self.assertIn("sha(final_receipt_path.read_bytes())",source)
        self.assertEqual(source.count("write_state_atomic(state_path,state)"),2)
        self.assertNotIn("state_path.write_text",source)
        self.assertIn("set(changed)!=expected_payload_paths",source)
        self.assertEqual(run_stage6.expected_payload_changes("h","q","d",False),{"h","q","d"})
        self.assertEqual(run_stage6.expected_payload_changes("h","q","d",True),{"q","d"})

if __name__=="__main__": unittest.main()
