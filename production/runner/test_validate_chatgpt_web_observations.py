#!/usr/bin/env python3
"""Regression tests for direct ChatGPT web-read evidence ingestion."""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from unittest.mock import patch
from datetime import datetime, timezone, timedelta
from pathlib import Path
from decimal import Decimal

from build_market_source_verification_manifest import IDENTITY_ALIASES, build_manifest
from validate_chatgpt_web_observations import main as validator_main, validate_bundle, is_move_after_hours_quote, normalize_observation_enums
from stage2_market_fixture_bootstrap import blank_fixture, populate_fixture
from validate_chatgpt_web_observations import persist_fixture
from stage2_screenshot_inputs import apply_screenshot_values_to_fixture, load_screenshot_bundle
from stage2_move_retry import merge_move_retry_observation

FIXTURE = Path("production/testdata/report-data-2026-11-24.json")
CLOSURE_URL = "https://www8.cao.go.jp/chosei/shukujitsu/gaiyou.html"
FG_WEB_REF = "SYNTHETIC_TEST_ONLY"


def make_bundle(data):
    captured = datetime.now(timezone.utc).isoformat()
    rows = []
    groups = ("global_markets", "bonds", "fx", "energy", "metals", "risk")
    for group in groups:
        for name, item in (data.get(group) or {}).items():
            source = item.get("source") or {}
            value = source.get("close_value")
            if value is None:
                value = source.get("history_close")
            if value is None:
                value = source.get("score_value")
            change = source.get("daily_change_percent")
            if change is None:
                change = source.get("history_change")
            if change is None:
                change = source.get("band")
            is_fear_greed = group == "risk" and name == "fear_greed"
            is_closed = group == "global_markets" and name == "日經225"
            if is_fear_greed:
                value = source.get("backup_source_score_value", source.get("score_value", "17"))
                change = "Extreme Fear"
                value_field, change_field = "Score", "Band"
                headers = ["When", "Score", "Change to now", "Band"]
                row_text = "As of Nov 23, 2026 UTC | Now | 17 | — | Extreme Fear"
                page_title = "Fear & Greed Index - FGScore"
                identity = "US stocks · CNN Fear & Greed Index"
                reader_ref, line_start, line_end = FG_WEB_REF, 7, 17
                read_method = "CHATGPT_WEB_OPEN_HISTORICAL_PAGE"
                read_status = "PAGE_CONTENT_READ_SUCCESS"
                observed_date = source.get("data_date")
            elif is_closed:
                value = change = None
                value_field, change_field = "Price", "Change %"
                headers = ["Date", "Price", "Change %"]
                row_text = "Last available row: Nov 20, 2026; Japan market closed on Nov 23, 2026 (Labor Thanksgiving Day)."
                page_title = "Nikkei 225 Historical Data"
                identity = "Nikkei 225"
                reader_ref, line_start, line_end = FG_WEB_REF, 47, 51
                read_method = "CHATGPT_WEB_OPEN_HISTORICAL_PAGE"
                read_status = "MARKET_CLOSED"
                observed_date = None
            else:
                is_hk = "hk.investing.com" in str(source.get("url") or "")
                value_field, change_field = ("收市", "升跌（%）") if is_hk else ("Price", "Change %")
                headers = [value_field, change_field]
                date_label = "2026年11月23日" if is_hk else "Nov 23, 2026"
                row_text = f"{date_label} | {value} | {change}"
                page_title = name
                identity = IDENTITY_ALIASES.get(name, [name])[0]
                reader_ref, line_start, line_end = FG_WEB_REF, 50, 56
                read_method = "CHATGPT_WEB_OPEN_HISTORICAL_PAGE"
                read_status = "PAGE_CONTENT_READ_SUCCESS"
                observed_date = source.get("data_date")
            row = {
                "group": group, "name": name, "source_url": source.get("url"),
                "target_date": source.get("data_date"), "observed_date": observed_date,
                "page_title": page_title, "instrument_identity": identity,
                "observed_value": value, "observed_change": change,
                "observed_value_field": value_field, "observed_change_field": change_field,
                "observed_headers": headers, "observed_row_text": row_text,
                "web_reader_ref": reader_ref, "web_line_start": line_start, "web_line_end": line_end,
                "read_method": read_method, "status": "VERIFIED", "read_status": read_status,
                "http_status": None,
            }
            if is_closed:
                row["closure_evidence_url"] = CLOSURE_URL
                row["closure_evidence_text"] = "Official Japan public-holiday calendar identifies 2026-11-23 as Labor Thanksgiving Day."
                row["closure_evidence_reader_ref"] = "CLOSURE_TEST_REF"
                row["closure_evidence_line_start"] = 10
                row["closure_evidence_line_end"] = 12
            rows.append(row)
    for name, source in (data.get("sector_sources") or {}).items():
        is_hk = "hk.investing.com" in str(source.get("url") or "")
        value_field, change_field = ("收市", "升跌（%）") if is_hk else ("Price", "Change %")
        rows.append({
            "group": "sectors", "name": name, "source_url": source.get("url"),
            "target_date": source.get("data_date"), "observed_date": source.get("data_date"),
            "page_title": f"State Street SPDR ETF ({name})", "instrument_identity": name,
            "observed_value": source.get("history_close"), "observed_change": source.get("history_change"),
            "observed_value_field": value_field, "observed_change_field": change_field,
            "observed_headers": [value_field, change_field],
            "observed_row_text": f"{'2026年11月23日' if is_hk else 'Nov 23, 2026'} | {source.get('history_close')} | {source.get('history_change')}",
            "web_reader_ref": FG_WEB_REF, "web_line_start": 50, "web_line_end": 56,
            "read_method": "CHATGPT_WEB_OPEN_HISTORICAL_PAGE", "status": "VERIFIED",
            "read_status": "PAGE_CONTENT_READ_SUCCESS", "http_status": None,
        })
    return {
        "report_date": "2026-11-24", "trading_date": data["trading_date"],
        "captured_at_utc": captured, "capture_session": "SYNTHETIC_TEST_ONLY",
        "observations": rows,
    }


def main():
    # 2026-12-16 MOVE regression: enum aliases normalize in code, and a delayed
    # retry remains valid when its program capture time is after target-date US close.
    move_alias = {
        "source_url": "https://www.tradingview.com/symbols/ICE-MOVE/",
        "source_type": "TRADINGVIEW_HISTORICAL_PAGE",
        "read_status": "PAGE_CONTENT_READ_SUCCESS",
        "quote_basis": "LATEST_NON_SESSION_QUOTE_AS_CLOSE",
        "market_session_status": "NON_SESSION_AFTER_US_CLOSE",
        "target_date": "2026-12-16", "observed_date": None,
        "observed_value": "98.12", "observed_change": "-1.2",
        "observed_value_field": "Price", "observed_change_field": "Change %",
        "captured_at_utc": "2026-12-17T21:30:00Z",
    }
    normalize_observation_enums(move_alias)
    assert move_alias["market_session_status"] == "NON_SESSION"
    assert move_alias["market_session_status_raw"] == "NON_SESSION_AFTER_US_CLOSE"
    assert is_move_after_hours_quote(move_alias, "risk", "move")

    # Diagnostic mode must never persist the blanked or screenshot-enriched working Fixture.
    with tempfile.TemporaryDirectory() as tmp:
        diagnostic_path = Path(tmp) / "fixture.json"
        original = b'{"keep":"original"}'
        diagnostic_path.write_bytes(original)
        assert persist_fixture(diagnostic_path, {"changed": True}, no_fixture_write=True) is False
        assert diagnostic_path.read_bytes() == original
        assert persist_fixture(diagnostic_path, {"changed": True}, no_fixture_write=False) is True
        assert json.loads(diagnostic_path.read_text(encoding="utf-8")) == {"changed": True}

    data = json.loads(FIXTURE.read_text(encoding="utf-8"))

    # Read-only regression against the exact submitted 2026-12-16 Observation.
    # These Run artifacts are test inputs and must never be rewritten.
    historical_run = Path("production/runs/TAC-2026-12-16-49647276645")
    historical_fixture_path = historical_run / "stage1-fixture.json"
    historical_observation_path = historical_run / "market-history-web-observations.json"
    if historical_fixture_path.is_file() and historical_observation_path.is_file():
        historical_fixture = json.loads(historical_fixture_path.read_text(encoding="utf-8"))
        historical_bundle = json.loads(historical_observation_path.read_text(encoding="utf-8"))
        # The frozen 2026-12-16 bundle is now more than 24 hours old relative
        # to the current CI clock. Validate its immutable source/date/field
        # evidence as-of a fresh bundle timestamp on a deep copy; do not rewrite
        # the committed Run artifact or weaken the production freshness rule.
        historical_validation_bundle = copy.deepcopy(historical_bundle)
        original_captured_at_utc = historical_bundle["captured_at_utc"]
        historical_validation_bundle["captured_at_utc"] = datetime.now(timezone.utc).isoformat()
        historical_result = validate_bundle(historical_fixture, "2026-12-16", historical_validation_bundle)
        assert historical_bundle["captured_at_utc"] == original_captured_at_utc
        historical_move = next(
            row for row in historical_result["observations"]
            if row["group"] == "risk" and row["name"] == "move"
        )
        assert historical_move["source_type"] == "TRADINGVIEW_HISTORICAL_PAGE"
        assert historical_move["source_role"] == "BACKUP_1"
        assert historical_move["market_session_status_raw"] == "NON_SESSION_AFTER_US_CLOSE"
        assert historical_move["market_session_status"] == "NON_SESSION"
        assert historical_move["status"] == "VERIFIED"
    data["risk"]["move"]["source"]["approved_backup_urls"] = ["https://www.tradingview.com/symbols/ICE-MOVE/"]

    # Investing.com HK's native Traditional Chinese historical table headers
    # must be accepted as screenshot field labels, including the clipped-width
    # single-character High/Low columns shown in mobile captures.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        image_a = root / "hangseng-a.png"
        image_b = root / "hangseng-b.png"
        image_a.write_bytes(b"synthetic investing screenshot A")
        image_b.write_bytes(b"synthetic investing screenshot B")
        hs_source = data["global_markets"]["香港恆生指數"]["source"]
        hs_bundle = {
            "report_date": data["report_date"], "trading_date": data["trading_date"],
            "observations": [{
                "group":"global_markets", "name":"香港恆生指數",
                "data_date":data["trading_date"], "source_url":hs_source["url"],
                "instrument_identity":"Hang Seng Index (香港恆生指數)",
                "captured_at":"2026-11-24T06:38:00+08:00",
                "fields":{
                    "close":{"value":"22,383.74","field_name":"價格","captured_at":"2026-11-24T06:38:00+08:00"},
                    "open":{"value":"22,168.19","field_name":"開市","captured_at":"2026-11-24T06:38:00+08:00"},
                    "high":{"value":"22,436.18","field_name":"高","captured_at":"2026-11-24T06:38:00+08:00"},
                    "low":{"value":"21,998.05","field_name":"低","captured_at":"2026-11-24T06:38:00+08:00"},
                    "change":{"value":"-0.12%","field_name":"升跌率 %","captured_at":"2026-11-24T06:38:00+08:00"},
                },
            }],
        }
        hs_path = root / "hangseng-sidecar.json"
        hs_path.write_text(json.dumps(hs_bundle,ensure_ascii=False),encoding="utf-8")
        loaded_hs = load_screenshot_bundle(hs_path,data,root)
        hs_fields = loaded_hs[("global_markets","香港恆生指數")]["fields"]
        assert set(hs_fields) == {"close","open","high","low","change"}
        assert hs_fields["high"]["field_name"] == "高" and hs_fields["low"]["field_name"] == "低"
        assert hs_fields["change"]["field_name"] == "升跌率 %"
        assert hs_fields["low"]["field_name"] == "低"

    # Screenshot fields, including optional OHLC, must populate the blank Fixture
    # without inheriting stale PRIMARY provenance from a previous observation.
    screenshot_fixture = blank_fixture(copy.deepcopy(data))
    move_screenshot = {
        "group":"risk","name":"move","source_url":data["risk"]["move"]["source"]["url"],
        "data_date":data["trading_date"],"instrument_identity":"Merrill Lynch Option Volatility Estimate (INDEXNYSEGIS: MOVE)",
        "captured_at":"2026-11-26T06:47:00+08:00",
        "fields":{
            "close":{"value":"97.54","field_name":"Price","captured_at":"2026-11-26T06:47:00+08:00"},
            "change":{"value":"-1.32%","field_name":"Change %","captured_at":"2026-11-26T06:47:00+08:00"},
            "open":{"value":"99.32","field_name":"Open","captured_at":"2026-11-26T06:47:00+08:00"},
            "high":{"value":"102.73","field_name":"High","captured_at":"2026-11-26T06:47:00+08:00"},
            "low":{"value":"97.40","field_name":"Low","captured_at":"2026-11-26T06:47:00+08:00"},
        },
    }
    apply_screenshot_values_to_fixture(screenshot_fixture,{("risk","move"):move_screenshot})
    move_source = screenshot_fixture["risk"]["move"]["source"]
    assert move_source["close_value"] == "97.54"
    assert move_source["daily_change_percent"] == "-1.32"
    assert Decimal(move_source["open"]) == Decimal("99.32") and Decimal(move_source["high"]) == Decimal("102.73") and Decimal(move_source["low"]) == Decimal("97.40")
    assert move_source["source_role"] == "PRIMARY"
    screenshot_bundle = make_bundle(screenshot_fixture)
    screenshot_row = next(x for x in screenshot_bundle["observations"] if x["group"]=="risk" and x["name"]=="move")
    screenshot_row.update({
        "status":"VERIFIED","read_status":"USER_PROVIDED_SCREENSHOT_CONFIRMED",
        "read_method":"USER_PROVIDED_SCREENSHOT","provenance":"CURRENT_USER_PROVIDED_SCREENSHOT",
        "source_page_fetched":False,"instrument_identity":move_screenshot["instrument_identity"],
        "instrument_identity_status":"VERIFIED","screenshot_instrument_identity_status":"VERIFIED",
        "field_mapping_status":"VERIFIED","observed_value":"97.54","observed_change":"-1.32",
        "observed_value_field":"Price","observed_change_field":"Change %",
        "field_evidence":{
            key:{"source_type":"USER_PROVIDED_SCREENSHOT","value":value["value"],"field_name":value["field_name"]}
            for key,value in move_screenshot["fields"].items()
        },
    })
    screenshot_populated = populate_fixture(screenshot_fixture,screenshot_bundle)
    screenshot_move_source = screenshot_populated["risk"]["move"]["source"]
    assert screenshot_move_source["verification_status"] == "VERIFIED"
    assert screenshot_move_source["source_role"] == "USER_PROVIDED_SCREENSHOT"
    assert screenshot_move_source["source_page_fetched"] is False
    assert Decimal(screenshot_move_source["open"]) == Decimal("99.32") and Decimal(screenshot_move_source["high"]) == Decimal("102.73") and Decimal(screenshot_move_source["low"]) == Decimal("97.40")
    bundle = make_bundle(data)

    # FGScore may render a valid historical date without a zero-padded day
    # (for example, "As of Dec 1, 2026 UTC"). This must match the ISO target date.
    unpadded_fg_data = copy.deepcopy(data)
    unpadded_fg_data["risk"]["fear_greed"]["source"]["data_date"] = "2026-11-03"
    unpadded_fg_bundle = make_bundle(unpadded_fg_data)
    unpadded_fg_row = next(x for x in unpadded_fg_bundle["observations"]
                           if x["group"] == "risk" and x["name"] == "fear_greed")
    unpadded_fg_row.update({
        "target_date": "2026-11-03",
        "observed_date": "2026-11-03",
        "observed_row_text": "As of Nov 3, 2026 UTC | Now | Score: 35 | Band: Fear",
    })
    unpadded_fg_result = validate_bundle(unpadded_fg_data, "2026-11-24", unpadded_fg_bundle)
    unpadded_fg_normalized = next(x for x in unpadded_fg_result["observations"]
                                  if x["group"] == "risk" and x["name"] == "fear_greed")
    assert unpadded_fg_normalized["observed_date"] == "2026-11-03"

    # FGScore Box Browser fallback retains the source-native Score/Band labels.
    # The page evidence is minimal but fully bound by SHA, URL, title, time and row text.
    fg_box_data = copy.deepcopy(data)
    fg_box_data["risk"]["fear_greed"]["source"]["source_role"] = "BACKUP_1"
    fg_box_bundle = make_bundle(fg_box_data)
    fg_box_row = next(x for x in fg_box_bundle["observations"]
                      if x["group"] == "risk" and x["name"] == "fear_greed")
    fg_box_page_text = "As of Nov 23, 2026 UTC | Now | 32 | — | Fear"
    fg_box_row.update({
        "read_method": "BOX_BROWSER_DIRECT_HISTORICAL_PAGE",
        "source_url": "https://fgscore.com/en/markets/sp500",
        "evidence_source_url": "https://fgscore.com/en/markets/sp500",
        "source_role": "PRIMARY",
        "source_type": "FGSCORE_HISTORICAL_PAGE",
        "page_title": "US stocks · CNN Fear & Greed Index (FGScore)",
        "observed_value_field": "Score",
        "observed_change_field": "Change %",
        "observed_headers": ["Index", "Score", "Band", "As of"],
        "observed_value": 32,
        "observed_change": "Fear",
        "observed_row_text": fg_box_page_text,
        "status": "VERIFIED",
        "read_status": "PAGE_CONTENT_READ_SUCCESS",
        "provenance": "CURRENT_BOX_BROWSER_OBSERVATION",
        "source_page_fetched": True,
        "instrument_identity_status": "VERIFIED",
        "field_mapping_status": "VERIFIED",
        "browser_evidence": {
            "provider": "BOX_BY_SIMULAR",
            "capture_method": "BROWSER_FETCH",
            "page_url": "https://fgscore.com/en/markets/sp500",
            "page_title": "US stocks · CNN Fear & Greed Index (FGScore)",
            "captured_at_utc": fg_box_bundle["captured_at_utc"],
            "page_text": fg_box_page_text,
            "page_text_sha256": __import__("hashlib").sha256(fg_box_page_text.encode("utf-8")).hexdigest(),
            "row_text": fg_box_page_text,
        },
    })
    # make_bundle() emits normalized observation rows without legacy attempts[];
    # the direct browser observation is already fully represented above.
    fg_box_result = validate_bundle(fg_box_data, "2026-11-24", fg_box_bundle)
    fg_box_normalized = next(x for x in fg_box_result["observations"]
                             if x["group"] == "risk" and x["name"] == "fear_greed")
    assert fg_box_normalized["observed_value_field"] == "Score"
    assert fg_box_normalized["observed_change_field"] == "Band"
    assert fg_box_normalized["observed_headers"] == ["Index", "Score", "Band", "As of"]
    assert fg_box_normalized["source_role"] == "BACKUP_1"
    assert fg_box_normalized["observed_change"] == "Fear"

    # An incorrect provider URL or missing native Band header must fail closed.
    missing_band_bundle = copy.deepcopy(fg_box_bundle)
    missing_band = next(x for x in missing_band_bundle["observations"]
                        if x["group"] == "risk" and x["name"] == "fear_greed")
    missing_band["observed_headers"] = ["Index", "Score", "As of"]
    try:
        validate_bundle(fg_box_data, "2026-11-24", missing_band_bundle)
    except ValueError as exc:
        assert "Score and Band headers" in str(exc)
    else:
        raise AssertionError("FGScore backup without a native Band header must fail closed")

    # Per-instrument dates may differ from the shared Run anchor when exchanges
    # have different holiday calendars.
    mixed_data = copy.deepcopy(data)
    mixed_data["global_markets"]["道瓊工業指數"]["source"]["data_date"] = "2026-11-19"
    mixed_bundle = make_bundle(mixed_data)
    dow_row = next(x for x in mixed_bundle["observations"] if x["name"] == "道瓊工業指數")
    dow_row["target_date"] = "2026-11-19"
    dow_row["observed_date"] = "2026-11-19"
    dow_row["observed_row_text"] = f"Nov 19, 2026 | {dow_row['observed_value']} | {dow_row['observed_change']}"
    mixed_result = validate_bundle(mixed_data, "2026-11-24", mixed_bundle)
    mixed_dow = next(x for x in mixed_result["observations"] if x["name"] == "道瓊工業指數")
    assert mixed_dow["target_date"] == "2026-11-19"
    assert mixed_dow["observed_date"] == "2026-11-19"
    assert mixed_result["trading_date"] == mixed_data["trading_date"]

    # A two-pass same-source retry must survive normalization with both attempts
    # and must not be silently rewritten to attempt_count=1 / verification_round=1.
    retry_audit_bundle = copy.deepcopy(bundle)
    retry_row = next(x for x in retry_audit_bundle["observations"] if x["name"] == "道瓊工業指數")
    retry_row["attempts"] = [
        {
            "attempt_number": 1,
            "source_url": retry_row["source_url"],
            "started_at_utc": "2026-11-24T21:00:00Z",
            "finished_at_utc": "2026-11-24T21:00:10Z",
            "read_status": "SOURCE_NO_DATA",
            "observed_date": None,
            "observed_row_text": "Latest visible row: 2026-11-21",
            "web_reader_ref": "FIRST_PASS_REF",
            "web_line_start": 40,
            "web_line_end": 44,
        },
        {
            "attempt_number": 2,
            "source_url": retry_row["source_url"],
            "started_at_utc": "2026-11-24T21:02:00Z",
            "finished_at_utc": "2026-11-24T21:02:10Z",
            "read_status": "PAGE_CONTENT_READ_SUCCESS",
            "observed_date": retry_row["observed_date"],
            "observed_row_text": retry_row["observed_row_text"],
            "web_reader_ref": retry_row["web_reader_ref"],
            "web_line_start": retry_row["web_line_start"],
            "web_line_end": retry_row["web_line_end"],
        },
    ]
    retry_row["attempt_count"] = 2
    retry_row["verification_round"] = 2
    retry_normalized = validate_bundle(data, "2026-11-24", retry_audit_bundle)
    retry_dow = next(x for x in retry_normalized["observations"] if x["name"] == "道瓊工業指數")
    assert retry_dow["attempt_count"] == 2
    assert retry_dow["verification_round"] == 2
    assert len(retry_dow["attempts"]) == 2
    assert retry_dow["attempts"][0]["web_reader_ref"] == "FIRST_PASS_REF"
    assert retry_dow["web_reader_ref"] == retry_dow["attempts"][-1]["web_reader_ref"]
    # The WR allows one initial read plus four fresh retries (five total).
    five_pass_bundle = copy.deepcopy(bundle)
    five_pass_row = next(x for x in five_pass_bundle["observations"] if x["name"] == "道瓊工業指數")
    five_attempts = []
    for attempt_number in range(1, 6):
        final = attempt_number == 5
        five_attempts.append({
            "attempt_number": attempt_number,
            "source_url": five_pass_row["source_url"],
            "started_at_utc": f"2026-11-24T21:0{attempt_number}:00Z",
            "finished_at_utc": f"2026-11-24T21:0{attempt_number}:10Z",
            "read_status": "PAGE_CONTENT_READ_SUCCESS" if final else "SOURCE_NO_DATA",
            "observed_date": five_pass_row["observed_date"] if final else None,
            "observed_row_text": five_pass_row["observed_row_text"] if final else f"Retry {attempt_number}: target row not yet published",
            "web_reader_ref": five_pass_row["web_reader_ref"] if final else f"RETRY_{attempt_number}_REF",
            "web_line_start": five_pass_row["web_line_start"] if final else 40 + attempt_number,
            "web_line_end": five_pass_row["web_line_end"] if final else 44 + attempt_number,
        })
    five_pass_row["attempts"] = five_attempts
    five_pass_row["attempt_count"] = 5
    five_pass_row["verification_round"] = 5
    five_normalized = validate_bundle(data, "2026-11-24", five_pass_bundle)
    five_dow = next(x for x in five_normalized["observations"] if x["name"] == "道瓊工業指數")
    assert five_dow["attempt_count"] == 5
    assert five_dow["verification_round"] == 5
    assert len(five_dow["attempts"]) == 5
    assert five_dow["web_reader_ref"] == five_dow["attempts"][-1]["web_reader_ref"]

    # The literal Chinese Investing.com labels visible in screenshots are valid
    # source headers and must not be rejected by the screenshot-only path.
    screenshot_bundle = copy.deepcopy(bundle)
    screenshot_row = next(x for x in screenshot_bundle["observations"] if x["name"] == "道瓊工業指數")
    screenshot_row.update({
        "source_type": "USER_PROVIDED_SCREENSHOT",
        "source_role": "USER_SCREENSHOT",
        "read_method": "USER_PROVIDED_SCREENSHOT",
        "target_date": screenshot_row["target_date"],
        "observed_date": screenshot_row["target_date"],
        "instrument_identity": "Dow Jones Industrial Average (DJI)",
        "screenshot_fields": {
            "close": {"value": screenshot_row["observed_value"], "field_name": "價格"},
            "change_percent": {"value": screenshot_row["observed_change"], "field_name": "升跌率 %"},
        },
    })
    screenshot_normalized = validate_bundle(data, "2026-11-24", screenshot_bundle)
    screenshot_dow = next(x for x in screenshot_normalized["observations"] if x["name"] == "道瓊工業指數")
    assert screenshot_dow["read_method"] == "USER_PROVIDED_SCREENSHOT"
    assert screenshot_dow["screenshot_fields"]["close"]["field_name"] == "價格"

    # A delayed retry may replace only MOVE; the other 43 frozen observations
    # must remain byte-for-byte equivalent after canonical JSON serialization.
    pending_base = copy.deepcopy(bundle)
    pending_move = next(x for x in pending_base["observations"] if x["group"]=="risk" and x["name"]=="move")
    pending_move.update({"status":"SOURCE_UPDATE_PENDING","read_status":"SOURCE_UPDATE_PENDING",
                         "observed_date":None,"observed_value":None,"observed_change":None})
    retry_move = copy.deepcopy(pending_move)
    retry_move.update({
        "status":"VERIFIED","read_status":"PAGE_CONTENT_READ_SUCCESS",
        "observed_date":data["trading_date"],"observed_value":"97.54","observed_change":"-1.32",
        "instrument_identity_status":"VERIFIED","field_mapping_status":"VERIFIED",
        "source_page_fetched":True,"finished_at_tw":"2026-11-24T07:30:00+08:00",
    })
    retry_bundle = {"report_date":bundle["report_date"],"trading_date":bundle["trading_date"],"observations":[retry_move]}
    merged_retry = merge_move_retry_observation(pending_base,retry_bundle)
    before_non_move = {(x["group"],x["name"]):json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"))
                       for x in pending_base["observations"] if (x["group"],x["name"]) != ("risk","move")}
    after_non_move = {(x["group"],x["name"]):json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"))
                      for x in merged_retry["observations"] if (x["group"],x["name"]) != ("risk","move")}
    assert before_non_move == after_non_move
    assert merged_retry["prior_observation_reused_count"] == 43
    assert merged_retry["move_delayed_retry"]["non_move_observations_unchanged"] is True
    assert merged_retry["source_pages_fetched_this_run"] is False
    assert next(x for x in merged_retry["observations"] if x["group"]=="risk" and x["name"]=="move")["observed_value"] == "97.54"

    still_pending_retry = copy.deepcopy(retry_move)
    still_pending_retry.update({"status":"SOURCE_UPDATE_PENDING","read_status":"SOURCE_UPDATE_PENDING",
                                "observed_date":None,"observed_value":None,"observed_change":None})
    pending_merged = merge_move_retry_observation(
        pending_base,{"report_date":bundle["report_date"],"trading_date":bundle["trading_date"],"observations":[still_pending_retry]})
    pending_merged_move = next(x for x in pending_merged["observations"] if x["group"]=="risk" and x["name"]=="move")
    assert pending_merged_move["observed_value"] is None and pending_merged_move["observed_change"] is None
    assert pending_merged_move["status"] == "SOURCE_UPDATE_PENDING"
    # TOOL_READ_FAILURE is a valid per-row outcome for every market instrument,
    # not a MOVE-only special case; unavailable page evidence stays non-numeric.
    tool_failure_bundle = copy.deepcopy(bundle)
    failed_row = tool_failure_bundle["observations"][0]
    failed_row.update({
        "read_status": "TOOL_READ_FAILURE",
        "status": "TOOL_READ_FAILURE",
        "observed_date": None,
        "page_title": "",
        "instrument_identity": "",
        "observed_value": None,
        "observed_change": None,
        "observed_value_field": None,
        "observed_change_field": None,
        "observed_headers": [],
        "observed_row_text": "",
        "web_reader_ref": None,
        "web_line_start": None,
        "web_line_end": None,
    })
    tool_failure_result = validate_bundle(data, "2026-11-24", tool_failure_bundle)
    failed_normalized = next(
        row for row in tool_failure_result["observations"]
        if (row["group"], row["name"]) == (failed_row["group"], failed_row["name"])
    )
    assert failed_normalized["read_status"] == "TOOL_READ_FAILURE"
    assert failed_normalized["status"] == "OBSERVED_PENDING_VALIDATION"
    assert failed_normalized["source_page_fetched"] is False
    assert failed_normalized["observed_value"] is None and failed_normalized["observed_change"] is None

    result = validate_bundle(data, "2026-11-24", bundle)
    assert len(result["observations"]) == 44
    assert result["verified_count"] == 43
    assert result["status_counts"].get("OBSERVED_PENDING_VALIDATION") == 1
    assert result["prior_observation_reused_count"] == 0
    assert result["displayed_values_independently_reconciled"] is False

    # The same direct observations must also populate a zero-value market input;
    # they must not be compared against stale numeric values from the base fixture.
    blank_data = blank_fixture(copy.deepcopy(data))
    blank_result = validate_bundle(blank_data, "2026-11-24", bundle)
    assert blank_result["verified_count"] == 43
    assert blank_result["status_counts"].get("OBSERVED_PENDING_VALIDATION") == 1
    blank_fear_greed = next(x for x in blank_result["observations"]
                             if x["group"] == "risk" and x["name"] == "fear_greed")
    assert blank_fear_greed["preexisting_value_comparison"] == "NOT_PERFORMED_BLANK_INPUT"
    assert blank_fear_greed["display_value_match"] is True

    # Regression: a successful current-run page quote stored in legacy
    # unreconciled fields must be adopted directly in the blank-first Run.
    legacy_bundle = copy.deepcopy(bundle)
    legacy_row = next(x for x in legacy_bundle["observations"]
                      if x["group"] == "global_markets" and x["name"] == "道瓊工業指數")
    legacy_value = legacy_row.pop("observed_value")
    legacy_change = legacy_row.pop("observed_change")
    legacy_row["observed_unreconciled_value"] = legacy_value
    legacy_row["observed_unreconciled_change"] = legacy_change
    legacy_row["status"] = "PENDING_HANDOFF_BASELINE_RECONCILIATION"
    legacy_row["source_page_fetched"] = True
    legacy_row["instrument_identity_status"] = "VERIFIED"
    legacy_row["field_mapping_status"] = "VERIFIED"
    # Use a fresh blank fixture for the independent legacy-field adoption check;
    # earlier normalization calls may enrich their input fixture in-place.
    legacy_blank_data = blank_fixture(copy.deepcopy(data))
    adopted = validate_bundle(legacy_blank_data, "2026-11-24", legacy_bundle)
    adopted_row = next(x for x in adopted["observations"]
                       if x["group"] == "global_markets" and x["name"] == "道瓊工業指數")
    assert adopted_row["status"] == "VERIFIED"
    assert adopted_row["observed_value"] == legacy_value
    assert adopted_row["observed_change"] == legacy_change
    assert adopted_row["preexisting_value_comparison"] == "NOT_PERFORMED_BLANK_INPUT"

    populated_blank = populate_fixture(blank_data, blank_result)
    assert populated_blank["stage2_market_bootstrap"]["preexisting_market_values_used"] is False
    assert populated_blank["stage2_market_bootstrap"]["verified_count"] == 43
    assert populated_blank["global_markets"]["日經225"]["source"]["verification_status"] == "CLOSED"
    assert populated_blank["global_markets"]["日經225"]["display"] == "-" and populated_blank["global_markets"]["日經225"]["change_display"] == "休市"

    # MOVE may be pending publication at the early capture cutoff. It must stay blank,
    # while the other 43 rows remain independently processed.
    move_pending_bundle = copy.deepcopy(bundle)
    move_pending = next(x for x in move_pending_bundle["observations"]
                        if x["group"] == "risk" and x["name"] == "move")
    move_pending.update({
        "read_status": "SOURCE_UPDATE_PENDING",
        "observed_date": None,
        "observed_value": None,
        "observed_change": None,
        "observed_row_text": "Investing.com historical page was readable; target session row not yet posted.",
    })
    move_pending_result = validate_bundle(blank_data, "2026-11-24", move_pending_bundle)
    assert move_pending_result["verified_count"] == 42
    assert move_pending_result["status_counts"].get("OBSERVED_PENDING_VALIDATION") == 2
    move_pending_normalized = next(x for x in move_pending_result["observations"]
                                    if x["group"] == "risk" and x["name"] == "move")
    assert move_pending_normalized["read_status"] == "SOURCE_UPDATE_PENDING"
    pending_fixture = populate_fixture(blank_data, move_pending_result)
    assert pending_fixture["risk"]["move"]["display"] == "待確認"
    assert pending_fixture["risk"]["move"]["change_display"] == "待確認"
    assert pending_fixture["risk"]["move"]["source"].get("close_value") is None
    assert pending_fixture["risk"]["move"]["source"]["verification_status"] == "PENDING"

    # SOURCE_NO_DATA means the page was readable but no target-date quote
    # existed. It must not be rejected merely because there is no usable field
    # mapping; the evidence/date/identity checks and null-value rule still apply.
    no_data_bundle = copy.deepcopy(bundle)
    no_data_row = next(x for x in no_data_bundle["observations"]
                       if x["group"] == "global_markets" and x["name"] == "道瓊工業指數")
    no_data_row.update({
        "read_status": "SOURCE_NO_DATA",
        "status": "SOURCE_NO_DATA",
        "observed_date": None,
        "observed_value": None,
        "observed_change": None,
        "observed_value_field": "Last / Price",
        "observed_change_field": "Change %",
        "observed_headers": ["Date", "Open", "High", "Low"],
        "observed_row_text": "Historical page loaded; latest dated row is 2026-11-20; target date 2026-11-23 is not present.",
        "source_page_fetched": True,
        "instrument_identity_status": "VERIFIED",
    })
    no_data_result = validate_bundle(data, "2026-11-24", no_data_bundle)
    no_data_normalized = next(x for x in no_data_result["observations"]
                              if x["group"] == "global_markets" and x["name"] == "道瓊工業指數")
    assert no_data_normalized["read_status"] == "SOURCE_NO_DATA"
    assert no_data_normalized["observed_value"] is None
    assert no_data_normalized["observed_change"] is None
    assert no_data_normalized["status"] == "OBSERVED_PENDING_VALIDATION"

    # A no-data declaration cannot be used to smuggle in a numeric quote.
    forged_no_data = copy.deepcopy(no_data_bundle)
    forged_row = next(x for x in forged_no_data["observations"]
                      if x["group"] == "global_markets" and x["name"] == "道瓊工業指數")
    forged_row["observed_value"] = "123.45"
    # Keep field mapping valid so this assertion reaches the explicit
    # SOURCE_NO_DATA numeric-value prohibition rather than failing earlier
    # on the independent quote-mapping guard.
    forged_row["observed_value_field"] = "Price"
    forged_row["observed_change_field"] = "Change %"
    forged_row["observed_headers"] = ["Date", "Price", "Open", "High", "Low", "Change %"]
    try:
        validate_bundle(data, "2026-11-24", forged_no_data)
    except ValueError as exc:
        assert "cannot carry numeric observations" in str(exc)
    else:
        raise AssertionError("SOURCE_NO_DATA with a numeric quote must fail closed")

    # MOVE may use only the exact approved TradingView ICE:MOVE backup after
    # a cited same-date Investing.com primary failure/no-row observation.
    move_tv_bundle = copy.deepcopy(bundle)
    move_tv_row = next(x for x in move_tv_bundle["observations"]
                       if x["group"] == "risk" and x["name"] == "move")
    tv_url = "https://www.tradingview.com/symbols/ICE-MOVE/"
    primary_url = data["risk"]["move"]["source"]["url"]
    move_tv_row.update({
        "source_url": tv_url,
        "evidence_source_url": tv_url,
        "source_role": "BACKUP_1",
        "source_type": "TRADINGVIEW_HISTORICAL_PAGE",
        "page_title": "ICE BofAML U.S. Bond Market Option Volatility Estimate Index — ICE:MOVE Index Chart — TradingView",
        "instrument_identity": "ICE BofAML U.S. Bond Market Option Volatility Estimate Index",
        "observed_row_text": f"{move_tv_row['target_date']} | {move_tv_row['observed_value']} | {move_tv_row['observed_change']}",
        "observed_headers": ["Date", "Price", "Change %"],
        "observed_value_field": "Price",
        "observed_change_field": "Change %",
        "primary_attempt": {
            "source_url": primary_url,
            "target_date": move_tv_row["target_date"],
            "read_status": "TOOL_READ_FAILURE",
            "source_page_fetched": False,
            "observed_date": None,
            "observed_value": None,
            "observed_change": None,
            "web_reader_ref": "INVESTING_MOVE_PRIMARY_FAILURE_TEST",
            "web_line_start": 20,
            "web_line_end": 25,
        },
    })
    move_tv_result = validate_bundle(blank_data, "2026-11-24", move_tv_bundle)
    move_tv_normalized = next(x for x in move_tv_result["observations"]
                              if x["group"] == "risk" and x["name"] == "move")
    assert move_tv_normalized["status"] == "VERIFIED"
    assert move_tv_normalized["source_role"] == "BACKUP_1"
    assert move_tv_normalized["field_evidence"]["close"]["source_type"] == "TRADINGVIEW_HISTORICAL_PAGE"
    assert move_tv_normalized["field_evidence"]["change"]["source_type"] == "TRADINGVIEW_HISTORICAL_PAGE"
    tv_populated = populate_fixture(copy.deepcopy(blank_data), move_tv_result)
    tv_source = tv_populated["risk"]["move"]["source"]
    assert tv_source["verification_status"] == "BACKUP_VERIFIED"
    assert tv_source["source_role"] == "PRIMARY"
    assert tv_source["verified_source_role"] == "BACKUP_1"
    assert tv_source["verified_source_name"] == "TradingView ICE:MOVE"
    assert tv_source["verified_source_url"] == tv_url
    assert tv_source["url"] == primary_url

    # A directly read TradingView latest quote is accepted as the most recent
    # completed-session close when captured outside market hours, even without
    # a date printed beside the quote. The inferred session date is explicit.
    undated_tv_bundle = copy.deepcopy(move_tv_bundle)
    undated_tv_row = next(x for x in undated_tv_bundle["observations"]
                          if x["group"] == "risk" and x["name"] == "move")
    undated_tv_row.update({
        "observed_date": None,
        "observed_value": 89.4279,
        "observed_change": -1.24,
        "observed_row_text": "Last: 89.4279 | Previous close: 90.5481 | Change %: -1.24%",
        "observed_headers": ["Last", "Previous close", "Change %"],
        "observed_value_field": "Last",
        "quote_basis": "LATEST_NON_SESSION_QUOTE_AS_CLOSE",
        "market_session_status": "NON_SESSION",
        "web_reader_ref": "TRADINGVIEW_MOVE_AFTER_HOURS_TEST",
        "attempts": [{
            "attempt_number": 1, "source_url": tv_url,
            "started_at_utc": "2026-11-23T21:15:00Z",
            "finished_at_utc": "2026-11-23T21:17:00Z",
            "read_status": "PAGE_CONTENT_READ_SUCCESS", "observed_date": None,
            "web_reader_ref": "TRADINGVIEW_MOVE_AFTER_HOURS_TEST",
        }],
    })
    undated_tv_result = validate_bundle(blank_data, "2026-11-24", undated_tv_bundle)
    undated_tv_normalized = next(x for x in undated_tv_result["observations"]
                                 if x["group"] == "risk" and x["name"] == "move")
    assert undated_tv_normalized["status"] == "VERIFIED"
    assert undated_tv_normalized["observed_date"] == undated_tv_normalized["target_date"]
    assert undated_tv_normalized["observed_date_basis"] == "INFERRED_FROM_LATEST_NON_SESSION_QUOTE"
    assert undated_tv_normalized["quote_basis"] == "LATEST_NON_SESSION_QUOTE_AS_CLOSE"
    undated_tv_populated = populate_fixture(copy.deepcopy(blank_data), undated_tv_result)
    undated_manifest = build_manifest(
        undated_tv_populated, "2026-11-24", {("risk", "move"): undated_tv_normalized}
    )
    undated_manifest_move = next(row for row in undated_manifest["rows"]
                                 if row["group"] == "risk" and row["name"] == "move")
    assert undated_manifest_move["verification_status"] == "BACKUP_VERIFIED"
    assert undated_manifest_move["browser_observation_record"]["quote_basis"] == "LATEST_NON_SESSION_QUOTE_AS_CLOSE"
    assert undated_manifest_move["browser_observation_record"]["observed_date_basis"] == "INFERRED_FROM_LATEST_NON_SESSION_QUOTE"

    invalid_undated_bundle = copy.deepcopy(undated_tv_bundle)
    invalid_undated_move = next(x for x in invalid_undated_bundle["observations"]
                                if x["group"] == "risk" and x["name"] == "move")
    invalid_undated_move.pop("quote_basis")
    try:
        validate_bundle(blank_data, "2026-11-24", invalid_undated_bundle)
    except ValueError as exc:
        assert "observed date mismatch" in str(exc)
    else:
        raise AssertionError("Undated in-session or unclassified MOVE quote must not be accepted as a close")
    # Unstructured or premature alternate-source claims remain rejected.
    for invalid_fields in (
        {"source_url": tv_url},
        {"attempt_url": tv_url},
        {"evidence_source_url": tv_url},
        {"source_role": "BACKUP_1"},
    ):
        invalid_bundle = copy.deepcopy(bundle)
        invalid_move = next(x for x in invalid_bundle["observations"]
                            if x["group"] == "risk" and x["name"] == "move")
        invalid_move.update(invalid_fields)
        try:
            validate_bundle(blank_data, "2026-11-24", invalid_bundle)
        except ValueError as exc:
            assert "move" in str(exc).casefold()
        else:
            raise AssertionError(f"Unapproved or premature MOVE alternate-source evidence was accepted: {invalid_fields}")

    # Exercise the exact production CLI path: blank the supplied fixture, validate the
    # date-matched direct page bundle, and write only current observations back in place.
    with tempfile.TemporaryDirectory() as tmp:
        data_path=Path(tmp)/"report-data.json"
        bundle_path=Path(tmp)/"web-observations.json"
        cnn_path=Path(tmp)/"cnn-observations.json"
        output_path=Path(tmp)/"normalized-observations.json"
        data_path.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
        bundle_path.write_text(json.dumps(bundle,ensure_ascii=False),encoding="utf-8")
        cnn_path.write_text('{"observations":[]}',encoding="utf-8")
        argv=["validate_chatgpt_web_observations.py","--data",str(data_path),
              "--report-date","2026-11-24","--input",str(bundle_path),
              "--cnn-observation",str(cnn_path),"--output",str(output_path)]
        with patch.object(sys,"argv",argv):
            validator_main()
        written=json.loads(data_path.read_text(encoding="utf-8"))
        normalized=json.loads(output_path.read_text(encoding="utf-8"))
        assert written["stage2_market_bootstrap"]["preexisting_market_values_used"] is False
        assert written["stage2_market_bootstrap"]["verified_count"] == 43
        assert len(normalized["observations"]) == 44
        assert written["global_markets"]["日經225"]["source"]["verification_status"] == "CLOSED"

    # CNN Business current dashboard is the official primary source; no API endpoint is accepted.
    cnn_official = copy.deepcopy(bundle)
    cnn_fg = next(x for x in cnn_official["observations"] if x["group"] == "risk" and x["name"] == "fear_greed")
    fg_source = data["risk"]["fear_greed"]["source"]
    official_score = fg_source.get("source_score_value")
    official_band = fg_source.get("source_band") or fg_source.get("band")
    cnn_fg.update({
        "read_method": "CNN_OFFICIAL_CURRENT_DASHBOARD",
        "source_url": fg_source["approved_primary_urls"][0],
        "source_role": "PRIMARY",
        "page_title": "CNN Business Fear & Greed Index",
        "instrument_identity": "CNN Fear & Greed Index",
        "observed_value": official_score,
        "observed_change": official_band,
        "observed_value_field": "Current Score",
        "observed_change_field": "Current Band",
        "observed_headers": ["Current Score", "Current Band"],
        "observed_row_text": f"2026-11-23 | Current CNN score {official_score} | {official_band}",
        "source_timestamp_utc": "2026-11-23T23:00:00Z",
        "web_reader_ref": "CNN_TEST_REF",
        "web_line_start": 5,
        "web_line_end": 10,
        "observed_date": fg_source.get("data_date"),
        "read_status": "PAGE_CONTENT_READ_SUCCESS",
        "source_page_fetched": True,
        "status": "VERIFIED",
        "http_status": None,
    })
    cnn_result = validate_bundle(data, "2026-11-24", cnn_official)
    assert cnn_result["verified_count"] == 43
    assert cnn_result["status_counts"].get("OBSERVED_PENDING_VALIDATION") == 1
    cnn_row = next(x for x in cnn_result["observations"] if x["group"] == "risk" and x["name"] == "fear_greed")
    assert cnn_row["raw_source_value_match"] is True

    wrong_cnn_raw = copy.deepcopy(cnn_official)
    wrong_cnn_fg = next(x for x in wrong_cnn_raw["observations"] if x["group"] == "risk" and x["name"] == "fear_greed")
    wrong_cnn_fg["observed_value"] = str(float(official_score) + 1)
    wrong_cnn_result = validate_bundle(data, "2026-11-24", wrong_cnn_raw)
    assert wrong_cnn_result["verified_count"] == 42
    assert wrong_cnn_result["status_counts"].get("OBSERVED_PENDING_VALIDATION") == 2

    # A same-report-day historical close observation remains reusable after delayed orchestration.
    delayed = copy.deepcopy(bundle)
    delayed["captured_at_utc"] = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
    delayed_result = validate_bundle(data, "2026-11-24", delayed)
    assert len(delayed_result["observations"]) == 44

    wrong_value = copy.deepcopy(bundle)
    first_verified = next(x for x in wrong_value["observations"] if x["read_status"] == "PAGE_CONTENT_READ_SUCCESS" and x["group"] != "risk")
    first_verified["observed_value"] = "0"
    partial = validate_bundle(data, "2026-11-24", wrong_value)
    assert partial["verified_count"] == 42
    assert partial["status_counts"].get("OBSERVED_PENDING_VALIDATION") == 2

    wrong_url = copy.deepcopy(bundle)
    wrong_url["observations"][0]["source_url"] += "?wrong=1"
    try:
        validate_bundle(data, "2026-11-24", wrong_url)
    except ValueError as exc:
        assert "source URL" in str(exc)
    else:
        raise AssertionError("wrong source URL must be rejected")

    stale = copy.deepcopy(bundle)
    stale["captured_at_utc"] = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    try:
        validate_bundle(data, "2026-11-24", stale)
    except ValueError as exc:
        assert "stale" in str(exc)
    else:
        raise AssertionError("stale web evidence must be rejected")

    missing = copy.deepcopy(bundle)
    missing["observations"].pop()
    try:
        validate_bundle(data, "2026-11-24", missing)
    except ValueError as exc:
        assert "44 unique" in str(exc)
    else:
        raise AssertionError("missing source observation must be rejected")

    # 2026-11-27 rerun regression: Stage 1 must build a fresh blank-first
    # fixture for the Thanksgiving trading date. Real browser observations are
    # operator input and must never be checked into source-controlled test data.
    from create_run_fixture import build as build_run_fixture
    run_1127 = build_run_fixture(datetime(2026, 11, 27).date(), "TAC-2026-11-27-BUNDLE-TEST")
    data_1127 = run_1127["market_fixture"]
    assert data_1127["report_date"] == "2026-11-27"
    assert data_1127["trading_date"] == "2026-11-26"
    assert len(data_1127["global_markets"]) + len(data_1127["bonds"]) + len(data_1127["fx"]) + len(data_1127["energy"]) + len(data_1127["metals"]) + len(data_1127["risk"]) + len(data_1127["sectors"]) == 44
    for group in ("global_markets", "bonds", "fx", "energy", "metals", "risk"):
        for item in data_1127[group].values():
            assert item["source"]["data_date"] == "2026-11-26"
            assert item.get("display") == "待擷取"
    for source in data_1127["sector_sources"].values():
        assert source["data_date"] == "2026-11-26"
    assert data_1127["risk"]["move"]["source"]["verification_status"] == "PENDING"
    assert data_1127["risk"]["move"]["source"].get("close_value") is None


    # The Main workflow explicitly executes this script. Keep the Box browser
    # unit and 44-row integration suites reachable here without changing the
    # protected production workflow definition.
    import unittest
    box_tests_dir = str(Path(__file__).resolve().parent / "tests")
    if box_tests_dir not in sys.path:
        sys.path.insert(0, box_tests_dir)
    from test_box_browser_evidence import BoxBrowserEvidenceTests
    from test_box_44_integration import Box44IntegrationTests
    box_suite = unittest.TestSuite()
    box_suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(BoxBrowserEvidenceTests))
    box_suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(Box44IntegrationTests))
    box_result = unittest.TextTestRunner(verbosity=2).run(box_suite)
    if not box_result.wasSuccessful():
        raise AssertionError("Box browser evidence / 44-row integration tests failed")

    print("PASS: 2026-11-27 rerun Stage 1 fixture is blank-first and bound to 2026-11-26")
    print("PASS: no prior market values are carried into the rerun fixture")
    print("PASS: CNN Business current dashboard is the official primary source; FGScore remains a separately pinned backup")
    print("PASS: wrong URL, stale capture, missing rows and numeric mismatches cannot pass")


if __name__ == "__main__":
    main()
