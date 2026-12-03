#!/usr/bin/env python3
"""Validate direct ChatGPT web-page observations before SIM-1.4 Stage 2 manifest creation."""
from __future__ import annotations

import argparse
import hashlib
import subprocess
import tempfile
import sys
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from stage2_market_fixture_bootstrap import blank_fixture, populate_fixture

from build_market_source_verification_manifest import (
    _decimal_value, _expected_change, _expected_value, _identity_matches, _numeric_match,
)

VALUE_FIELDS = {"Price", "Close", "收市", "收盤", "收盤價", "價格", "Score", "Current Score"}
CHANGE_FIELDS = {"Change %", "升跌（%）", "漲跌（%）", "變動%", "升跌率 %", "升跌率%", "Band", "Current Band"}


def expected_sources(data: dict) -> dict:
    rows = {}
    for group in ("global_markets", "bonds", "fx", "energy", "metals", "risk"):
        for name, item in (data.get(group) or {}).items():
            rows[(group, name)] = item.get("source") or {}
    for name, source in (data.get("sector_sources") or {}).items():
        rows[("sectors", name)] = source
    return rows


def persist_fixture(path: Path, data: dict, *, no_fixture_write: bool = False) -> bool:
    """Persist the working Fixture only for production runs, never diagnostic runs."""
    if no_fixture_write:
        return False
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
    return True


def _apply_screenshot_fields(row: dict, observation: dict, screenshot: dict) -> dict:
    """Overlay user screenshot fields; page reads may fill only fields absent from the screenshot."""
    if not screenshot:
        return observation
    fields = screenshot["fields"]
    group, name = row["group"], row["name"]
    observation["group"] = group
    observation["name"] = name
    is_fg = group == "risk" and name == "fear_greed"
    value_key, change_key = ("score", "band") if is_fg else ("close", "change")
    identity = screenshot.get("instrument_identity")
    identity_ok = _identity_matches(group, name, identity)
    required = (value_key, change_key)
    screenshot_only = all(key in fields for key in required)
    source_url = screenshot.get("source_url")
    approved_primary = set(row.get("approved_primary_urls") or [])
    approved_backup = set(row.get("approved_backup_urls") or [])
    if source_url == row.get("source_url") or source_url in approved_primary:
        screenshot_role = "PRIMARY"
    elif source_url in approved_backup:
        screenshot_role = "BACKUP_1" if "fgscore" in str(source_url).lower() else "BACKUP_2"
    else:
        raise ValueError(f"{group}/{name}: screenshot URL is not approved")

    screenshot_evidence = {}
    for key, item in fields.items():
        screenshot_evidence[key] = {
            "source_type": "USER_PROVIDED_SCREENSHOT",
            "source_url": source_url,
            "captured_at": item["captured_at"],
            "quote_timestamp": item.get("quote_timestamp"),
            "field_name": item["field_name"],
            "value": item["value"],
            "instrument_identity": identity,
            "observed_date": screenshot.get("data_date"),
        }

    expected_value = row.get("expected_value")
    expected_change = row.get("expected_change")
    if screenshot_only:
        value = fields[value_key]["value"]
        change = fields[change_key]["value"]
        value_match = expected_value is None or _numeric_match(value, expected_value, rounded_integer=is_fg)
        change_match = (
            (not expected_change or str(change).strip().casefold() == str(expected_change).strip().casefold())
            if is_fg else
            (expected_change is None or _numeric_match(change, expected_change))
        )
        observation.update({
            "status": "VERIFIED" if identity_ok and value_match and change_match else "OBSERVED_PENDING_FIELD_MAPPING",
            "source_url": source_url,
            "evidence_source_url": source_url,
            "source_role": screenshot_role,
            "target_date": row.get("target_date") or observation.get("target_date"),
            "observed_date": screenshot.get("data_date"),
            "page_title": "User-provided screenshot from approved source",
            "instrument_identity": identity,
            "instrument_identity_status": "VERIFIED" if identity_ok else "NOT_INDEPENDENTLY_VERIFIED",
            "screenshot_instrument_identity_status": "VERIFIED" if identity_ok else "NOT_INDEPENDENTLY_VERIFIED",
            "field_mapping_status": "VERIFIED",
            "observed_value": value,
            "observed_change": change,
            "observed_value_field": fields[value_key]["field_name"],
            "observed_change_field": fields[change_key]["field_name"],
            "observed_value_key": value_key,
            "observed_change_key": change_key,
            "observed_headers": [fields[key]["field_name"] for key in fields],
            "observed_row_text": f'{screenshot.get("data_date")} | ' + " | ".join(
                f'{item["field_name"]}: {item["value"]}' for item in fields.values()
            ),
            "display_value_match": value_match,
            "display_change_match": change_match,
            "read_method": "USER_PROVIDED_SCREENSHOT",
            "provenance": "CURRENT_USER_PROVIDED_SCREENSHOT",
            "read_status": "USER_PROVIDED_SCREENSHOT_CONFIRMED",
            "source_page_fetched": False,
            "http_status": None,
            "web_reader_ref": None,
            "web_line_start": None,
            "web_line_end": None,
            "field_evidence": screenshot_evidence,
            "finished_at_utc": screenshot.get("captured_at"),
            "finished_at_tw": screenshot.get("captured_at"),
        })
        return observation

    missing_value = value_key not in fields
    missing_change = change_key not in fields
    page_ok = (
        identity_ok
        and observation.get("source_page_fetched") is True
        and observation.get("instrument_identity_status") == "VERIFIED"
        and observation.get("field_mapping_status") == "VERIFIED"
        and (not missing_value or observation.get("observed_value") is not None)
        and (not missing_change or observation.get("observed_change") is not None)
    )
    if not page_ok:
        observation.update({
            "source_url": source_url,
            "evidence_source_url": source_url,
            "source_role": screenshot_role,
            "target_date": row.get("target_date") or observation.get("target_date"),
            "observed_date": screenshot.get("data_date"),
            "instrument_identity": identity,
            "instrument_identity_status": "VERIFIED" if identity_ok else "NOT_INDEPENDENTLY_VERIFIED",
            "screenshot_instrument_identity_status": "VERIFIED" if identity_ok else "NOT_INDEPENDENTLY_VERIFIED",
            "field_mapping_status": "PENDING_FIELD_HEADER_MAPPING",
            "read_method": "MIXED_SCREENSHOT_AND_HISTORICAL_PAGE",
            "provenance": "CURRENT_RUN_MIXED_FIELD_OBSERVATION",
            "read_status": "MIXED_FIELD_OBSERVATIONS_PENDING",
            "source_page_fetched": False,
            "field_evidence": screenshot_evidence,
            "status": "OBSERVED_PENDING_FIELD_MAPPING",
        })
        return observation

    page_value = observation.get("observed_value")
    page_change = observation.get("observed_change")
    page_url = observation.get("evidence_source_url") or observation.get("source_url")
    if is_fg:
        page_source_type = (
            "CNN_OFFICIAL_CURRENT_DASHBOARD"
            if observation.get("read_method") == "CNN_OFFICIAL_CURRENT_DASHBOARD"
            else "FGSCORE_HISTORICAL_PAGE"
        )
    else:
        page_source_type = ("TRADINGVIEW_HISTORICAL_PAGE"
                            if group == "risk" and name == "move" and "tradingview.com" in str(page_url).casefold()
                            else "INVESTING_HISTORICAL_PAGE")

    evidence = dict(screenshot_evidence)
    if value_key in fields:
        observation["observed_value"] = fields[value_key]["value"]
        observation["observed_value_field"] = fields[value_key]["field_name"]
        observation["display_value_match"] = (
            expected_value is None or _numeric_match(fields[value_key]["value"], expected_value, rounded_integer=is_fg)
        )
    else:
        evidence[value_key] = {
            "source_type": page_source_type, "source_url": page_url,
            "page_title": observation.get("page_title"),
            "instrument_identity": observation.get("instrument_identity"),
            "observed_date": observation.get("observed_date"),
            "web_reader_ref": observation.get("web_reader_ref"),
            "web_line_start": observation.get("web_line_start"),
            "web_line_end": observation.get("web_line_end"),
            "field_name": observation.get("observed_value_field"),
            "value": page_value, "observed_at": observation.get("finished_at_tw") or observation.get("finished_at_utc"),
        }
        observation["display_value_match"] = (
            expected_value is None or _numeric_match(page_value, expected_value, rounded_integer=is_fg)
        )
    if change_key in fields:
        observation["observed_change"] = fields[change_key]["value"]
        observation["observed_change_field"] = fields[change_key]["field_name"]
        observation["display_change_match"] = (
            (not expected_change or str(fields[change_key]["value"]).strip().casefold() == str(expected_change).strip().casefold())
            if is_fg else
            (expected_change is None or _numeric_match(fields[change_key]["value"], expected_change))
        )
    else:
        evidence[change_key] = {
            "source_type": page_source_type, "source_url": page_url,
            "page_title": observation.get("page_title"),
            "instrument_identity": observ
[... 20000 bytes omitted ...]
tain target date")
            elif raw.get("read_status") in ("SOURCE_NO_DATA", "MARKET_CLOSED", "SOURCE_UPDATE_PENDING", "TOOL_READ_FAILURE"):
                if raw.get("observed_value") is not None or raw.get("observed_change") is not None:
                    raise ValueError(f"{group}/{name}: no-data/closed/update-pending/read-failure row cannot carry numeric observations")
                if raw.get("read_status") not in ("TOOL_READ_FAILURE",) and not row_text.strip():
                    raise ValueError(f"{group}/{name}: no-data/closed/update-pending page evidence text missing")
                if raw.get("read_status") == "MARKET_CLOSED" and not raw.get("closure_evidence_url"):
                    raise ValueError(f"{group}/{name}: market closure requires an official holiday evidence URL")
                if raw.get("read_status") == "SOURCE_UPDATE_PENDING" and not (group == "risk" and name == "move"):
                    raise ValueError(f"{group}/{name}: SOURCE_UPDATE_PENDING is reserved for the MOVE publication-delay case")
            else:
                raise ValueError(f"{group}/{name}: unsupported historical page read status {raw.get('read_status')!r}")
            if group == "risk" and name == "move":
                tradingview_url="https://www.tradingview.com/symbols/ICE-MOVE/"
                if raw.get("attempt_url"):
                    raise ValueError("MOVE alternate attempt_url is not accepted; use the structured primary_attempt evidence object")
                if raw.get("source_url")==source.get("url"):
                    if raw.get("source_role") in ("BACKUP","BACKUP_1","BACKUP_2","SECONDARY"):
                        raise ValueError("MOVE Investing.com primary observation cannot be labelled as backup")
                    if raw.get("evidence_source_url") not in (None,source.get("url")):
                        raise ValueError("MOVE primary evidence URL must remain the pinned Investing.com URL")
                    if raw.get("read_status") == "SOURCE_UPDATE_PENDING":
                        raw["source_role"] = "PRIMARY_PENDING"
                elif raw.get("source_url")==tradingview_url:
                    if raw.get("source_role")!="BACKUP_1":
                        raise ValueError("MOVE TradingView must be explicitly labelled BACKUP_1")
                    if raw.get("source_type")!="TRADINGVIEW_HISTORICAL_PAGE":
                        raise ValueError("MOVE TradingView evidence must retain its source type")
                    if raw.get("read_status") not in ("PAGE_CONTENT_READ_SUCCESS","SOURCE_NO_DATA","TOOL_READ_FAILURE"):
                        raise ValueError("MOVE TradingView backup has an unsupported read status")
                    if raw.get("read_status")=="PAGE_CONTENT_READ_SUCCESS":
                        title=str(raw.get("page_title") or "").casefold()
                        if "ice bofaml" not in title or "option volatility estimate" not in title:
                            raise ValueError("MOVE TradingView page title does not identify the exact ICE BofAML MOVE index")
                    if raw.get("evidence_source_url")!=tradingview_url:
                        raise ValueError("MOVE TradingView evidence URL must match the approved TradingView page")
                else:
                    raise ValueError("MOVE source URL is not an approved primary or backup URL")
            raw["http_status"] = None
            raw["source_page_fetched"] = raw.get("read_status") != "TOOL_READ_FAILURE"
            raw["provenance"] = "CURRENT_BOX_BROWSER_DIRECT_OBSERVATION" if method == "BOX_BROWSER_DIRECT_HISTORICAL_PAGE" else "CURRENT_CHATGPT_WEB_OPEN_OBSERVATION"
        elif method == "CNN_OFFICIAL_CURRENT_DASHBOARD":
            if group != "risk" or name != "fear_greed":
                raise ValueError(f"{group}/{name}: CNN dashboard method is only valid for Fear & Greed")
            if raw.get("source_url") not in (source.get("approved_primary_urls") or []):
                raise ValueError("CNN current dashboard URL is not in the approved official URL list")
            if raw.get("read_status") != "PAGE_CONTENT_READ_SUCCESS":
                raise ValueError("CNN current dashboard page was not read successfully")
            if raw.get("observed_value_field") != "Current Score" or raw.get("observed_change_field") != "Current Band":
                raise ValueError("CNN current dashboard must map Current Score and Current Band")
            headers=set(raw.get("observed_headers") or [])
            if not {"Current Score","Current Band"}.issubset(headers):
                raise ValueError("CNN current dashboard field headers are missing")
            if not raw.get("web_reader_ref") or not isinstance(raw.get("web_line_start"),int) or not isinstance(raw.get("web_line_end"),int):
                raise ValueError("CNN current dashboard requires direct web reader citation and line range")
            if raw.get("web_line_start")<0 or raw.get("web_line_end")<raw.get("web_line_start"):
                raise ValueError("CNN current dashboard web line range is invalid")
            try:
                score=float(raw.get("observed_value"))
            except (TypeError,ValueError):
                raise ValueError("CNN current dashboard score must be numeric")
            if not 0<=score<=100:
                raise ValueError("CNN current dashboard score must be between 0 and 100")
            valid_bands={"Extreme Fear","Fear","Neutral","Greed","Extreme Greed"}
            if str(raw.get("observed_change") or "") not in valid_bands:
                raise ValueError("CNN current dashboard sentiment band is invalid")
            if not raw.get("source_timestamp_utc"):
                raise ValueError("CNN current dashboard Last updated timestamp is required")
            timestamp=datetime.fromisoformat(raw["source_timestamp_utc"].replace("Z","+00:00"))
            if timestamp.tzinfo is None or timestamp.astimezone(timezone.utc)>captured.astimezone(timezone.utc)+timedelta(minutes=5):
                raise ValueError("CNN current dashboard Last updated timestamp is invalid")
            row_text=str(raw.get("observed_row_text") or "")
            if target_date not in row_text and timestamp.astimezone(timezone.utc).date().isoformat()!=target_date:
                raise ValueError("CNN current dashboard does not match the target trading date")
            raw["source_role"]="PRIMARY"
            raw["read_status"]="PAGE_CONTENT_READ_SUCCESS"
            raw["source_page_fetched"]=True
            raw["provenance"]="CURRENT_CNN_OFFICIAL_DASHBOARD_OBSERVATION"
        else:
            raise ValueError(f"{group}/{name}: unsupported read method {method!r}")

        is_fear_greed = group == "risk" and name == "fear_greed"
        is_cnn_official = method == "CNN_OFFICIAL_CURRENT_DASHBOARD"
        is_fear_greed_backup = is_fear_greed and method == "CHATGPT_WEB_OPEN_HISTORICAL_PAGE"
        expected_value = source.get("score_value") if is_fear_greed else _expected_value(source)
        if is_fear_greed:
            # CNN official previous_close is raw decimal precision; FGScore backup
            # publishes a rounded integer. Keep the expected raw values separate.
            expected_raw_value = (
                source.get("source_score_value")
                if is_cnn_official
                else source.get("backup_source_score_value", source.get("score_value"))
            )
        else:
            expected_raw_value = expected_value
        expected_change = _expected_change(source)
        value_match = (
            raw.get("observed_value") is not None
            and (expected_value is None or _numeric_match(
                raw.get("observed_value"), expected_value, rounded_integer=is_fear_greed
            ))
        )
        raw_score_match = (
            raw.get("observed_value") is not None
            and (expected_raw_value is None or _numeric_match(raw.get("observed_value"), expected_raw_value))
        ) if is_fear_greed else True
        if is_fear_greed:
            change_match = (
                bool(str(raw.get("observed_change") or "").strip())
                and (expected_change is None or
                     str(raw.get("observed_change") or "").strip().casefold() == str(expected_change or "").strip().casefold())
            )
        else:
            change_match = (
                raw.get("observed_change") is not None
                and (expected_change is None or _numeric_match(raw.get("observed_change"), expected_change))
            )
        raw["preexisting_value_comparison"] = (
            "NOT_PERFORMED_BLANK_INPUT" if expected_value is None else "COMPARED_TO_EXISTING_FIXTURE"
        )
        if raw.get("read_status") in ("SOURCE_NO_DATA", "MARKET_CLOSED", "SOURCE_UPDATE_PENDING", "TOOL_READ_FAILURE"):
            value_match = False
            raw_score_match = False
            change_match = False
        raw["expected_display_value"] = expected_value
        raw["expected_source_raw_value"] = expected_raw_value if is_fear_greed else None
        raw["raw_source_value_match"] = raw_score_match
        raw["expected_change_display"] = expected_change
        raw["instrument_identity_status"] = "NOT_INDEPENDENTLY_VERIFIED" if raw.get("read_status") == "TOOL_READ_FAILURE" else "VERIFIED"
        raw["field_mapping_status"] = "PENDING_FIELD_HEADER_MAPPING" if raw.get("read_status") == "TOOL_READ_FAILURE" else "VERIFIED"
        raw["display_value_match"] = value_match
        raw["display_change_match"] = change_match
        raw["status"] = "VERIFIED" if value_match and raw_score_match and change_match else "OBSERVED_PENDING_VALIDATION"
        # Direct ChatGPT page observations must carry field-level provenance into
        # the Run's normalized bundle. The pre-build gate verifies these exact
        # fields; page title/row text alone is not a sufficient handoff.
        if raw["status"] == "VERIFIED" and method in (
            "CHATGPT_WEB_OPEN_HISTORICAL_PAGE", "BOX_BROWSER_DIRECT_HISTORICAL_PAGE", "CNN_OFFICIAL_CURRENT_DASHBOARD", "USER_PROVIDED_SCREENSHOT"
        ):
            field_evidence = dict(raw.get("field_evidence") or {})
            if method == "USER_PROVIDED_SCREENSHOT":
                evidence_source_type = "USER_PROVIDED_SCREENSHOT"
            elif method == "BOX_BROWSER_DIRECT_HISTORICAL_PAGE":
                evidence_source_type = "BOX_BROWSER_DIRECT_HISTORICAL_PAGE"
            elif method == "CNN_OFFICIAL_CURRENT_DASHBOARD":
                evidence_source_type = "CNN_OFFICIAL_CURRENT_DASHBOARD"
            elif group == "risk" and name == "fear_greed" and "fgscore" in str(raw.get("source_url") or "").lower():
                evidence_source_type = "FGSCORE_CURRENT_DASHBOARD"
            elif group == "risk" and name == "move" and "tradingview.com" in str(raw.get("source_url") or "").casefold():
                evidence_source_type = "TRADINGVIEW_HISTORICAL_PAGE"
            else:
                evidence_source_type = "INVESTING_HISTORICAL_PAGE"
            value_key = "score" if is_fear_greed else "close"
            change_key = "band" if is_fear_greed else "change"
            evidence_base = {
                "source_type": evidence_source_type,
                "source_url": raw.get("source_url"),
                "page_title": raw.get("page_title"),
                "instrument_identity": raw.get("instrument_identity"),
                "observed_date": raw.get("observed_date"),
                "web_reader_ref": raw.get("web_reader_ref"),
                "web_line_start": raw.get("web_line_start"),
                "web_line_end": raw.get("web_line_end"),
                "captured_at_utc": raw.get("captured_at_utc") or bundle.get("captured_at_utc"),
                "observed_row_text": raw.get("observed_row_text"),
                "browser_evidence_sha256": raw.get("browser_evidence_sha256"),
            }
            for field_key, field_value, field_name in (
                (value_key, raw.get("observed_value"), raw.get("observed_value_field")),
                (change_key, raw.get("observed_change"), raw.get("observed_change_field")),
            ):
                if field_key not in field_evidence:
                    field_evidence[field_key] = {
                        **evidence_base, "field_name": field_name, "value": field_value
                    }
            raw["field_evidence"] = field_evidence
        if not raw.get("finished_at_utc"):
            raw["finished_at_utc"] = captured.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        if not raw.get("finished_at_tw"):
            raw["finished_at_tw"] = captured.astimezone(timezone(timedelta(hours=8))).isoformat()
        default_capture_session = "TAC-BOX-BROWSER" if raw.get("read_method") == "BOX_BROWSER_DIRECT_HISTORICAL_PAGE" else "TAC-CHATGPT-WEB-READ"
        raw["capture_session"] = bundle.get("capture_session", default_capture_session)
        raw["prior_observation_reused"] = False
        attempts = raw.get("attempts")
        if attempts is None:
            raw["attempt_count"] = raw.get("attempt_count", 1)
            raw["verification_round"] = raw.get("verification_round", raw["attempt_count"])
        else:
            if not isinstance(attempts, list) or not attempts:
                raise ValueError(f"{group}/{name}: attempts must be a non-empty array when supplied")
            if len(attempts) > 5:
                raise ValueError(f"{group}/{name}: at most five same-source read attempts are permitted")
            for index, attempt in enumerate(attempts, start=1):
                if not isinstance(attempt, dict) or attempt.get("attempt_number") != index:
                    raise ValueError(f"{group}/{name}: attempts must be sequentially numbered from 1")
                for field in ("source_url", "started_at_utc", "finished_at_utc", "read_status"):
                    if not isinstance(attempt.get(field), str) or not attempt[field].strip():
                        raise ValueError(f"{group}/{name}: attempt {index} requires {field}")
            final_attempt = attempts[-1]
            match_fields = ("source_url", "read_status", "observed_date")
            if raw.get("read_method") == "CHATGPT_WEB_OPEN_HISTORICAL_PAGE":
                match_fields += ("web_reader_ref",)
            elif raw.get("read_method") == "BOX_BROWSER_DIRECT_HISTORICAL_PAGE":
                match_fields += ("browser_evidence",)
            for field in match_fields:
                if final_attempt.get(field) != raw.get(field):
                    raise ValueError(f"{group}/{name}: top-level {field} must match the final attempt")
            raw["attempt_count"] = len(attempts)
            raw["verification_round"] = len(attempts)
        canonical = json.dumps(
            {k: v for k, v in raw.items() if k != "observation_record_sha256"},
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")
        raw["observation_record_sha256"] = hashlib.sha256(canonical).hexdigest()
        normalized.append(raw)

    counts = {}
    for row in normalized:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    verified = sum(1 for row in normalized if row["status"] == "VERIFIED")
    capture_methods = {row.get("read_method") for row in normalized if row.get("read_method")}
    if capture_methods == {"BOX_BROWSER_DIRECT_HISTORICAL_PAGE"}:
        bundle_capture_method = "BOX_BROWSER_DIRECT_HISTORICAL_PAGE"
    elif "BOX_BROWSER_DIRECT_HISTORICAL_PAGE" in capture_methods and capture_methods.issubset({
        "BOX_BROWSER_DIRECT_HISTORICAL_PAGE", "CHATGPT_WEB_OPEN_HISTORICAL_PAGE"
    }):
        bundle_capture_method = "MIXED_DIRECT_BROWSER_OBSERVATIONS"
    elif capture_methods.issubset({"CHATGPT_WEB_OPEN_HISTORICAL_PAGE", "CNN_OFFICIAL_CURRENT_DASHBOARD"}):
        bundle_capture_method = "CHATGPT_DIRECT_WEB_PAGE_READ"
    else:
        bundle_capture_method = "MIXED_DIRECT_OBSERVATIONS"
    return {
        "schema_version": "1.0",
        "report_date": report_date,
        "trading_date": trading_date,
        "capture_method": bundle_capture_method,
        "capture_session": bundle.get("capture_session", "TAC-CHATGPT-WEB-READ"),
        "captured_at_utc": captured.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "status_counts": counts,
        "verified_count": verified,
        "source_pages_fetched": all(row.get("source_page_fetched") is True for row in normalized),
        "displayed_values_independently_reconciled": verified == 44,
        "prior_observation_reused_count": 0,
        "observations": normalized,
    }



def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--report-date", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--cnn-observation", required=True,
                        help="Direct CNN official current-dashboard page observation; previous_close is not accepted")
    parser.add_argument("--output", required=True)
    parser.add_argument("--no-fixture-write", action="store_true",
                        help="Emit observations without writing populated values back to the input fixture")
    args = parser.parse_args()
    data_path=Path(args.data)
    original_data = json.loads(data_path.read_text(encoding="utf-8"))
    # Evidence must be supplied inside the Run-scoped packet; no date-global
    # screenshot sidecar may trigger browser automation or override this input.
    data=blank_fixture(original_data,apply_screenshots=False)
    bundle = json.loads(Path(args.input).read_text(encoding="utf-8"))
    cnn_capture = json.loads(Path(args.cnn_observation).read_text(encoding="utf-8"))
    cnn_rows = [row for row in (cnn_capture.get("observations") or [])
                if row.get("group") == "risk" and row.get("name") == "fear_greed"]
    if len(cnn_rows) > 1:
        raise ValueError(f"CNN capture must contain at most one risk/fear_greed row, got {len(cnn_rows)}")
    # Prefer a verified CNN current-dashboard observation. If the official
    # dashboard is unavailable, retain the explicitly approved provider backup row.
    if cnn_rows and cnn_rows[0].get("read_method") == "CNN_OFFICIAL_CURRENT_DASHBOARD" and cnn_rows[0].get("read_status") == "PAGE_CONTENT_READ_SUCCESS":
        bundle["observations"] = [
            row for row in (bundle.get("observations") or [])
            if not (row.get("group") == "risk" and row.get("name") == "fear_greed")
        ] + [cnn_rows[0]]
    result = validate_bundle(data, args.report_date, bundle)
    # MOVE uses the pinned Investing.com primary first. Only a documented
    # primary TOOL_READ_FAILURE/SOURCE_NO_DATA permits the exact approved
    # TradingView ICE:MOVE backup; the other 43 rows remain Investing.com-only.
    result["row_count"]=len(result["observations"])
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    result["bundle_sha256"]=hashlib.sha256(output.read_bytes()).hexdigest()
    summary={
        "output": str(output),
        "row_count": len(result["observations"]),
        "verified_count": result["verified_count"],
        "status_counts": result["status_counts"],
        "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        "preexisting_market_values_used": False,
    }
    if not args.no_fixture_write:
        populated=populate_fixture(data,result)
        data_path.write_text(json.dumps(populated,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        summary.update({"fixture_output":str(data_path),
            "pending_count":populated["stage2_market_bootstrap"]["pending_count"]})
    print(json.dumps(summary,ensure_ascii=False))


if __name__ == "__main__":
    main()
[exit status 0]