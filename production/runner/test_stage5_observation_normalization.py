#!/usr/bin/env python3
"""Regression tests for Stage 5 observation payload normalization."""
import unittest

from run_stage5 import normalize_builder_observation


class BuilderObservationNormalizationTests(unittest.TestCase):
    def test_stage4_title_items_object_becomes_builder_heading_text_points(self):
        source={"title":"盤面觀察重點","items":["第一項","第二項","第三項","第四項"]}
        original={"title":source["title"],"items":list(source["items"])}
        normalized,receipt=normalize_builder_observation(source)
        self.assertEqual(normalized,{"heading":"盤面觀察重點","text":"第一項；第二項；第三項；第四項","points":[]})
        self.assertEqual(receipt["status"],"APPLIED")
        self.assertEqual(receipt["source_format"],"TITLE_ITEMS_OBJECT")
        self.assertEqual(receipt["source_item_count"],4)
        self.assertEqual(source,original)

    def test_three_points_are_preserved_in_text_when_weekday_mother_has_five_slots(self):
        source={"heading":"盤面觀察重點","text":"資金偏向防禦。","points":[
            {"label":"資金方向","text":"醫療、公用事業領先。"},
            {"label":"政策風險","text":"升息預期仍高。"},
            {"label":"確認事件","text":"等待非農與FOMC。"},
        ]}
        normalized,receipt=normalize_builder_observation(source,expected_point_count=5)
        self.assertEqual(normalized["points"],[])
        self.assertIn("資金方向：醫療、公用事業領先。",normalized["text"])
        self.assertIn("政策風險：升息預期仍高。",normalized["text"])
        self.assertIn("確認事件：等待非農與FOMC。",normalized["text"])
        self.assertEqual(receipt["status"],"NORMALIZED_TO_TEXT_ONLY_FOR_MOTHER_SLOT_COUNT")
        self.assertEqual(receipt["source_point_count"],3)
        self.assertEqual(receipt["mother_point_slot_count"],5)
        self.assertEqual(len(source["points"]),3)

    def test_matching_point_count_keeps_structured_points(self):
        source={"heading":"盤面觀察重點","text":"總覽","points":[
            {"label":str(i),"text":f"內容{i}"} for i in range(5)
        ]}
        normalized,receipt=normalize_builder_observation(source,expected_point_count=5)
        self.assertIs(normalized,source)
        self.assertEqual(len(normalized["points"]),5)
        self.assertEqual(receipt["status"],"NOT_REQUIRED")

    def test_legacy_list_remains_supported(self):
        normalized,receipt=normalize_builder_observation(["甲","乙"])
        self.assertEqual(normalized["text"],"甲；乙")
        self.assertEqual(normalized["points"],[])
        self.assertEqual(receipt["source_format"],"LEGACY_LIST")

    def test_builder_native_observation_is_preserved(self):
        source={"heading":"盤面觀察重點","text":"既有觀察文字","points":[]}
        normalized,receipt=normalize_builder_observation(source)
        self.assertIs(normalized,source)
        self.assertEqual(receipt["status"],"NOT_REQUIRED")

    def test_empty_items_fail_closed(self):
        with self.assertRaisesRegex(ValueError,"empty market observation"):
            normalize_builder_observation({"title":"盤面觀察重點","items":[]})


if __name__=="__main__":
    unittest.main(verbosity=2)
