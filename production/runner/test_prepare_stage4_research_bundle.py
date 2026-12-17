import json, tempfile, unittest
from pathlib import Path
from prepare_stage4_research_bundle import build_bundle

class Stage4ResearchDigestTests(unittest.TestCase):
    def test_digest_is_compact_and_contains_only_required_research_groups(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); run=root/"TAC-2026-12-17-test-1"; run.mkdir()
            context={"run_id":run.name,"report_date":"2026-12-17","trading_date":"2026-12-16","production_date":"2026-12-17"}
            data={"report_date":"2026-12-17","trading_date":"2026-12-16",
                  "global_markets":{"S&P 500":{"display":"100","change_display":"+1.0%","source":{"verification_status":"VERIFIED","data_date":"2026-12-16","name":"Investing.com","url":"https://www.investing.com/indices/us-spx-500"}}},
                  "sectors":{},"sector_sources":{},"bonds":{},"fx":{},"energy":{},"metals":{},"risk":{},
                  "fedwatch":{"status":"VERIFIED","target_meeting":"2027-01","current_target_range":"4.00-4.25%","probabilities":{"hold":10,"hike":90},"updated_at_tw":"2026-12-17 05:00"}}
            for name,doc in {
                "run-context.json":context,"report-data.json":data,
                "calendar.json":{"events":[{"id":"fed-1","date":"2026-12-17","name":"Fed Chair media interview","region":"美國聯準會","impact":"公開媒體訪談","source_url":"https://www.federalreserve.gov/"}]},
                "last-week-calendar.json":{"events":[]},
                "earnings.json":{"events":[{"id":"earn-1","date":"2026-12-17","company":"ABC","ticker":"ABC","status":"released","eps_actual_display":"US$1.20","eps_estimate_display":"US$1.00","revenue_actual_display":"US$2B","revenue_estimate_display":"US$1.9B","judgment":"Beat"}]},
                "last-week-earnings.json":{"events":[]}
            }.items(): (run/name).write_text(json.dumps(doc,ensure_ascii=False),encoding="utf-8")
            (run/"stage4-news-candidates.json").write_text(json.dumps({"items":[
                {"id":"n1","title":"Market policy development","source":"Investing.com","date":"2026-12-17","link":"https://www.investing.com/news/example"}
            ]}),encoding="utf-8")
            bundle=build_bundle(run,root)
            raw=json.dumps(bundle,ensure_ascii=False,separators=(",",":")).encode("utf-8")
            self.assertLessEqual(len(raw),50000)
            self.assertEqual(bundle["bundle_type"],"TAC_STAGE4_RESEARCH_DIGEST")
            self.assertEqual(bundle["frozen_market_summary"]["row_count"],1)
            self.assertEqual(bundle["candidate_news"],[{"id":"n1","title":"Market policy development","source":"Investing.com","date":"2026-12-17","link":"https://www.investing.com/news/example"}])
            self.assertEqual(len(bundle["fed_schedule"]["events"]),1)
            self.assertEqual(bundle["earnings"]["current_week"][0]["id"],"earn-1")
            self.assertNotIn("source_observations",bundle)
            self.assertNotIn("source_verification_manifest",bundle)
            self.assertNotIn("market_snapshot_audit",bundle)
            self.assertEqual(bundle["earnings"]["cutoff"],"05:25")

if __name__=="__main__": unittest.main(verbosity=2)
