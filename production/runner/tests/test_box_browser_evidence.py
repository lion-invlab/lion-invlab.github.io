import hashlib
import unittest
from datetime import datetime, timezone

from validate_chatgpt_web_observations import validate_box_browser_evidence


class BoxBrowserEvidenceTests(unittest.TestCase):
    def setUp(self):
        page = (
            "Philadelphia Semiconductor Index Historical Data\n"
            "Date Price Open High Low Change %\n"
            "Dec 02, 2026 9,626.8 9,694.2 9,786.0 9,498.9 -2.59%"
        )
        row = "Dec 02, 2026 9,626.8 9,694.2 9,786.0 9,498.9 -2.59%"
        self.raw = {
            "source_url": "https://www.investing.com/indices/phlx-semiconductor-historical-data",
            "page_title": "Philadelphia Semiconductor Index Historical Data",
            "target_date": "2026-12-02",
            "observed_date": "2026-12-02",
            "observed_row_text": row,
            "browser_evidence": {
                "provider": "BOX_BY_SIMULAR",
                "capture_method": "BROWSER_FETCH",
                "page_url": "https://www.investing.com/indices/phlx-semiconductor-historical-data",
                "page_title": "Philadelphia Semiconductor Index Historical Data",
                "captured_at_utc": "2026-12-03T00:00:00Z",
                "page_text": page,
                "page_text_sha256": hashlib.sha256(page.encode("utf-8")).hexdigest(),
                "row_text": row,
            },
        }
        self.captured = datetime(2026, 12, 3, 0, 1, tzinfo=timezone.utc)

    def test_accepts_integral_dated_page_evidence(self):
        digest = validate_box_browser_evidence(self.raw, self.captured, "global_markets", "sox")
        self.assertEqual(digest, self.raw["browser_evidence"]["page_text_sha256"])

    def test_rejects_tampered_page_text_hash(self):
        self.raw["browser_evidence"]["page_text_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            validate_box_browser_evidence(self.raw, self.captured, "global_markets", "sox")

    def test_rejects_row_not_found_verbatim(self):
        self.raw["browser_evidence"]["row_text"] = "Dec 02, 2026 9999"
        self.raw["observed_row_text"] = "Dec 02, 2026 9999"
        with self.assertRaisesRegex(ValueError, "not present verbatim"):
            validate_box_browser_evidence(self.raw, self.captured, "global_markets", "sox")

    def test_rejects_source_url_mismatch(self):
        self.raw["browser_evidence"]["page_url"] = "https://example.com/fake"
        with self.assertRaisesRegex(ValueError, "URL/title mismatch"):
            validate_box_browser_evidence(self.raw, self.captured, "global_markets", "sox")

    def test_rejects_undated_latest_quote(self):
        self.raw["observed_date"] = None
        with self.assertRaisesRegex(ValueError, "date must equal target_date"):
            validate_box_browser_evidence(self.raw, self.captured, "risk", "move")

    def test_validates_move_primary_attempt_box_evidence_integrity_without_date_row(self):
        raw = dict(self.raw)
        page = "Investing.com MOVE Historical Data\\nHistorical table did not load"
        row = "Historical table did not load"
        raw.update({
            "source_url": "https://www.investing.com/indices/ice-bofa-move",
            "page_title": "MOVE Historical Data",
            "target_date": "2026-12-02",
            "observed_date": None,
            "observed_row_text": row,
            "read_status": "TOOL_READ_FAILURE",
        })
        raw["browser_evidence"] = {
            "provider": "BOX_BY_SIMULAR",
            "capture_method": "BROWSER_SNAPSHOT",
            "page_url": raw["source_url"],
            "page_title": raw["page_title"],
            "captured_at_utc": "2026-12-03T00:00:00Z",
            "page_text": page,
            "page_text_sha256": hashlib.sha256(page.encode("utf-8")).hexdigest(),
            "row_text": row,
        }
        digest = validate_box_browser_evidence(
            raw, self.captured, "risk", "move", require_target_date=False
        )
        self.assertEqual(digest, raw["browser_evidence"]["page_text_sha256"])

        raw["browser_evidence"]["page_text_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            validate_box_browser_evidence(
                raw, self.captured, "risk", "move", require_target_date=False
            )

    def test_accepts_move_latest_quote_after_hours_without_dated_row(self):
        raw = dict(self.raw)
        page = "ICE BofAML U.S. Bond Market Option Volatility Estimate Index\nLast 89.4279\nPrevious close 90.5481\nChange -1.24%\nLast 89.4279 | Previous close 90.5481 | Change -1.24%"
        row = "Last 89.4279 | Previous close 90.5481 | Change -1.24%"
        url = "https://www.tradingview.com/symbols/ICE-MOVE/"
        title = "ICE BofAML U.S. Bond Market Option Volatility Estimate Index — ICE:MOVE Index Chart — TradingView"
        raw.update({
            "source_url": url, "page_title": title, "source_type": "TRADINGVIEW_HISTORICAL_PAGE",
            "target_date": "2026-12-02", "observed_date": None, "observed_row_text": row, "read_status": "PAGE_CONTENT_READ_SUCCESS",
            "observed_value": 89.4279, "observed_change": -1.24,
            "observed_value_field": "Last", "observed_change_field": "Change %",
            "quote_basis": "LATEST_NON_SESSION_QUOTE_AS_CLOSE",
            "market_session_status": "NON_SESSION",
        })
        raw["browser_evidence"] = {
            "provider": "BOX_BY_SIMULAR", "capture_method": "BROWSER_SNAPSHOT",
            "page_url": url, "page_title": title, "captured_at_utc": "2026-12-03T00:00:00Z",
            "page_text": page, "page_text_sha256": hashlib.sha256(page.encode("utf-8")).hexdigest(),
            "row_text": row,
        }
        digest = validate_box_browser_evidence(raw, self.captured, "risk", "move")
        self.assertEqual(digest, raw["browser_evidence"]["page_text_sha256"])

        self.raw["browser_evidence"]["captured_at_utc"] = "2026-12-03T00:00:00"
        with self.assertRaisesRegex(ValueError, "capture timestamp"):
            validate_box_browser_evidence(self.raw, self.captured, "global_markets", "sox")


if __name__ == "__main__":
    unittest.main()
