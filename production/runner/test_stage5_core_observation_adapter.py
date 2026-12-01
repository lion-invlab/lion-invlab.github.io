#!/usr/bin/env python3
"""Regression tests for Stage 4 to Stage 5 core-observation field compatibility."""
import unittest

from run_stage5 import normalize_core_observation_records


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

    def test_rejects_records_missing_confirm_or_invalidation(self):
        bad=[{"title":"觀察","signal":"訊號","confirm_condition":"確認"}]
        with self.assertRaisesRegex(ValueError,"incomplete core-observation record 0"):
            normalize_core_observation_records(bad)

    def test_rejects_non_object_records(self):
        with self.assertRaisesRegex(ValueError,"must be an object"):
            normalize_core_observation_records(["not an object"])


if __name__=="__main__":
    unittest.main(verbosity=2)
