#!/usr/bin/env python3
import unittest
from run_stage5 import validate_stage4_handoff
from run_stage6 import validate_stage5_handoff, allowed_paths, PROTECTED

CONTEXT={"run_id":"TAC-2026-11-26-45937649928","report_date":"2026-11-26","trading_date":"2026-11-25"}

def stage4():
    return {"status":"PASS","run_id":CONTEXT["run_id"],"report_date":CONTEXT["report_date"],
            "trading_date":CONTEXT["trading_date"],"market_snapshot_unchanged":True,
            "market_snapshot_sha256_before":"a"*64,"market_snapshot_sha256_after":"a"*64,
            "editorial_run_binding":{"run_id":CONTEXT["run_id"],"market_snapshot_sha256":"a"*64,
                                     "research_bundle_sha256":"b"*64},
            "research_bundle":{"sha256":"b"*64}}

def editorial():
    return {"run_id":CONTEXT["run_id"],"report_date":CONTEXT["report_date"],
            "trading_date":CONTEXT["trading_date"],"market_snapshot_sha256":"a"*64,
            "research_bundle_sha256":"b"*64}

def stage5():
    return {"status":"PASS","run_id":CONTEXT["run_id"],"report_date":CONTEXT["report_date"],
            "trading_date":CONTEXT["trading_date"],"html_sha256":"c"*64,"qa_sidecar_sha256":"d"*64,
            "render_manifest_sha256":"e"*64,"builder_blob_sha":"f"*40,
            "stage4_receipt_sha256":"1"*64,"research_bundle_sha256":"b"*64,
            "market_snapshot_sha256":"a"*64}

class Stage56HandoffTests(unittest.TestCase):
    def test_stage5_accepts_exact_stage4_run_dates_and_snapshot(self):
        result=validate_stage4_handoff(stage4(),{"market_snapshot_sha256":"a"*64},CONTEXT,editorial(),"b"*64)
        self.assertEqual(result["research_bundle_sha256"],"b"*64)

    def test_stage5_rejects_wrong_trading_date(self):
        doc=stage4();doc["trading_date"]="2026-11-24"
        with self.assertRaisesRegex(ValueError,"identity mismatch"):
            validate_stage4_handoff(doc,{"market_snapshot_sha256":"a"*64},CONTEXT,editorial(),"b"*64)

    def test_stage5_rejects_changed_market_snapshot(self):
        with self.assertRaisesRegex(ValueError,"Stage 2 frozen snapshot"):
            validate_stage4_handoff(stage4(),{"market_snapshot_sha256":"0"*64},CONTEXT,editorial(),"b"*64)

    def test_stage6_rerun_uses_separate_preview_triplet(self):
        rerun_context={**CONTEXT,"supersedes_run_id":"TAC-2026-11-27-45937649928-1"}
        self.assertEqual(allowed_paths("2026-11-27",rerun_context),[
            "preview/main/2026-11-27-shadow-rerun-45937649928-review.html",
            "preview/main/2026-11-27-shadow-rerun-45937649928-review.qa.json",
            "preview/main/2026-11-27-shadow-rerun-45937649928-review.delivery.json",
        ])

    def test_stage6_normal_run_keeps_standard_preview_triplet(self):
        self.assertEqual(allowed_paths("2026-11-27",CONTEXT),[
            "preview/main/2026-11-27-shadow-45937649928-review.html",
            "preview/main/2026-11-27-shadow-45937649928-review.qa.json",
            "preview/main/2026-11-27-shadow-45937649928-review.delivery.json",
        ])

    def test_stage6_accepts_exact_stage5_and_stage4_evidence(self):
        s5=stage5()
        qa={"status":"PASS","run_id":CONTEXT["run_id"],"report_date":CONTEXT["report_date"],"trading_date":CONTEXT["trading_date"]}
        render={"run_id":CONTEXT["run_id"],"report_date":CONTEXT["report_date"],"trading_date":CONTEXT["trading_date"],
                "output":{"sha256":"c"*64},"builder_blob_sha":"f"*40}
        s4=stage4()
        validate_stage5_handoff(s5,qa,render,CONTEXT,"c"*64,"e"*64,s4,"1"*64)

    def test_stage6_accepts_delivered_with_notes_stage5(self):
        s5=stage5()
        s5["status"]="DELIVERED_WITH_NOTES"
        qa={"status":"DELIVERED_WITH_NOTES","run_id":CONTEXT["run_id"],"report_date":CONTEXT["report_date"],"trading_date":CONTEXT["trading_date"]}
        render={"run_id":CONTEXT["run_id"],"report_date":CONTEXT["report_date"],"trading_date":CONTEXT["trading_date"],
                "output":{"sha256":"c"*64},"builder_blob_sha":"f"*40}
        validate_stage5_handoff(s5,qa,render,CONTEXT,"c"*64,"e"*64,stage4(),"1"*64)

    def test_stage6_rejects_cross_run_qa(self):
        s5=stage5()
        qa={"status":"PASS","run_id":"OTHER-RUN","report_date":CONTEXT["report_date"],"trading_date":CONTEXT["trading_date"]}
        render={"run_id":CONTEXT["run_id"],"report_date":CONTEXT["report_date"],"trading_date":CONTEXT["trading_date"],
                "output":{"sha256":"c"*64},"builder_blob_sha":"f"*40}
        with self.assertRaisesRegex(ValueError,"QA sidecar"):
            validate_stage5_handoff(s5,qa,render,CONTEXT,"c"*64,"e"*64,stage4(),"1"*64)

    def test_stage6_rejects_render_builder_sha_mismatch(self):
        s5=stage5()
        qa={"status":"PASS","run_id":CONTEXT["run_id"],"report_date":CONTEXT["report_date"],"trading_date":CONTEXT["trading_date"]}
        render={"run_id":CONTEXT["run_id"],"report_date":CONTEXT["report_date"],"trading_date":CONTEXT["trading_date"],
                "output":{"sha256":"c"*64},"builder_blob_sha":"0"*40}
        with self.assertRaisesRegex(ValueError,"render manifest"):
            validate_stage5_handoff(s5,qa,render,CONTEXT,"c"*64,"e"*64,stage4(),"1"*64)

    def test_stage6_accepts_exact_stage4_deadline_absence_and_only_creates_preview(self):
        stage4_absence={
            "status":"SKIPPED_DEADLINE","run_id":CONTEXT["run_id"],
            "report_date":CONTEXT["report_date"],"trading_date":CONTEXT["trading_date"],
            "error_code":"DELIVERY_DEADLINE_EXCEEDED_STAGE4_ABSENT",
            "absence_reason":"Stage 4 editorial handoff was not submitted by the 06:45 Asia/Taipei deadline.",
            "market_data_source":"Same-Run Stage 2 frozen market snapshot",
            "calendar_source":"Same-Run Stage 3 calendar receipt"
        }
        s5={
            "status":"DELIVERED_WITH_NOTES","run_id":CONTEXT["run_id"],
            "report_date":CONTEXT["report_date"],"trading_date":CONTEXT["trading_date"],
            "html_sha256":"c"*64,"render_manifest_sha256":"e"*64,"builder_blob_sha":"f"*40,
            "stage4_receipt_sha256":"1"*64,"research_bundle_sha256":None,
            "market_snapshot_sha256":"a"*64,"editorial_content_status":"ABSENT_DEADLINE"
        }
        qa={"status":"DELIVERED_WITH_NOTES","run_id":CONTEXT["run_id"],
            "report_date":CONTEXT["report_date"],"trading_date":CONTEXT["trading_date"]}
        render={"run_id":CONTEXT["run_id"],"report_date":CONTEXT["report_date"],
                "trading_date":CONTEXT["trading_date"],"output":{"sha256":"c"*64},
                "builder_blob_sha":"f"*40}
        validate_stage5_handoff(s5,qa,render,CONTEXT,"c"*64,"e"*64,stage4_absence,"1"*64)
        paths=allowed_paths(CONTEXT["report_date"],CONTEXT)
        self.assertEqual(paths,[
            f"preview/main/{CONTEXT['report_date']}-shadow-45937649928-review.html",
            f"preview/main/{CONTEXT['report_date']}-shadow-45937649928-review.qa.json",
            f"preview/main/{CONTEXT['report_date']}-shadow-45937649928-review.delivery.json",
        ])
        self.assertTrue(all(path.startswith("preview/main/") for path in paths))
        self.assertNotIn("index.html",paths)
        self.assertIn("index.html",PROTECTED)

    def test_stage6_rejects_stage4_absence_without_exact_deadline_error_code(self):
        stage4_absence={
            "status":"SKIPPED_DEADLINE","run_id":CONTEXT["run_id"],
            "report_date":CONTEXT["report_date"],"trading_date":CONTEXT["trading_date"],
            "error_code":"STAGE4_WORKER_FAILED","absence_reason":"missing",
            "market_data_source":"Same-Run Stage 2 frozen market snapshot",
            "calendar_source":"Same-Run Stage 3 calendar receipt"
        }
        s5={
            "status":"DELIVERED_WITH_NOTES","run_id":CONTEXT["run_id"],
            "report_date":CONTEXT["report_date"],"trading_date":CONTEXT["trading_date"],
            "html_sha256":"c"*64,"render_manifest_sha256":"e"*64,"builder_blob_sha":"f"*40,
            "stage4_receipt_sha256":"1"*64,"research_bundle_sha256":None,
            "market_snapshot_sha256":"a"*64,"editorial_content_status":"ABSENT_DEADLINE"
        }
        qa={"status":"DELIVERED_WITH_NOTES","run_id":CONTEXT["run_id"],
            "report_date":CONTEXT["report_date"],"trading_date":CONTEXT["trading_date"]}
        render={"run_id":CONTEXT["run_id"],"report_date":CONTEXT["report_date"],
                "trading_date":CONTEXT["trading_date"],"output":{"sha256":"c"*64},
                "builder_blob_sha":"f"*40}
        with self.assertRaisesRegex(ValueError,"exact Stage 4 deadline receipt"):
            validate_stage5_handoff(s5,qa,render,CONTEXT,"c"*64,"e"*64,stage4_absence,"1"*64)

if __name__=="__main__":unittest.main()
