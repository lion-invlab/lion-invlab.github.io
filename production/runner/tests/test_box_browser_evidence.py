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
                "session_id": "unit-test-session",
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

    def test_rejects_timezone_naive_timestamp(self):
        self.raw["browser_evidence"]["captured_at_utc"] = "2026-12-03T00:00:00"
        with self.assertRaisesRegex(ValueError, "capture timestamp"):
            validate_box_browser_evidence(self.raw, self.captured, "global_markets", "sox")


if __name__ == "__main__":
    unittest.main()
