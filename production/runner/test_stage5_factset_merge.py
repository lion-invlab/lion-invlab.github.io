#!/usr/bin/env python3
"""Regression tests for Stage 5 FactSet missing-field compatibility."""
import unittest

from run_stage5 import merge_pinned_earnings_health_fields

REQUIRED=("as_of_date","reported_pct","eps_beat_pct","revenue_beat_pct",
          "blended_eps_yoy","blended_revenue_yoy","eps_surprise","forward_pe",
          "interpretation","mag7_eps_growth","other_493_eps_growth","source_url")


class FactSetMissingFieldTests(unittest.TestCase):
    def setUp(self):
        self.pinned={
            "as_of_date":"2026-11-20","reported_pct":"93%","eps_beat_pct":"84%",
            "revenue_beat_pct":"74%","blended_eps_yoy":"+32.9%",
            "blended_revenue_yoy":"+14.6%","eps_surprise":"+3.5%",
            "forward_pe":"17.1 倍","interpretation":"Pinned FactSet interpretation",
            "mag7_eps_growth":"+27.0%","other_493_eps_growth":"+34.7%",
            "source_url":"https://insight.factset.com/pinned-earnings-insight.pdf",
        }

    def test_fill_only_missing_mag7_fields_and_preserve_newer_factset_values(self):
        current={
            "as_of_date":"2026-11-26","reported_pct":"91%","eps_beat_pct":"84%",
            "revenue_beat_pct":"74%","blended_eps_yoy":"+32.9%",
            "blended_revenue_yoy":"+14.6%","eps_surprise":"+3.1%",
            "forward_pe":"17.1 倍","interpretation":"Latest FactSet interpretation",
            "source_url":"https://insight.factset.com/latest-q3-update",
            "additional_source_url":self.pinned["source_url"],
        }
        merged,receipt=merge_pinned_earnings_health_fields(current,self.pinned,REQUIRED)
        self.assertEqual(merged["as_of_date"],"2026-11-26")
        self.assertEqual(merged["reported_pct"],"91%")
        self.assertEqual(merged["eps_surprise"],"+3.1%")
        self.assertEqual(merged["interpretation"],"Latest FactSet interpretation")
        self.assertEqual(merged["source_url"],current["source_url"])
        self.assertEqual(merged["additional_source_url"],self.pinned["source_url"])
        self.assertEqual(merged["mag7_eps_growth"],"+27.0%")
        self.assertEqual(merged["other_493_eps_growth"],"+34.7%")
        self.assertEqual(receipt["status"],"MERGED_PINNED_STAGE1_FIELDS")
        self.assertEqual(receipt["filled_fields"],["mag7_eps_growth","other_493_eps_growth"])
        self.assertEqual(receipt["pinned_as_of_date"],"2026-11-20")

    def test_never_overwrites_current_values_that_are_already_present(self):
        current={key:self.pinned[key] for key in REQUIRED}
        current["as_of_date"]="2026-11-26"
        current["eps_surprise"]="+3.1%"
        current["mag7_eps_growth"]="+28.0%"
        merged,receipt=merge_pinned_earnings_health_fields(current,self.pinned,REQUIRED)
        self.assertEqual(merged["eps_surprise"],"+3.1%")
        self.assertEqual(merged["mag7_eps_growth"],"+28.0%")
        self.assertEqual(receipt["status"],"NOT_REQUIRED")
        self.assertEqual(receipt["filled_fields"],[])

    def test_non_object_current_value_restores_pinned_snapshot(self):
        merged,receipt=merge_pinned_earnings_health_fields(None,self.pinned,REQUIRED)
        self.assertEqual(merged["mag7_eps_growth"],"+27.0%")
        self.assertEqual(receipt["status"],"RESTORED_PINNED_STAGE1_SNAPSHOT")
        self.assertEqual(receipt["filled_fields"],list(REQUIRED))

    def test_rejects_missing_pinned_values_instead_of_fabricating(self):
        pinned=dict(self.pinned)
        pinned.pop("mag7_eps_growth")
        with self.assertRaisesRegex(ValueError,"mag7_eps_growth"):
            merge_pinned_earnings_health_fields({},pinned,REQUIRED)


if __name__=="__main__":
    unittest.main(verbosity=2)
