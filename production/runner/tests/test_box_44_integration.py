"""End-to-end synthetic coverage for Box observations across all 44 Stage 2 rows."""
import copy
import hashlib
import json
import unittest
from datetime import datetime, timezone

from build_market_source_verification_manifest import build_manifest
from validate_chatgpt_web_observations import validate_bundle
from test_validate_chatgpt_web_observations import FIXTURE, make_bundle


class Box44IntegrationTests(unittest.TestCase):
    def test_43_box_rows_flow_through_validator_and_manifest(self):
        data = json.loads(FIXTURE.read_text(encoding="utf-8"))
        bundle = make_bundle(data)
        captured = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        bundle["captured_at_utc"] = captured
        box_count = 0

        for row in bundle["observations"]:
            # Preserve the fixture's independently documented Nikkei holiday row.
            if row["read_status"] == "MARKET_CLOSED":
                continue
            row["read_method"] = "BOX_BROWSER_DIRECT_HISTORICAL_PAGE"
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

        # Exercise the tool-specific retry handoff without inventing a Web Reader ref.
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
        observations = {(row["group"], row["name"]): row for row in normalized["observations"]}
        manifest = build_manifest(data, bundle["report_date"], observations)

        verified = [row for row in manifest["rows"] if row["verification_status"] in ("VERIFIED", "BACKUP_VERIFIED")]
        closed = [row for row in manifest["rows"] if row["verification_status"] == "CLOSED"]
        pending = [row for row in manifest["rows"] if row["verification_status"] == "PENDING_CURRENT_RUN_BROWSER_OBSERVATION"]

        self.assertEqual(len(manifest["rows"]), 44)
        self.assertEqual(box_count, 43)
        self.assertEqual(sum(row.get("provenance") == "CURRENT_BOX_BROWSER_DIRECT_OBSERVATION" for row in normalized["observations"]), 43)
        self.assertEqual(len(verified), 43)
        self.assertEqual(len(closed), 1)
        self.assertEqual(len(pending), 0)
        self.assertEqual(manifest["status"], "PARTIAL")
        self.assertTrue(all(row["browser_observation_record"]["provenance"] == "CURRENT_BOX_BROWSER_DIRECT_OBSERVATION" for row in verified))
        self.assertTrue(all(row["browser_observation_record"]["web_reader_ref"] is None for row in verified))


if __name__ == "__main__":
    unittest.main()
