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


if __name__ == "__main__":
    unittest.main()
