from __future__ import annotations
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import stage_wr_loader

class StageWRLoaderTests(unittest.TestCase):
    def test_all_stages_load_the_single_authoritative_work_rule(self):
        self.assertEqual(set(stage_wr_loader.STAGE_WR_PATHS), {
            "STAGE_1", "STAGE_2", "STAGE_3", "STAGE_4", "STAGE_5", "STAGE_6"
        })
        self.assertEqual(set(stage_wr_loader.STAGE_WR_PATHS.values()), {
            "production/WORK_RULE.md"
        })
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.rel=stage_wr_loader.STAGE_WR_PATHS["STAGE_3"]
        target=self.root/self.rel
        target.parent.mkdir(parents=True)
        target.write_text("# Stage 3 rules\nRead calendar only.\n",encoding="utf-8")
        self.raw=target.read_bytes()
        self.root_patch=patch.object(stage_wr_loader,"ROOT",self.root)
        self.root_patch.start()

    def tearDown(self):
        self.root_patch.stop()
        self.tmp.cleanup()

    def test_stage1_to_4_read_full_wr_without_git_or_sha_pin(self):
        with patch.object(stage_wr_loader,"_git_blob",side_effect=AssertionError("must not call git")):
            result=stage_wr_loader.load_stage_wr("STAGE_3",{"governance":{}})
        self.assertEqual(result["status"],"PASS")
        self.assertTrue(result["wr_loaded"])
        self.assertEqual(result["wr_bytes_read"],len(self.raw))
        self.assertTrue(result["rules_text_loaded"])
        self.assertNotIn("wr_git_blob_sha",result)
        self.assertNotIn("wr_sha256",result)

    def test_executor_receives_complete_wr_text_when_requested(self):
        with patch.object(stage_wr_loader,"_git_blob",side_effect=AssertionError("must not call git")):
            result=stage_wr_loader.load_stage_wr("STAGE_3",include_rules_text=True)
        self.assertEqual(result["rules_text"],self.raw.decode("utf-8"))
        self.assertEqual(result["wr_bytes_read"],len(self.raw))
        self.assertNotIn("wr_sha256",result)

    def test_default_metadata_does_not_claim_execution_compliance(self):
        result=stage_wr_loader.load_stage_wr("STAGE_3")
        self.assertNotIn("rules_text",result)
        self.assertNotIn("rules_compliant",result)

    def test_missing_wr_blocks_work(self):
        (self.root/self.rel).unlink()
        with self.assertRaises(SystemExit):
            stage_wr_loader.load_stage_wr("STAGE_3")

    def test_empty_wr_blocks_work(self):
        (self.root/self.rel).write_bytes(b"")
        with self.assertRaises(SystemExit):
            stage_wr_loader.load_stage_wr("STAGE_3")


    def test_stage5_and_stage6_keep_governance_pin(self):
        path=stage_wr_loader.STAGE_WR_PATHS["STAGE_5"]
        target=self.root/path
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text("# Stage 5 QA\n",encoding="utf-8")
        blob="a"*40
        context={"main_commit_sha":"commit","governance":{"commit_sha":"commit","blob_shas":{path:blob}}}
        with patch.object(stage_wr_loader,"_git_blob",side_effect=[blob,blob]), \
             patch.object(stage_wr_loader,"verify_governance_compatibility",return_value={"status":"BASELINE_MATCH","approved_paths":[]}):
            result=stage_wr_loader.load_stage_wr("STAGE_5",context)
        self.assertEqual(result["status"],"PASS")
        self.assertEqual(result["stage1_pinned_git_blob_sha"],blob)

    def test_unknown_stage_blocks(self):
        with self.assertRaises(ValueError):
            stage_wr_loader.load_stage_wr("STAGE_7")

if __name__=="__main__": unittest.main()
