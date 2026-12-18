import json
import unittest
from pathlib import Path
from run_stage4 import validate_editorial_min, assemble_editorial_min

class Stage4EditorialMinRepairTests(unittest.TestCase):
    def setUp(self):
        self.bundle={"candidate_news":[
            {"id":"n1","title":"T1","source":"Cnyes","date":"2026-12-17","link":"https://www.cnyes.com/news/1"},
            {"id":"n2","title":"T2","source":"Investing.com","date":"2026-12-17","link":"https://www.investing.com/news/2"},
            {"id":"n3","title":"T3","source":"Reuters","date":"2026-12-17","link":"https://www.reuters.com/world/3"},
            {"id":"n4","title":"T4","source":"AP","date":"2026-12-17","link":"https://apnews.com/article/4"},
            {"id":"n5","title":"T5","source":"Reuters","date":"2026-12-17","link":"https://www.reuters.com/markets/5"},
            {"id":"n6","title":"T6","source":"Reuters","date":"2026-12-17","link":"https://www.reuters.com/markets/6"},
            {"id":"n7","title":"T7","source":"Reuters","date":"2026-12-17","link":"https://www.reuters.com/markets/7"},
            {"id":"n8","title":"T8","source":"Reuters","date":"2026-12-17","link":"https://www.reuters.com/markets/8"},
            {"id":"n9","title":"T9","source":"Reuters","date":"2026-12-17","link":"https://www.reuters.com/markets/9"},
            {"id":"n10","title":"T10","source":"Reuters","date":"2026-12-17","link":"https://www.reuters.com/markets/10"},
            {"id":"n11","title":"T11","source":"Reuters","date":"2026-12-17","link":"https://www.reuters.com/markets/11"},
            {"id":"n12","title":"T12","source":"Reuters","date":"2026-12-17","link":"https://www.reuters.com/markets/12"},
            {"id":"n13","title":"T13","source":"Reuters","date":"2026-12-17","link":"https://www.reuters.com/markets/13"},
            {"id":"n14","title":"T14","source":"Reuters","date":"2026-12-17","link":"https://www.reuters.com/markets/14"},
            {"id":"n15","title":"T15","source":"Reuters","date":"2026-12-17","link":"https://www.reuters.com/markets/15"},
            {"id":"bad-domain","title":"Bad","source":"Unknown","date":"2026-12-17","link":"https://example.com/news"},
            {"id":"n16","title":"Duplicate T1","source":"Reuters","date":"2026-12-17","link":"https://www.cnyes.com/news/1"}
        ],"earnings":{"current_week":[{"id":"e1"}],"previous_week":[]}}
        self.valid={"summary":"  昨日市場窄幅反彈，主因為科技股回補；基調審慎，等待市場廣度確認。  ",
          "quick_read":[" 一句一 ","一句二","一句三","一句四","一句五"],
          "key_points":[{"event":f"事件{i}","inference":f"推論{i}","response":f"應對{i}"} for i in range(5)],
          "news_selection":{"focus_news":["n1","n2","n3","n4","n5"],"headlines":["n6","n7","n8","n9","n10","n11","n12","n13","n14","n15"]},
          "earnings_judgment":[{"id":"e1","judgment":"實際值待確認"}]}
    def test_three_round_fixture_reproduces_1217_four_rejection_classes(self):
        round1=dict(self.valid)
        round1["political_scan"]={"findings":[{"source_url":"model supplied binding"}]}
        round1["key_points"]=round1["key_points"][:4]
        round1["summary_title"]="模型自填鎖定標題"
        round1["news_selection"]={"focus_news":["n1","bad-domain","n3","n4","n5"],"headlines":["n6","n7","n8","n9","n10","n11","n12","n13","n14","n15"]}
        _,errors1=validate_editorial_min(round1,self.bundle)
        ids={x["item_id"] for x in errors1}
        self.assertIn("political_scan",ids)
        self.assertIn("core_observation",ids)
        self.assertIn("summary_title",ids)
        self.assertIn("bad-domain",ids)
        round2=dict(self.valid)
        round2["news_selection"]={"focus_news":["n1","bad-domain","n3","n4","n5"],"headlines":["n6","n7","n8","n9","n10","n11","n12","n13","n14","n15"]}
        _,errors2=validate_editorial_min(round2,self.bundle)
        self.assertEqual({x["item_id"] for x in errors2},{"bad-domain"})
        round3,errors3=validate_editorial_min(self.valid,self.bundle)
        self.assertEqual(errors3,[])
        self.assertEqual(round3["summary"],"昨日市場窄幅反彈，主因為科技股回補；基調審慎，等待市場廣度確認。")
        self.assertEqual(round3["quick_read"][0],"一句一")
        self.assertEqual(len(round3["key_points"]),5)

    def test_same_underlying_event_cannot_be_selected_twice(self):
        payload=dict(self.valid)
        payload["news_selection"]={"focus_news":["n1","n2","n3","n4","n5"],
            "headlines":["n16","n6","n7","n8","n9","n10","n11","n12","n13","n14"]}
        _,errors=validate_editorial_min(payload,self.bundle)
        self.assertTrue(any("duplicate underlying event" in " ".join(e["errors"]) for e in errors))


    def test_program_assembles_locked_titles_dates_links_and_point_labels(self):
        bundle=dict(self.bundle)
        bundle["news_window"]={"start_taipei":"2026-12-16 12:00","cutoff_taipei":"2026-12-17 05:25"}
        bundle["earnings"]={"current_week":[{"id":"e1"}],"previous_week":[],"cutoff_taipei":"2026-12-17 05:25"}
        normalized,errors=validate_editorial_min(self.valid,bundle)
        self.assertEqual(errors,[])
        assembled=assemble_editorial_min(normalized,bundle,{"sentiment":"審慎"})
        self.assertEqual(assembled["summary_title"],"昨日盤勢定性與應對")
        self.assertEqual(assembled["focus_news"][0]["title"],"T1")
        self.assertEqual(assembled["focus_news"][0]["published_at"],"2026-12-17")
        self.assertEqual(assembled["focus_news"][0]["url"],"https://www.cnyes.com/news/1")
        self.assertEqual(assembled["focus_news"][0]["checked_at"],"2026-12-17 05:25")
        self.assertEqual(assembled["summary_points"][0]["label"],"速讀1")
        self.assertEqual(assembled["core_observation"]["points"][0]["label"],"事件0")
        self.assertEqual(assembled["observation"]["points"][0]["label"],"觀察1")

    def test_editorial_min_schema_locks_every_object_and_exact_news_counts(self):
        schema_path=Path(__file__).resolve().parents[1]/"input"/"stage4-editorial-min.schema.json"
        schema=json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertFalse(schema["additionalProperties"])
        self.assertFalse(schema["properties"]["key_points"]["items"]["additionalProperties"])
        self.assertFalse(schema["properties"]["news_selection"]["additionalProperties"])
        self.assertFalse(schema["properties"]["earnings_judgment"]["items"]["additionalProperties"])
        focus=schema["properties"]["news_selection"]["properties"]["focus_news"]
        headlines=schema["properties"]["news_selection"]["properties"]["headlines"]
        self.assertEqual((focus["minItems"],focus["maxItems"]),(5,5))
        self.assertEqual((headlines["minItems"],headlines["maxItems"]),(10,10))

    def test_unknown_candidate_id_is_item_level_fact_error(self):
        payload=dict(self.valid)
        payload["news_selection"]={"focus_news":["missing-id","n2","n3","n4","n5"],"headlines":["n6","n7","n8","n9","n10","n11","n12","n13","n14","n15"]}
        _,errors=validate_editorial_min(payload,self.bundle)
        self.assertEqual([e["item_id"] for e in errors],["missing-id"])
    def test_strict_nested_additional_properties_and_format_normalization(self):
        payload=dict(self.valid)
        payload["key_points"]=[dict(x,legacy_enum="x") if i==0 else x for i,x in enumerate(payload["key_points"])]
        _,errors=validate_editorial_min(payload,self.bundle)
        self.assertTrue(any(e["item_id"]=="key_points[0]" for e in errors))

if __name__=="__main__": unittest.main(verbosity=2)
