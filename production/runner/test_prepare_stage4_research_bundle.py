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
            self.assertEqual(bundle["candidate_news"][0],{"id":"n1","title":"Market policy development","source":"Investing.com","date":"2026-12-17","link":"https://www.investing.com/news/example"})
            self.assertEqual(len(bundle["fed_schedule"]["events"]),1)
            self.assertEqual(bundle["earnings"]["current_week"][0]["id"],"earn-1")
            self.assertNotIn("source_observations",bundle)
            self.assertNotIn("source_verification_manifest",bundle)
            self.assertNotIn("market_snapshot_audit",bundle)
            self.assertEqual(bundle["earnings"]["cutoff"],"05:25")


    def test_full_week_scale_digest_stays_under_50kb(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); run=root/"TAC-2026-12-17-scale-1"; run.mkdir()
            context={"run_id":run.name,"report_date":"2026-12-17","trading_date":"2026-12-16","production_date":"2026-12-17"}
            markets={}
            for i in range(33):
                markets[f"Index {i}"]={"display":"10,000.00","change_display":"+0.50%","source":{
                    "verification_status":"VERIFIED","data_date":"2026-12-16","name":"Investing.com HK",
                    "url":f"https://www.investing.com/indices/index-{i}","quote_type":"CLOSE"}}
            sectors={f"ETF{i}":"100.00" for i in range(11)}
            sector_sources={k:{"verification_status":"VERIFIED","data_date":"2026-12-16","name":"Investing.com",
                "url":f"https://www.investing.com/etfs/{k}","change_display":"+0.5%"} for k in sectors}
            data={"report_date":"2026-12-17","trading_date":"2026-12-16","global_markets":markets,"sectors":sectors,
                  "sector_sources":sector_sources,"bonds":{},"fx":{},"energy":{},"metals":{},"risk":{},
                  "fedwatch":{"status":"VERIFIED","target_meeting":"2027-01","current_target_range":"4.00%-4.25%",
                              "probabilities":{"hold":0.1,"hike":0.8,"cut":0.1},"updated_at_tw":"2026-12-17 05:00"}}
            calendar=[{"id":f"cal{i}","date":"2026-12-17T21:30:00+08:00","event_date":"2026-12-17T21:30:00+08:00",
                "region":"美國聯準會" if i<9 else "美國","name":("Fed Chair media interview " if i<9 else "US macro event ")+str(i),
                "stars":4,"time_known":True,"status":"upcoming","previous":"Previous value"*5,"forecast":"Forecast value"*5,
                "actual":"Actual value"*5,"impact":"Impact details "*10,"source_name":"Reuters / official source",
                "source_url":f"https://www.reuters.com/markets/event-{i}"} for i in range(41)]
            earnings=[{"id":f"earn{i}","date":"2026-12-17","event_date":"2026-12-17","company":f"Company {i}",
                "ticker":f"T{i}","industry":"Technology","stars":4,"session":"after_market","time_type":"session_only",
                "time_known":True,"status":"upcoming","reporting_period":"Q4 FY2026","eps_actual_display":"US$1.20",
                "eps_estimate_display":"US$1.10","eps_comparison_status":"pending","eps_comparison_reason":"pending",
                "revenue_actual_display":"US$2.0B","revenue_estimate_display":"US$1.9B","revenue_comparison_status":"pending",
                "revenue_comparison_reason":"pending","source_name":"Company Investor Relations"} for i in range(13)]
            news=[{"id":f"news{i}","title":"Market news headline "*8,"source":"Reuters","published_at":"2026-12-17",
                "url":f"https://www.reuters.com/markets/news-{i}"} for i in range(15)]
            for name,doc in {"run-context.json":context,"report-data.json":dict(data,focus_news=news[:5],headlines=news[5:]),
                "calendar.json":{"events":calendar},"last-week-calendar.json":{"events":[]},
                "earnings.json":{"events":earnings},"last-week-earnings.json":{"events":[]}}.items():
                (run/name).write_text(json.dumps(doc,ensure_ascii=False),encoding="utf-8")
            bundle=build_bundle(run,root)
            size=len(json.dumps(bundle,ensure_ascii=False,separators=(",",":")).encode("utf-8"))
            self.assertEqual(bundle["frozen_market_summary"]["row_count"],44)
            self.assertEqual(len(bundle["calendar"]["current_week"]),41)
            self.assertEqual(len(bundle["earnings"]["current_week"]),13)
            self.assertEqual(len(bundle["candidate_news"]),25)
            self.assertEqual(len(bundle["fed_schedule"]["events"]),9)
            self.assertLessEqual(size+1,50000)



    def test_20261217_real_run_digest_size(self):
        repo_root=Path(__file__).resolve().parents[2]
        run=repo_root/"production/runs/TAC-2026-12-17-49904974589"
        if not run.is_dir():
            self.skipTest("12/17 frozen reference Run is not present in this checkout")
        bundle=build_bundle(run,repo_root)
        size=len(json.dumps(bundle,ensure_ascii=False,separators=(",",":")).encode("utf-8"))
        print(f"STAGE4_20261217_REAL_RUN_DIGEST_BYTES={size}")
        self.assertLessEqual(size,50000)
        self.assertEqual(len(bundle["candidate_news"]),25)
        self.assertEqual(bundle["run_binding"]["report_date"],"2026-12-17")


if __name__=="__main__": unittest.main(verbosity=2)
