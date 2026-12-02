#!/usr/bin/env python3
"""Regression tests for deriving the Builder H1 from immutable Stage 4 summary text."""
import unittest

from run_stage5 import normalize_builder_summary_title


class SummaryTitleAdapterTests(unittest.TestCase):
    def test_uses_existing_stage4_lead_clause(self):
        title, receipt = normalize_builder_summary_title(
            "",
            "美股呈現指數分歧而非全面撤退：道瓊上漲、標普近乎持平、那斯達克回落。\n\n宏觀與利率仍是估值主軸。",
            [{"label": "盤面結構", "text": "指數分歧、板塊輪動：半導體與科技偏弱。"}],
        )
        self.assertEqual(title, "美股呈現指數分歧而非全面撤退")
        self.assertEqual(receipt["status"], "APPLIED")
        self.assertEqual(receipt["source"], "stage4.summary.lead_clause")

    def test_falls_back_to_first_summary_point_lead_clause(self):
        title, receipt = normalize_builder_summary_title(
            "",
            "今日市場呈現多項資產同步調整，且各段落說明內容較長，無法直接作為短標題使用。",
            [{"label": "盤面結構", "text": "指數分歧、板塊輪動：半導體與科技偏弱。"}],
        )
        self.assertEqual(title, "指數分歧、板塊輪動")
        self.assertEqual(receipt["source"], "stage4.summary_points[0].text.lead_clause")

    def test_preserves_explicit_title(self):
        title, receipt = normalize_builder_summary_title(
            "科技股承壓但市場未全面撤退", "unused summary", []
        )
        self.assertEqual(title, "科技股承壓但市場未全面撤退")
        self.assertEqual(receipt["status"], "NOT_REQUIRED")

    def test_rejects_section_label_prefix_and_uses_summary_point(self):
        title, receipt = normalize_builder_summary_title(
            "盤面結構｜指數分歧、板塊輪動",
            "盤面結構｜指數分歧、板塊輪動：半導體與科技偏弱。",
            [{"label": "盤面結構", "text": "指數分歧、板塊輪動：半導體與科技偏弱。"}],
        )
        self.assertEqual(title, "指數分歧、板塊輪動")
        self.assertEqual(receipt["source"], "stage4.summary_points[0].text.lead_clause")

    def test_fails_closed_when_no_grounded_concise_title_exists(self):
        with self.assertRaises(ValueError):
            normalize_builder_summary_title("", "短句。", [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
