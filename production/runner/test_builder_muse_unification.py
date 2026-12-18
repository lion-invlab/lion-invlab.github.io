#!/usr/bin/env python3
"""Regression tests for the unified MUSE presentation layer in the Main Builder."""
from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "production" / "runner"))
import build_review_html as builder


class BuilderMuseUnificationTests(unittest.TestCase):
    def test_seasonal_accent_uses_report_date_and_only_active_window(self):
        outside = BeautifulSoup("<html><head></head><body></body></html>", "html.parser")
        self.assertIsNone(builder.apply_seasonal_theme(outside, date(2026, 12, 17)))
        self.assertIsNone(outside.find(id="tac-seasonal-css"))
        self.assertIsNone(outside.find(id="tac-seasonal-js"))
        self.assertFalse(outside.html.has_attr("data-tac-season"))

        active = BeautifulSoup("<html><head></head><body></body></html>", "html.parser")
        theme = builder.apply_seasonal_theme(active, date(2026, 12, 18))
        self.assertEqual(theme, "christmas")
        self.assertEqual(active.html.get("data-tac-season"), "christmas")
        self.assertIsNotNone(active.find(id="tac-seasonal-css"))
        self.assertIsNotNone(active.find(id="tac-seasonal-js"))

    def test_sparkline_is_optional_and_never_synthesized(self):
        soup = BeautifulSoup("<html><head><style></style></head><body></body></html>", "html.parser")
        self.assertEqual(builder.apply_sparklines(soup, {}), 0)
        self.assertIsNone(soup.select_one(".spark"))

    def test_supplied_sparkline_is_inserted_as_a_fourth_market_row_child(self):
        soup = BeautifulSoup(
            '<html><head></head><body><div id="tac-assets-panel-3">'
            '<div class="row pct-box-row"><b>WTI 原油期貨</b>'
            '<span class="r">80.00</span><span class="r up pct-box">+1.00%</span></div>'
            '</div></body></html>',
            "html.parser",
        )
        data = {
            "energy": {"WTI 原油期貨": {"display_name": "WTI 原油期貨"}},
            "sparklines": {
                "energy": {"WTI 原油期貨": {"points": [79.0, 80.0, 81.0], "prev_close": 78.5}}
            },
        }
        self.assertEqual(builder.apply_sparklines(soup, data), 1)
        row = soup.select_one("#tac-assets-panel-3 .row")
        children = row.find_all(recursive=False)
        self.assertEqual(len(children), 4)
        self.assertEqual([child.name for child in children], ["b", "span", "span", "span"])
        self.assertTrue(children[1].has_attr("class") and "spark" in children[1]["class"])
        self.assertIsNotNone(children[1].select_one("svg"))
        self.assertIn("spark-row", row.get("class", []))

    def test_earnings_health_slot_is_hidden_not_removed_without_snapshot(self):
        soup = BeautifulSoup(
            '<html><head></head><body><a href="#sp500-earnings-health">盈餘健康度</a>'
            '<section id="sp500-earnings-health"><p>stale FactSet copy</p></section></body></html>',
            "html.parser",
        )
        health = soup.select_one("#sp500-earnings-health")
        builder.hide_earnings_health_panel(soup, health)
        self.assertIs(soup.select_one("#sp500-earnings-health"), health)
        self.assertTrue(health.has_attr("hidden"))
        self.assertEqual(health.get("data-earnings-health-state"), "hidden-no-data")
        self.assertIn("display:none", health.get("style", ""))
        anchor = soup.select_one('a[href="#sp500-earnings-health"]')
        self.assertTrue(anchor.has_attr("hidden"))
        self.assertEqual(anchor.get("data-earnings-health-state"), "hidden-no-data")

    def test_desktop_market_rows_without_sparklines_keep_close_in_column_three(self):
        self.assertIn(
            '.row:not(.spark-row)>span.r:not(.pct-box){grid-column:3!important;grid-row:1!important}',
            builder.MUSE_DESKTOP_CSS,
        )

    def test_pivot_copy_uses_muse_bull_bear_breadth_wording(self):
        source = Path(builder.__file__).read_text(encoding="utf-8")
        self.assertIn("傳統多空分水嶺公式", source)


if __name__ == "__main__":
    unittest.main()
