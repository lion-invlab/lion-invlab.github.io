"""Synthetic 44-row Box integration coverage for the 2026-12-02 trading session.

The source fixture is the archived 2026-12-03 report-data snapshot. Nikkei 225
is a normal observed trading-day row; MOVE is deliberately modeled as the one
unavailable read. No market-closure state is inferred from a different date.
"""
import copy
import hashlib
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from build_market_source_verification_manifest import build_manifest
from validate_chatgpt_web_observations import validate_bundle
from test_validate_chatgpt_web_observations import make_bundle

FIXTURE = Path("production/runs/TAC-2026-12-03-46925362362/report-data.json")


class Box44IntegrationTests(unittest.TestCase):
    def test_43_box_rows_and_one_move_read_failure_flow_through_manifest(self):
        data = json.loads(FIXTURE.read_text(encoding="utf-8"))
        bundle = make_bundle(data)
        bundle["report_date"] = data["report_date"]
        captured = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        bundle["captured_at_utc"] = captured
        box_count = 0

        for row in bundle["observations"]:
            if row["group"] == "risk" and row["name"] == "move":
                # MOVE is the actual unavailable row in this archived 12/02 fixture.
                row.update({
                    "read_method": "CHATGPT_WEB_OPEN_HISTORICAL_PAGE",
                    "read_status": "TOOL_READ_FAILURE",
                    "status": "TOOL_READ_FAILURE",
                    "observed_date": None,
                    "observed_value": None,
                    "observed_change": None,
                    "observed_value_field": None,
                    "observed_change_field": None,
                    "observed_headers": [],
                    "observed_row_text": "",
                    "page_title": "",
                    "instrument_identity": "",
                    "web_reader_ref": None,
                    "web_line_start": None,
                    "web_line_end": None,
                    "source_page_fetched": False,
                })
                continue

            if row["group"] == "risk" and row["name"] == "fear_greed":
                row["observed_change"] = data["risk"]["fear_greed"]["source"]["band"]

            # Nikkei 225 is an ordinary 2026-12-02 observed row, not a holiday.
            if row["group"] == "global_markets" and row["name"] == "日經225":
                source = data["global_markets"]["日經225"]["source"]
                row.update({
                    "read_status": "PAGE_CONTENT_READ_SUCCESS",
                    "status": "VERIFIED",
                    "observed_date": row["target_date"],
                    "observed_value": source["close_value"],
                    "observed_change": source["daily_change_percent"],
                    "observed_value_field": "Price",
                    "observed_change_field": "Change %",
                    "observed_headers": ["Date", "Price", "Change %"],
                    "observed_row_text": f'{row["target_date"]} | {source["close_value"]} | {source["daily_change_percent"]}',
                    "page_title": "Nikkei 225 Historical Data",
                    "instrument_identity": "Nikkei 225 (N225)",
                })
                row.pop("closure_evidence_url", None)
                row.pop("closure_evidence_text", None)
                row.pop("closure_evidence_reader_ref", None)
                row.pop("closure_evidence_line_start", None)
                row.pop("closure_evidence_line_end", None)

            row["read_method"] = "BOX_BROWSER_DIRECT_HISTORICAL_PAGE"
            row["observed_row_text"] = (
                f'{row["target_date"]} | {row["observed_value_field"]}: {row["observed_value"]} | '
                f'{row["observed_change_field"]}: {row["observed_change"]}'
            )
            row.pop("web_reader_ref", None)
            row.pop("web_line_start", None)
            row.pop("web_line_end", None)
            row["captured_at_utc"] = captured
            row["source_page_fetched"] = True
            row["instrument_identity_status"] = "VERIFIED"
            row["field_mapping_status"] = "VERIFIED"
            row["observed_date"] = row["target_date"]
            page_text = (
                f'{row["page_title"]}\\n{row["instrument_identity"]}\\n'
                f'{row["observed_value_field"]} | {row["observed_change_field"]}\\n'
                f'{row["observed_row_text"]}'
            )
            row["browser_evidence"] = {
                "provider": "BOX_BY_SIMULAR",
                "capture_method": "BROWSER_SNAPSHOT",
                "page_url": row["source_url"],
                "page_title": row["page_title"],
                "captured_at_utc": captured,
                "page_text": page_text,
                "page_text_sha256": hashlib.sha256(page_text.encode("utf-8")).hexdigest(),
                "row_text": row["observed_row_text"],
            }
            box_count += 1

        # Exercise tool-specific retry handoff without inventing a Web Reader ref.
        retry_row = next(row for row in bundle["observations"] if row["read_method"] == "BOX_BROWSER_DIRECT_HISTORICAL_PAGE")
        retry_row["attempts"] = [{
            "attempt_number": 1,
            "source_url": retry_row["source_url"],
            "started_at_utc": captured,
            "finished_at_utc": captured,
            "read_status": retry_row["read_status"],
            "observed_date": retry_row["observed_date"],
            "browser_evidence": copy.deepcopy(retry_row["browser_evidence"]),
        }]

        normalized = validate_bundle(data, bundle["report_date"], bundle)
        self.assertEqual(normalized["capture_method"], "MIXED_DIRECT_BROWSER_OBSERVATIONS")
        self.assertEqual(normalized["capture_session"], bundle.get("capture_session", "TAC-BOX-BROWSER"))
        observations = {(row["group"], row["name"]): row for row in normalized["observations"]}
        manifest = build_manifest(data, bundle["report_date"], observations)

        verified = [row for row in manifest["rows"] if row["verification_status"] in ("VERIFIED", "BACKUP_VERIFIED")]
        closed = [row for row in manifest["rows"] if row["verification_status"] == "CLOSED"]
        pending = [row for row in manifest["rows"] if row["verification_status"] == "PENDING_CURRENT_RUN_BROWSER_OBSERVATION"]
        nikkei = next(row for row in manifest["rows"] if row["group"] == "global_markets" and row["name"] == "日經225")
        move = next(row for row in manifest["rows"] if row["group"] == "risk" and row["name"] == "move")

        self.assertEqual(len(manifest["rows"]), 44)
        self.assertEqual(box_count, 43)
        self.assertEqual(sum(row.get("provenance") == "CURRENT_BOX_BROWSER_DIRECT_OBSERVATION" for row in normalized["observations"]), 43)
        self.assertEqual(len(verified), 43)
        self.assertEqual(len(closed), 0)
        self.assertEqual(len(pending), 1)
        self.assertEqual(nikkei["verification_status"], "VERIFIED")
        self.assertEqual(nikkei["verified_close"], 60632.73)
        self.assertEqual(move["verification_status"], "PENDING_CURRENT_RUN_BROWSER_OBSERVATION")
        self.assertEqual(manifest["status"], "PARTIAL")
        self.assertTrue(all(row["browser_observation_record"]["provenance"] == "CURRENT_BOX_BROWSER_DIRECT_OBSERVATION" for row in verified))
        self.assertTrue(all(row["browser_observation_record"]["web_reader_ref"] is None for row in verified))


if __name__ == "__main__":
    unittest.main()
[exit status 0]