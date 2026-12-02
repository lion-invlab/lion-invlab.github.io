#!/usr/bin/env python3
"""Regression tests for Stage 4 to Stage 5 core-observation field compatibility."""
import unittest

from run_stage5 import normalize_core_observation_records, normalize_core_observation_for_builder


class CoreObservationAdapterTests(unittest.TestCase):
    def setUp(self):
        self.records = [
            {"title":"AI 獲利支持","signal":"營收與 EPS 上修。",
             "confirm_condition":"後續指引持續改善。","invalidation_condition":"訂單下修。"},
            {"title":"利率壓力","signal":"短端殖利率上升。",
             "confirm":"就業與通膨續強。","invalidation":"數據轉弱。"},
        ]

    def test_accepts_both_stage4_and_builder_field_names_without_rewriting_text(self):
        result=normalize_core_observation_records(self.records)
        self.assertEqual(result["heading"],"今日核心觀察")
        self.assertEqual(len(result["points"]),2)
        self.assertEqual(result["points"][0]["text"],
                         "訊號：營收與 EPS 上修。；確認條件：後續指引持續改善。；失效條件：訂單下修。")
        self.assertEqual(result["points"][1]["text"],
                         "訊號：短端殖利率上升。；確認條件：就業與通膨續強。；失效條件：數據轉弱。")

    def test_stage4_native_object_maps_four_signal_records_to_weekday_builder_contract(self):
        source={"heading":"今日核心觀察","text":"科技估值與防禦輪動並存。","points":[
            {"title":f"主題{i}","label":f"主題{i}","signal":f"訊號{i}","confirm":f"確認{i}","invalidation":f"失效{i}"}
            for i in range(4)
        ]}
        original=[dict(item) for item in source["points"]]
        normalized,receipt=normalize_core_observation_for_builder(source,"weekdays")
        self.assertEqual(normalized["heading"],source["heading"])
        self.assertEqual(normalized["text"],source["text"])
        self.assertEqual(len(normalized["points"]),4)
        self.assertEqual(normalized["points"][0]["label"],"主題0")
        self.assertIn("訊號：訊號0",normalized["points"][0]["text"])
        self.assertIn("確認條件：確認0",normalized["points"][0]["text"])
        self.assertIn("失效條件：失效0",normalized["points"][0]["text"])
        self.assertEqual(receipt["status"],"NORMALIZED_STAGE4_STRUCTURED_POINTS")
        self.assertEqual(source["points"],original)

    def test_stage4_native_object_preserves_all_points_in_monday_disclosure(self):
        source={"heading":"今日核心觀察","text":"市場分歧。","points":[
            {"title":"主題","signal":"訊號","confirm":"確認","invalidation":"失效"}
        ]}
        normalized,receipt=normalize_core_observation_for_builder(source,"monday")
        self.assertEqual(normalized["points"],[])
        self.assertIn("主題：訊號：訊號；確認條件：確認；失效條件：失效",normalized["details"])
        self.assertEqual(receipt["status"],"NORMALIZED_TO_MONDAY_DISCLOSURE")

    def test_builder_native_label_text_points_are_preserved(self):
        source={"heading":"今日核心觀察","text":"市場觀察。","points":[{"label":"主題","text":"已整理"}]}
        normalized,receipt=normalize_core_observation_for_builder(source,"weekdays")
        self.assertIs(normalized,source)
        self.assertEqual(receipt["status"],"NOT_REQUIRED")

    def test_rejects_records_missing_confirm_or_invalidation(self):
        bad=[{"title":"觀察","signal":"訊號","confirm_condition":"確認"}]
        with self.assertRaisesRegex(ValueError,"incomplete core-observation record 0"):
            normalize_core_observation_records(bad)

    def test_rejects_non_object_records(self):
        with self.assertRaisesRegex(ValueError,"must be an object"):
            normalize_core_observation_records(["not an object"])


if __name__=="__main__":
    unittest.main(verbosity=2)
