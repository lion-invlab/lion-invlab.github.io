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
