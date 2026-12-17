import copy, unittest
from stage4_absence import apply_stage4_absence_payload

CONTEXT={"run_id":"TAC-2026-12-18-TEST","report_date":"2026-12-18","trading_date":"2026-12-17"}
RECEIPT={"status":"SKIPPED_DEADLINE","error_code":"DELIVERY_DEADLINE_EXCEEDED_STAGE4_ABSENT",
 "absence_reason":"Stage 4 editorial handoff was not submitted by the 06:45 Asia/Taipei deadline.",
 "declared_at_taipei":"2026-12-18T06:45:00+08:00",**CONTEXT}

class Stage4AbsencePayloadTests(unittest.TestCase):
    def test_populates_explicit_absence_without_any_analysis_or_news(self):
        fixture={"summary_title":"stale title","summary_points":[{"label":"old","text":"old"}],
                 "market_analysis":{"macro":{"paragraphs":["old text"],"sources":[{"url":"https://old.example"}]}},
                 "focus_news":[{"title":"old"}],"headlines":[{"title":"old"}]}
        result=apply_stage4_absence_payload(fixture,RECEIPT,CONTEXT)
        self.assertEqual(result["status"],"APPLIED")
        self.assertEqual(fixture["summary_title"],"本日分析缺席｜僅行情與行事曆")
        self.assertIn("DELIVERY_DEADLINE_EXCEEDED_STAGE4_ABSENT",fixture["summary_points"][0]["text"])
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
            apply_stage4_absence_payload({},{"status":"FAILED",**RECEIPT},CONTEXT)

    def test_does_not_mutate_receipt_or_context(self):
        receipt=copy.deepcopy(RECEIPT); context=copy.deepcopy(CONTEXT)
        apply_stage4_absence_payload({},receipt,context)
        self.assertEqual(receipt,RECEIPT); self.assertEqual(context,CONTEXT)

if __name__=="__main__": unittest.main()
