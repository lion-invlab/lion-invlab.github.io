import unittest, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'production' / 'runner'))
from stage4_stage5_contract import normalize_builder_input, validate_handoff, UNKNOWN_TZ_SENTINEL

def fixture():
    news={"title":"T","summary":"S","source":"Publisher","url":"https://example.com/a",
          "published_at":"2026-12-01 01:00","source_timezone":"未標示",
          "checked_at":"2026-12-01T05:00:00+08:00"}
    src={"source":"Publisher","url":"https://example.com/source","published_at":"2026-12-01 01:00","label":"Publisher","status":"REFERENCE"}
    return {
      "run_id":"TAC-2026-12-01-123","report_date":"2026-12-01","trading_date":"2026-11-30",
      "market_snapshot_sha256":"a"*64,"research_bundle_sha256":"b"*64,
      "summary_points":[{"text":"one"},{"text":"two"},{"text":"three"}],
      "focus_news":[dict(news) for _ in range(5)],"headlines":[dict(news) for _ in range(10)],
      "sentiment":"A substantive market sentiment interpretation distinct from the summary.",
      "market_analysis":{k:{"paragraphs":["analysis"],"sources":[dict(src)]} for k in
        ("political","policy_industry","macro","markets","strategy")},
      "political_scan":{"checked_at":"2026-12-01T05:00:00+08:00",
        "domains_checked":["us_policy","us_china","geopolitics","trade_sanctions","major_economies","energy_resources"],
        "findings":[],"no_material_change_note":"No material change found."},
      "observation":"Watch the next data point.",
      "news_window_taipei":"2026-11-30 12:00","news_cutoff_taipei":"2026-12-01 05:25"
    }

class HandoffContractTests(unittest.TestCase):
    def test_unknown_timezone_is_explicit_and_not_assumed_taipei(self):
        original=fixture()
        normalized=normalize_builder_input(original)
        self.assertEqual(normalized["focus_news"][0]["published_at_tw"],UNKNOWN_TZ_SENTINEL)
        self.assertNotIn("published_at_tw",original["focus_news"][0])

    def test_valid_contract_passes(self):
        d=normalize_builder_input(fixture())
        self.assertEqual(validate_handoff(d),[])

    def test_missing_required_news_field_fails_with_json_path(self):
        d=normalize_builder_input(fixture())
        del d["focus_news"][0]["url"]
        errors=validate_handoff(d)
        self.assertTrue(any("focus_news[0].url" in x for x in errors))

    def test_bad_cutoff_and_hash_fail(self):
        d=normalize_builder_input(fixture())
        d["news_cutoff_taipei"]="2026-12-01T05:25:00+08:00"
        d["market_snapshot_sha256"]="bad"
        errors=validate_handoff(d)
        self.assertTrue(any("news_cutoff_taipei" in x for x in errors))
        self.assertTrue(any("market_snapshot_sha256" in x for x in errors))

if __name__=="__main__":
    unittest.main()
