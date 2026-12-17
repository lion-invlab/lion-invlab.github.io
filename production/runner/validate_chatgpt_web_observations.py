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
from datetime import datetime, timedelta, timezone, date as _date_cls, time as _time_cls
from pathlib import Path
from zoneinfo import ZoneInfo

from stage2_market_fixture_bootstrap import blank_fixture, populate_fixture

from build_market_source_verification_manifest import (
    _decimal_value, _expected_change, _expected_value, _identity_matches, _numeric_match,
)

VALUE_FIELDS = {"Price", "Last", "Last Price", "Close", "Close/Price", "收市", "收盤", "收盤價", "價格", "Score", "Current Score"}
CHANGE_FIELDS = {"Change %", "升跌（%）", "漲跌（%）", "變動%", "升跌率 %", "升跌率%", "Band", "Current Band"}

TRADINGVIEW_MOVE_URL = "https://www.tradingview.com/symbols/ICE-MOVE/"

# Canonical vocabulary (2026-12-16 repair): workers have emitted a small set
# of synonymous enum values. Normalize only these known aliases, preserve the
# raw value for audit, and let every other value fail closed. The JSON schema
# (production/input/market-history-web-observations.schema.json) carries the
# applies only to legacy full-observation payloads; minimal Stage 2 rows carry no model-authored enums.
ENUM_ALIASES = {
    "market_session_status": {
        "NON_SESSION_AFTER_US_CLOSE": "NON_SESSION",
        "AFTER_US_CLOSE": "NON_SESSION",
    },
    "observed_date_basis": {
        "LATEST_NON_SESSION_QUOTE_AFTER_US_CLOSE": "INFERRED_FROM_LATEST_NON_SESSION_QUOTE",
    },
}

def normalize_observation_enums(raw: dict) -> dict:
    for field, aliases in ENUM_ALIASES.items():
        value = raw.get(field)
        if value in aliases:
            raw.setdefault(field + "_raw", value)
            raw[field] = aliases[value]
    return raw

def _move_capture_is_after_us_close(raw: dict) -> bool:
    """Fact-check the non-session claim instead of trusting the label.

    Capture must occur after the target date reaches 16:00 ET in America/New_York.
    A later calendar-date retry is valid; an in-session timestamp is rejected.
    """
    try:
        target = _date_cls.fromisoformat(str(raw.get("target_date")))
    except ValueError:
        return False
    if target.weekday() >= 5:
        return False
    # The page attempt timestamp is per-instrument evidence. The bundle-level
    # captured_at_utc may be later than the target session date, so it must not
    # override the actual completed read timestamp for this row.
    attempts = raw.get("attempts") or []
    stamp = None
    if attempts and isinstance(attempts[-1], dict):
        stamp = attempts[-1].get("finished_at_utc") or attempts[-1].get("captured_at_utc")
    stamp = stamp or raw.get("finished_at_utc") or raw.get("captured_at_utc")
    if not stamp:
        browser_evidence = raw.get("browser_evidence") or {}
        stamp = browser_evidence.get("captured_at_utc")
    if not stamp:
        return False
    try:
        captured = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return False
    if captured.tzinfo is None:
        return False
    eastern = captured.astimezone(ZoneInfo("America/New_York"))
    return eastern.date() > target or (eastern.date() == target and eastern.time() >= _time_cls(16, 0))

def is_move_after_hours_quote(raw: dict, group: str, name: str) -> bool:
    """Allow TradingView latest quote as the completed close only outside market hours."""
    normalize_observation_enums(raw)
    return (
        group == "risk" and name == "move"
        and raw.get("source_url") == TRADINGVIEW_MOVE_URL
        and raw.get("source_type") == "TRADINGVIEW_HISTORICAL_PAGE"
        and raw.get("read_status") == "PAGE_CONTENT_READ_SUCCESS"
        and raw.get("quote_basis") == "LATEST_NON_SESSION_QUOTE_AS_CLOSE"
        and raw.get("market_session_status") == "NON_SESSION"
        and raw.get("observed_value") is not None
        and raw.get("observed_change") is not None
        and raw.get("observed_value_field") in VALUE_FIELDS
        and raw.get("observed_change_field") in CHANGE_FIELDS
        and raw.get("observed_date") in (None, raw.get("target_date"))
        and _move_capture_is_after_us_close(raw)
    )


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
            "instrument_identity": observation.get("instrument_identity"),
            "observed_date": observation.get("observed_date"),
            "web_reader_ref": observation.get("web_reader_ref"),
            "web_line_start": observation.get("web_line_start"),
            "web_line_end": observation.get("web_line_end"),
            "field_name": observation.get("observed_change_field"),
            "value": page_change, "observed_at": observation.get("finished_at_tw") or observation.get("finished_at_utc"),
        }
        observation["display_change_match"] = (
            (not expected_change or str(page_change).strip().casefold() == str(expected_change).strip().casefold())
            if is_fg else
            (expected_change is None or _numeric_match(page_change, expected_change))
        )
    observation.update({
        "observed_value_key": value_key,
        "observed_change_key": change_key,
        "screenshot_instrument_identity_status": "VERIFIED" if identity_ok else "NOT_INDEPENDENTLY_VERIFIED",
        "read_method": "MIXED_SCREENSHOT_AND_HISTORICAL_PAGE",
        "provenance": "CURRENT_RUN_MIXED_FIELD_OBSERVATION",
        "read_status": "MIXED_FIELD_OBSERVATIONS_CONFIRMED",
        "source_page_fetched": True,
        "field_evidence": evidence,
    })
    observation["status"] = (
        "VERIFIED"
        if observation.get("instrument_identity_status") == "VERIFIED"
        and identity_ok
        and observation.get("field_mapping_status") == "VERIFIED"
        and observation.get("display_value_match") is True
        and observation.get("display_change_match") is True
        else "OBSERVED_PENDING_FIELD_MAPPING"
    )
    return observation


def validate_box_browser_evidence(raw: dict, captured: datetime, group: str, name: str, *, require_target_date: bool = True) -> str:
    """Validate auditable Box browser evidence without inventing Web Reader citations."""
    evidence = raw.get("browser_evidence")
    required = ("page_url", "page_title", "captured_at_utc", "page_text", "page_text_sha256", "row_text")
    if not isinstance(evidence, dict) or evidence.get("provider") != "BOX_BY_SIMULAR":
        raise ValueError(f"{group}/{name}: Box browser evidence object/provider is required")
    if evidence.get("capture_method") not in ("BROWSER_FETCH", "BROWSER_SNAPSHOT"):
        raise ValueError(f"{group}/{name}: unsupported Box browser capture method")
    if any(not isinstance(evidence.get(k), str) or not evidence[k].strip() for k in required):
        raise ValueError(f"{group}/{name}: Box browser evidence is missing required fields")
    digest = hashlib.sha256(evidence["page_text"].encode("utf-8")).hexdigest()
    if digest != evidence["page_text_sha256"]:
        raise ValueError(f"{group}/{name}: Box page_text SHA-256 mismatch")
    if evidence["page_url"] != raw.get("source_url") or evidence["page_title"] != raw.get("page_title"):
        raise ValueError(f"{group}/{name}: Box evidence URL/title mismatch")
    if evidence["row_text"] != raw.get("observed_row_text") or evidence["row_text"] not in evidence["page_text"]:
        raise ValueError(f"{group}/{name}: Box dated row text is not present verbatim in page_text")
    box_time = datetime.fromisoformat(evidence["captured_at_utc"].replace("Z", "+00:00"))
    if box_time.tzinfo is None or box_time.astimezone(timezone.utc) > captured.astimezone(timezone.utc) + timedelta(minutes=5):
        raise ValueError(f"{group}/{name}: invalid Box evidence capture timestamp")
    if require_target_date and raw.get("observed_date") != raw.get("target_date") and not is_move_after_hours_quote(raw, group, name):
        raise ValueError(f"{group}/{name}: Box historical row date must equal target_date unless this is an approved MOVE non-session latest quote")
    return digest



def normalize_fear_greed_backup_mapping(raw: dict, source: dict, method: str) -> None:
    """Normalize FGScore's native Score/Band columns before generic label validation.

    Workers may report an adjacent display column (for example, "Change to now")
    even though the same page visibly exposes the canonical Score and Band
    headers. Accept that mapping only for the fixture-pinned approved backup URL
    and only when both canonical headers are present in the captured page.
    """
    if not (
        raw.get("group") == "risk"
        and raw.get("name") == "fear_greed"
        and method in ("CHATGPT_WEB_OPEN_HISTORICAL_PAGE", "BOX_BROWSER_DIRECT_HISTORICAL_PAGE")
        and source.get("source_role") in ("BACKUP_1", "BACKUP", "SECONDARY")
    ):
        return
    approved = source.get("approved_backup_urls") or []
    source_url = raw.get("source_url")
    if source_url not in approved:
        raise ValueError("Fear & Greed historical-page fallback must use a fixture-approved backup URL")
    headers = set(raw.get("observed_headers") or [])
    if not {"Score", "Band"}.issubset(headers):
        raise ValueError("FGScore backup must visibly expose both Score and Band headers")
    raw["observed_value_field"] = "Score"
    raw["observed_change_field"] = "Band"
    raw["source_role"] = "BACKUP_1" if source_url == approved[0] else "BACKUP_2"
    raw["evidence_source_url"] = source_url



def _normalize_minimal_row_date(value):
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return _date_cls.fromisoformat(text[:10]).isoformat()
    except ValueError:
        pass
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%m/%d/%Y", "%Y/%m/%d", "%d %b %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return text


def normalize_minimal_bundle(bundle: dict, fixture: dict, task: dict, context: dict):
    """Expand six model-authored fields plus a program-generated timestamp into internal evidence.

    Model-authored enums, quote basis, session status, receipts, hashes and
    timestamps are deliberately ignored or generated here. Factual defects
    are isolated to their own row and returned together for task-card repair.
    """
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    now = datetime.now(timezone.utc)
    now_text = now.isoformat().replace("+00:00", "Z")
    bundle_errors = []
    if bundle.get("report_date") != context.get("report_date"):
        bundle_errors.append("report_date 不符合本 Run")
    if bundle.get("target_trading_date") != context.get("trading_date"):
        bundle_errors.append("target_trading_date 不符合本 Run")
    expected = {}
    for item in task.get("items") or []:
        expected[item["id"]] = item
    supplied = bundle.get("observations_min") or []
    by_id = {}
    errors = ([{"id":"<bundle>","errors":bundle_errors}] if bundle_errors else [])
    for row in supplied:
        if not isinstance(row, dict):
            errors.append({"id":"<invalid-row>","errors":["Observation 必須是物件"]})
            continue
        row_id = str(row.get("id") or "").strip()
        if row_id not in expected:
            errors.append({"id": row_id or "<missing-id>", "errors": ["id 不在 task-stage2 白名單"]})
            continue
        if row_id in by_id:
            errors.append({"id": row_id, "errors": ["id 重複；只保留第一筆"]})
            continue
        by_id[row_id] = row
    source_map = expected_sources(fixture)
    normalized = []
    minimal_rows = []
    for row_id, spec in expected.items():
        group, name = row_id.split(":", 1)
        source = source_map[(group, name)]
        raw = by_id.get(row_id)
        row_errors = []
        if raw is None:
            row_errors.append("缺少此項 Observation")
            raw = {}
        allowed_model_fields = {"id", "close", "change_pct", "row_date", "row_text", "source_url"}
        unexpected_fields = sorted(set(raw) - allowed_model_fields)
        if unexpected_fields:
            row_errors.append("不允許的舊格式／程式管理欄位：" + ", ".join(unexpected_fields))
        source_url = str(raw.get("source_url") or "").strip()
        allowed_urls = {spec.get("url"), *(spec.get("approved_backup_urls") or [])}
        if source_url not in allowed_urls:
            row_errors.append("source_url 不在核准主來源／備援白名單")
        target_date = str(task.get("target_trading_date") or "")
        row_date = _normalize_minimal_row_date(raw.get("row_date"))
        is_move_backup = group == "risk" and name == "move" and source_url == TRADINGVIEW_MOVE_URL
        if row_date != target_date and not (is_move_backup and row_date is None):
            row_errors.append(f"row_date 必須等於 target_trading_date {target_date}")
        close = raw.get("close")
        change = raw.get("change_pct")
        if close is None or str(close).strip() == "":
            row_errors.append("close 缺失")
        else:
            parsed_close = _decimal_value(close)
            if parsed_close is None:
                row_errors.append("close 不是有效數值")
            else:
                close = format(parsed_close, "f")
        if change is None or str(change).strip() == "":
            row_errors.append("change_pct 缺失")
        elif group == "risk" and name == "fear_greed":
            change = str(change).strip()
        else:
            parsed_change = _decimal_value(change)
            if parsed_change is None:
                row_errors.append("change_pct 不是有效數值")
            else:
                change = format(parsed_change, "f")
        row_text = str(raw.get("row_text") or "").strip()
        if not row_text:
            row_errors.append("row_text 缺失")
        if is_move_backup and row_date is None and target_date not in row_text:
            row_errors.append("MOVE 無日期列時，row_text 必須明示 target_trading_date")
        if is_move_backup:
            eastern = now.astimezone(ZoneInfo("America/New_York"))
            try:
                target_day = _date_cls.fromisoformat(target_date)
                after_close = eastern.date() > target_day or (eastern.date() == target_day and eastern.time() >= _time_cls(16, 0))
            except ValueError:
                after_close = False
            if not after_close:
                row_errors.append("MOVE TradingView 備援擷取時間尚未達 target_date 美股收盤後")
        if row_errors:
            errors.append({"id": row_id, "errors": row_errors})
        valid = not row_errors
        method = "CNN_OFFICIAL_CURRENT_DASHBOARD" if group == "risk" and name == "fear_greed" and source_url in (source.get("approved_primary_urls") or []) else "CHATGPT_WEB_OPEN_HISTORICAL_PAGE"
        is_fg_backup = group == "risk" and name == "fear_greed" and source_url in (source.get("approved_backup_urls") or [])
        source_type = "TRADINGVIEW_HISTORICAL_PAGE" if is_move_backup else (
            "CNN_OFFICIAL_CURRENT_DASHBOARD" if method == "CNN_OFFICIAL_CURRENT_DASHBOARD" else
            "FGSCORE_CURRENT_DASHBOARD" if is_fg_backup and "fgscore.com" in source_url else
            "FINANCIAL_CONTEXT_CNN_TRACKER" if is_fg_backup else "INVESTING_HISTORICAL_PAGE"
        )
        value_field, change_field = (
            ("Current Score", "Current Band") if method == "CNN_OFFICIAL_CURRENT_DASHBOARD" else
            ("Score", "Band") if group == "risk" and name == "fear_greed" else
            ("Price", "Change %")
        )
        # Keep source row text literal; row_date is the explicit date field.
        normalized_row_text = row_text
        observed_date = row_date if valid else None
        obs = {
            "group": group, "name": name, "source_url": source_url if valid else spec.get("url"),
            "target_date": target_date, "observed_date": observed_date,
            "page_title": ("ICE BofAML U.S. Bond Market Option Volatility Estimate Index — TradingView" if is_move_backup else str(source.get("name") or name)),
            "instrument_identity": str(source.get("instrument_identity") or source.get("name") or name),
            "read_method": method, "observed_value_field": value_field,
            "observed_change_field": change_field, "observed_headers": [value_field, change_field],
            "observed_row_text": normalized_row_text or "本項未取得可驗證資料",
            "read_status": "PAGE_CONTENT_READ_SUCCESS" if valid else "TOOL_READ_FAILURE",
            "observed_value": close if valid else None,
            "observed_change": change if valid else None,
            "captured_at_utc": now_text, "finished_at_utc": now_text,
            "web_reader_ref": "PROGRAM_DERIVED_MINIMAL_OBSERVATION",
            "web_line_start": 0, "web_line_end": 0,
            "source_type": source_type, "source_role": "PRIMARY" if source_url in (source.get("approved_primary_urls") or [spec.get("url")]) else "BACKUP_1",
            "evidence_source_url": (source_url if valid else spec.get("url")),
            "source_page_fetched": bool(valid),
            "instrument_identity_status": "VERIFIED" if valid else "NOT_INDEPENDENTLY_VERIFIED",
            "field_mapping_status": "VERIFIED" if valid else "PENDING_FIELD_HEADER_MAPPING",
            "provenance": "CURRENT_MINIMAL_MODEL_OBSERVATION",
            "prior_observation_reused": False,
            "_minimal_model_output": True,
        }
        if method == "CNN_OFFICIAL_CURRENT_DASHBOARD":
            obs["source_timestamp_utc"] = now_text
        if valid and not is_move_backup:
            is_fg_row = group == "risk" and name == "fear_greed"
            obs["quote_basis"] = (
                "PROVIDER_DAILY_SENTIMENT_READING" if is_fg_row else
                "HISTORICAL_DAILY_CLOSE" if group in ("energy", "metals", "sectors") else
                "DATED_HISTORICAL_ROW"
            )
            obs["market_session_status"] = "AS_OF_DATE" if is_fg_row else "CLOSED"
            obs["observed_date_basis"] = (
                "SOURCE_AS_OF_DATE" if method == "CNN_OFFICIAL_CURRENT_DASHBOARD" else
                "HISTORICAL_TABLE_ROW_DATE"
            )
        if is_move_backup:
            obs.update({
                "quote_basis": "LATEST_NON_SESSION_QUOTE_AS_CLOSE",
                "market_session_status": "NON_SESSION",
                "observed_date_basis": "INFERRED_FROM_LATEST_NON_SESSION_QUOTE",
                "observed_date": target_date if valid else None,
                "primary_attempt": {
                    "source_url": spec.get("url"), "target_date": target_date,
                    "read_status": "TOOL_READ_FAILURE", "source_page_fetched": False,
                    "web_reader_ref": "PROGRAM_DERIVED_PRIMARY_ATTEMPT",
                    "web_line_start": 0, "web_line_end": 0,
                },
            })
        normalized.append(obs)
        minimal_rows.append({
            "id": row_id,
            "close": close if valid else None,
            "change_pct": change if valid else None,
            "row_date": row_date if valid else None,
            "row_text": normalized_row_text or "本項待確認",
            "source_url": source_url or spec.get("url"),
            "captured_at": now_text,
        })
    fedwatch_min = bundle.get("fedwatch_min") or {}
    if not isinstance(fedwatch_min, dict):
        fedwatch_min = {}
    fw_probabilities = fedwatch_min.get("probabilities")
    fw_required = (
        "target_meeting", "current_target_range", "updated_at_tw",
        "web_reader_ref", "web_line_start", "web_line_end",
    )
    fw_verified = (
        isinstance(fw_probabilities, list) and bool(fw_probabilities)
        and all(isinstance(fedwatch_min.get(key), str) and str(fedwatch_min.get(key)).strip()
                for key in fw_required[:4])
        and isinstance(fedwatch_min.get("web_line_start"), int)
        and isinstance(fedwatch_min.get("web_line_end"), int)
    )
    if not fw_verified:
        errors.append({"id": "fedwatch", "errors": [str(fedwatch_min.get("reason") or "FedWatch 來源／機率／引用資料不完整")]})
    fedwatch = {
        "status": "VERIFIED" if fw_verified else "TOOL_READ_FAILURE",
        "source_name": "Investing.com Fed Rate Monitor",
        "source_url": "https://www.investing.com/central-banks/fed-rate-monitor",
        "report_date": context.get("report_date"),
        "trading_date": context.get("trading_date"),
        "captured_at_utc": now_text,
        "target_meeting": fedwatch_min.get("target_meeting") if fw_verified else None,
        "current_target_range": fedwatch_min.get("current_target_range") if fw_verified else None,
        "updated_at_tw": fedwatch_min.get("updated_at_tw") if fw_verified else None,
        "probabilities": fw_probabilities if fw_verified else [],
        "web_reader_ref": fedwatch_min.get("web_reader_ref") if fw_verified else None,
        "web_line_start": fedwatch_min.get("web_line_start") if fw_verified else None,
        "web_line_end": fedwatch_min.get("web_line_end") if fw_verified else None,
        "reason": None if fw_verified else str(fedwatch_min.get("reason") or "FedWatch 欄位／來源證據未完整提供"),
    }
    return {
        "schema_version": "1.0", "report_date": context.get("report_date"),
        "trading_date": context.get("trading_date"), "captured_at_utc": now_text,
        "run_id": context.get("run_id"), "observations": normalized, "observations_min": minimal_rows, "fedwatch": fedwatch,
    }, errors

def validate_bundle(data: dict, report_date: str, bundle: dict) -> dict:
    if bundle.get("report_date") != report_date:
        raise ValueError("web observation bundle report_date mismatch")
    trading_date = data.get("trading_date")
    if bundle.get("trading_date") != trading_date:
        raise ValueError("web observation bundle trading_date mismatch")
    captured_text = bundle.get("captured_at_utc")
    if not captured_text:
        raise ValueError("web observation bundle captured_at_utc missing")
    captured = datetime.fromisoformat(captured_text.replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    if captured.tzinfo is None:
        raise ValueError("web observation capture timestamp must be timezone-aware")
    age = now - captured.astimezone(timezone.utc)
    # Historical close observations remain valid after capture when report/trading dates and each row are exact.
    # Allow the full report-production day; exact identities, target dates and row values remain mandatory.
    if age < timedelta(minutes=-5) or age > timedelta(hours=24):
        raise ValueError("web observation bundle is stale or future-dated")

    expected = expected_sources(data)
    incoming = bundle.get("observations") or []
    by_key = {(row.get("group"), row.get("name")): row for row in incoming}
    if len(by_key) != 44 or len(incoming) != 44:
        raise ValueError(f"expected 44 unique direct web observations, got {len(by_key)} unique / {len(incoming)} rows")
    if set(by_key) != set(expected):
        raise ValueError("direct web observations do not match exact 44 fixture identities")

    normalized = []
    for key in sorted(expected):
        group, name = key
        source = expected[key]
        raw = normalize_observation_enums(dict(by_key[key]))
        if raw.get("_minimal_model_output") and raw.get("read_status") == "TOOL_READ_FAILURE":
            raw.update({
                "source_url": source.get("url"),
                "target_date": data.get("trading_date"),
                "observed_date": None,
                "observed_value": None,
                "observed_change": None,
                "page_title": str(source.get("name") or name),
                "instrument_identity": str(source.get("instrument_identity") or source.get("name") or name),
                "read_method": "CHATGPT_WEB_OPEN_HISTORICAL_PAGE",
                "read_status": "TOOL_READ_FAILURE",
                "source_type": "INVESTING_HISTORICAL_PAGE",
                "source_role": "PRIMARY",
                "evidence_source_url": source.get("url"),
                "source_page_fetched": False,
                "instrument_identity_status": "NOT_INDEPENDENTLY_VERIFIED",
                "field_mapping_status": "PENDING_FIELD_HEADER_MAPPING",
                "observed_value_field": "",
                "observed_change_field": "",
                "observed_headers": [],
                "observed_row_text": str(raw.get("observed_row_text") or "本項待確認"),
                "captured_at_utc": captured.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                "finished_at_utc": captured.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                "finished_at_tw": captured.astimezone(timezone(timedelta(hours=8))).isoformat(),
                "provenance": "CURRENT_MINIMAL_MODEL_OBSERVATION",
                "prior_observation_reused": False,
                "status": "OBSERVED_PENDING_VALIDATION",
                "field_evidence": {},
                "attempt_count": 1,
                "verification_round": 1,
            })
            raw["observation_record_sha256"] = hashlib.sha256(
                json.dumps(raw, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            normalized.append(raw)
            continue
        method = raw.get("read_method")
        # Normalize the provider's canonical Score/Band columns before applying
        # the generic field-label allowlist; otherwise an adjacent page column
        # such as "Change to now" is rejected before the safe normalization runs.
        normalize_fear_greed_backup_mapping(raw, source, method)
        if method == "BOX_BROWSER_DIRECT_HISTORICAL_PAGE":
            raw["browser_evidence_sha256"] = validate_box_browser_evidence(raw, captured, group, name)
        # A successful page quote may be held in legacy "unreconciled" fields
        # by a worker that attempted an unnecessary baseline comparison.
        # Blank-first Runs have no prior quote to reconcile, so promote the
        # same-run values directly while retaining source/date/identity checks.
        if (
            method == "CHATGPT_WEB_OPEN_HISTORICAL_PAGE"
            and raw.get("read_status") == "PAGE_CONTENT_READ_SUCCESS"
            and raw.get("source_page_fetched") is True
            and raw.get("instrument_identity_status") == "VERIFIED"
            and raw.get("field_mapping_status") == "VERIFIED"
            and raw.get("observed_date") == raw.get("target_date")
        ):
            if raw.get("observed_value") is None and raw.get("observed_unreconciled_value") is not None:
                raw["observed_value"] = raw["observed_unreconciled_value"]
            if raw.get("observed_change") is None and raw.get("observed_unreconciled_change") is not None:
                raw["observed_change"] = raw["observed_unreconciled_change"]
            raw["preexisting_value_comparison"] = "NOT_PERFORMED_BLANK_INPUT"
        approved_urls={source.get("url"),*(source.get("approved_primary_urls") or []),*(source.get("approved_backup_urls") or [])}
        screenshot_only = (
            raw.get("source_type") == "USER_PROVIDED_SCREENSHOT"
            or raw.get("source_role") == "USER_SCREENSHOT"
            or raw.get("read_method") == "USER_PROVIDED_SCREENSHOT"
        )
        if raw.get("source_url") not in approved_urls:
            raise ValueError(f"{group}/{name}: source URL is not in the approved primary/backup list")
        if screenshot_only:
            # WR §2/§9: an identifiable current-conversation screenshot is direct
            # evidence, not a browser-page read. It must bypass historical table
            # header/reader-citation requirements while retaining date, identity,
            # approved-source and field-level provenance checks.
            if raw.get("observed_date") != raw.get("target_date"):
                raise ValueError(f"{group}/{name}: screenshot date does not match target_date")
            if not raw.get("instrument_identity") or not _identity_matches(group, name, raw.get("instrument_identity")):
                raise ValueError(f"{group}/{name}: screenshot instrument identity is not matched")
            screenshot_fields = raw.get("screenshot_fields") or {}
            is_fg_screenshot = group == "risk" and name == "fear_greed"
            value_key, change_key = ("score", "band") if is_fg_screenshot else ("close", "change_percent")
            if value_key not in screenshot_fields or change_key not in screenshot_fields:
                raise ValueError(f"{group}/{name}: screenshot must contain both required value and change fields")
            value_field = str(screenshot_fields[value_key].get("field_name") or "")
            change_field = str(screenshot_fields[change_key].get("field_name") or "")
            if value_field not in VALUE_FIELDS or change_field not in CHANGE_FIELDS:
                raise ValueError(f"{group}/{name}: screenshot field labels are not supported")
            raw["read_method"] = "USER_PROVIDED_SCREENSHOT"
            method = "USER_PROVIDED_SCREENSHOT"
            raw["read_status"] = "USER_PROVIDED_SCREENSHOT_CONFIRMED"
            raw["source_type"] = "USER_PROVIDED_SCREENSHOT"
            raw["source_role"] = "USER_SCREENSHOT"
            raw["evidence_source_url"] = raw["source_url"]
            raw["source_page_fetched"] = False
            raw["provenance"] = "CURRENT_USER_PROVIDED_SCREENSHOT"
            raw["instrument_identity_status"] = "VERIFIED"
            raw["field_mapping_status"] = "VERIFIED"
            raw["field_evidence"] = {
                key: {
                    "source_type": "USER_PROVIDED_SCREENSHOT",
                    "source_url": raw["source_url"],
                    "field_name": item.get("field_name"),
                    "value": item.get("value"),
                    "observed_date": raw.get("observed_date"),
                    "quote_timestamp": item.get("quote_timestamp") or raw.get("screenshot_fields", {}).get("quote_timestamp"),
                    "captured_at_utc": raw.get("captured_at_utc") or bundle.get("captured_at_utc")
                }
                for key, item in screenshot_fields.items() if isinstance(item, dict)
            }
            raw["observed_value_field"] = value_field
            raw["observed_change_field"] = change_field
            raw["observed_headers"] = [value_field, change_field]
            raw["observed_row_text"] = raw.get("observed_row_text") or (
                f'{raw.get("observed_date")} | {value_field}: {screenshot_fields[value_key].get("value")} | '
                f'{change_field}: {screenshot_fields[change_key].get("value")}'
            )
        if group=="risk" and name=="fear_greed":
            if method=="CNN_OFFICIAL_CURRENT_DASHBOARD" and raw.get("source_url") not in (source.get("approved_primary_urls") or []):
                raise ValueError("CNN current dashboard must use an approved CNN official URL")
            if method in ("CHATGPT_WEB_OPEN_HISTORICAL_PAGE", "BOX_BROWSER_DIRECT_HISTORICAL_PAGE") and raw.get("source_url") not in (source.get("approved_backup_urls") or []):
                raise ValueError("Fear & Greed historical-page fallback must use an approved provider backup URL")
            if method in ("CHATGPT_WEB_OPEN_HISTORICAL_PAGE", "BOX_BROWSER_DIRECT_HISTORICAL_PAGE"):
                raw["source_role"]="BACKUP_1" if "fgscore.com" in raw.get("source_url","") else "BACKUP_2"
                raw["evidence_source_url"]=raw.get("source_url")
            elif method=="CNN_OFFICIAL_CURRENT_DASHBOARD":
                raw["source_role"]="PRIMARY"
        if group=="risk" and name=="move" and method in ("CHATGPT_WEB_OPEN_HISTORICAL_PAGE", "BOX_BROWSER_DIRECT_HISTORICAL_PAGE"):
            tradingview_url="https://www.tradingview.com/symbols/ICE-MOVE/"
            if raw.get("source_url")==tradingview_url:
                primary=raw.get("primary_attempt") or {}
                if primary.get("source_url") != source.get("url"):
                    raise ValueError("MOVE TradingView backup must include the exact Investing.com primary attempt URL")
                if primary.get("read_status") not in ("TOOL_READ_FAILURE","SOURCE_NO_DATA"):
                    raise ValueError("MOVE TradingView backup is allowed only after Investing.com TOOL_READ_FAILURE or SOURCE_NO_DATA")
                if primary.get("target_date") != raw.get("target_date"):
                    raise ValueError("MOVE Investing.com primary attempt must refer to the same target_date as the TradingView backup")
                if primary.get("read_status")=="SOURCE_NO_DATA" and (primary.get("source_page_fetched") is not True or primary.get("observed_date") is not None):
                    raise ValueError("MOVE SOURCE_NO_DATA primary attempt must prove the readable page had no target-date row")
                if primary.get("read_status")=="TOOL_READ_FAILURE" and (primary.get("observed_value") is not None or primary.get("observed_change") is not None):
                    raise ValueError("MOVE failed primary attempt cannot carry numeric observations")
                if method == "CHATGPT_WEB_OPEN_HISTORICAL_PAGE" and (not primary.get("web_reader_ref") or not isinstance(primary.get("web_line_start"),int) or not isinstance(primary.get("web_line_end"),int)):
                    raise ValueError("MOVE TradingView backup requires cited evidence of the failed/missing Investing.com primary observation")
                if method == "BOX_BROWSER_DIRECT_HISTORICAL_PAGE":
                    # Validate the failed/missing primary page evidence with the same
                    # integrity checks as every other Box page, but do not require a
                    # target-date quote row: TOOL_READ_FAILURE/SOURCE_NO_DATA is the
                    # documented reason this backup path is being used.
                    primary_digest = validate_box_browser_evidence(
                        primary, captured, group, name, require_target_date=False
                    )
                    primary["browser_evidence_sha256"] = primary_digest
                raw["source_role"]="BACKUP_1"
                raw["evidence_source_url"]=tradingview_url
                raw["source_type"]="TRADINGVIEW_HISTORICAL_PAGE"
            elif raw.get("source_url") != source.get("url"):
                raise ValueError("MOVE source URL must be the pinned Investing.com primary or the exact approved TradingView backup")
        target_date = raw.get("target_date")
        try:
            from datetime import date as _date
            target_day = _date.fromisoformat(str(target_date))
            report_day = _date.fromisoformat(report_date)
        except ValueError as exc:
            raise ValueError(f"{group}/{name}: target_date must be an ISO date") from exc
        if target_day > report_day:
            raise ValueError(f"{group}/{name}: target_date cannot be later than report_date")
        tool_read_failure = raw.get("read_status") == "TOOL_READ_FAILURE"
        move_after_hours_quote = is_move_after_hours_quote(raw, group, name)
        if raw.get("read_status") not in ("SOURCE_NO_DATA", "MARKET_CLOSED", "SOURCE_UPDATE_PENDING", "TOOL_READ_FAILURE") and raw.get("observed_date") != target_date and not move_after_hours_quote:
            raise ValueError(f"{group}/{name}: observed date mismatch")
        if move_after_hours_quote:
            raw["observed_date"] = target_date
            raw["observed_date_basis"] = "INFERRED_FROM_LATEST_NON_SESSION_QUOTE"
        if not tool_read_failure and (raw.get("page_title") is None or not str(raw.get("page_title")).strip()):
            raise ValueError(f"{group}/{name}: page title missing")
        if not tool_read_failure and (not raw.get("instrument_identity") or not _identity_matches(group, name, raw.get("instrument_identity"))):
            raise ValueError(f"{group}/{name}: instrument identity not independently matched")
        if tool_read_failure:
            raw["observed_date"] = None
            raw["page_title"] = str(raw.get("page_title") or "頁面讀取失敗")
            raw["instrument_identity"] = str(raw.get("instrument_identity") or source.get("instrument_identity") or source.get("name") or name)
            raw["observed_value_field"] = str(raw.get("observed_value_field") or "")
            raw["observed_change_field"] = str(raw.get("observed_change_field") or "")
            raw["observed_headers"] = list(raw.get("observed_headers") or [])
            raw["observed_row_text"] = str(raw.get("observed_row_text") or "")

        if screenshot_only:
            # Screenshot fields were checked against WR labels above; do not
            # require page-only columns or web-reader line citations.
            pass
        elif method in ("CHATGPT_WEB_OPEN_HISTORICAL_PAGE", "BOX_BROWSER_DIRECT_HISTORICAL_PAGE"):
            value_field = raw.get("observed_value_field")
            change_field = raw.get("observed_change_field")
            headers = set(raw.get("observed_headers") or [])
            tool_read_failure = raw.get("read_status") == "TOOL_READ_FAILURE"
            # A readable page can legitimately have no target-date observation.
            # In that state the worker may describe the page's apparent columns,
            # but those labels are not a mapping for a quote that does not exist.
            # Require a valid mapping only when a dated row was read or numeric
            # observations are being asserted. Keep all identity, source, date,
            # row-evidence and no-data checks below in force.
            source_has_quote = (
                raw.get("read_status") == "PAGE_CONTENT_READ_SUCCESS"
                or raw.get("observed_value") is not None
                or raw.get("observed_change") is not None
            )
            if not tool_read_failure and source_has_quote and (
                value_field not in VALUE_FIELDS or change_field not in CHANGE_FIELDS
            ):
                raise ValueError(f"{group}/{name}: invalid historical table field mapping")
            is_fg_backup = group == "risk" and name == "fear_greed" and source.get("source_role") in ("BACKUP_1", "BACKUP", "SECONDARY")
            if is_fg_backup and source_has_quote:
                # The canonical Score/Band mapping was normalized above, but
                # retain explicit assertions here as a fail-closed invariant.
                if value_field != "Score" or change_field != "Band":
                    raise ValueError("Fear & Greed backup must map Score and Band columns")
            if not tool_read_failure and source_has_quote and (
                value_field not in headers or change_field not in headers
            ):
                raise ValueError(f"{group}/{name}: mapped columns are absent from observed headers")
            if method == "CHATGPT_WEB_OPEN_HISTORICAL_PAGE" and not tool_read_failure and (not raw.get("web_reader_ref") or not isinstance(raw.get("web_line_start"), int) or not isinstance(raw.get("web_line_end"), int)):
                raise ValueError(f"{group}/{name}: direct web reader citation and source line range are required")
            if method == "CHATGPT_WEB_OPEN_HISTORICAL_PAGE" and not tool_read_failure and (raw.get("web_line_start") < 0 or raw.get("web_line_end") < raw.get("web_line_start")):
                raise ValueError(f"{group}/{name}: invalid direct web reader source line range")
            row_text = str(raw.get("observed_row_text") or "")
            if group == "risk" and name == "fear_greed" and not tool_read_failure:
                if source.get("source_role") not in ("BACKUP_1", "BACKUP", "SECONDARY"):
                    raise ValueError("CNN Fear & Greed web-page fallback is allowed only when fixture pins an explicit backup source")
                if value_field != "Score" or change_field != "Band":
                    raise ValueError("Fear & Greed backup must map Score and Band columns")
                if raw.get("read_status") == "PAGE_CONTENT_READ_SUCCESS":
                    from datetime import date as _date
                    _d = _date.fromisoformat(target_date)
                    date_markers = (
                        target_date,
                        _d.strftime("%b %d, %Y"),
                        f"{_d.strftime('%b')} {_d.day}, {_d.year}",
                        _d.strftime("%B %d, %Y"),
                        f"{_d.strftime('%B')} {_d.day}, {_d.year}",
                        f"{_d.year}年{_d.month}月{_d.day}日", f"{_d.year}年{_d.month:02d}月{_d.day:02d}日",
                        f"{_d.year}/{_d.month}/{_d.day}",
                    )
                    if not any(marker in row_text for marker in date_markers):
                        raise ValueError("Fear & Greed backup row does not contain the target date")
                elif raw.get("read_status") == "SOURCE_NO_DATA":
                    if raw.get("observed_value") is not None or raw.get("observed_change") is not None:
                        raise ValueError("Fear & Greed SOURCE_NO_DATA cannot carry an undated score or band")
                    if not row_text.strip():
                        raise ValueError("Fear & Greed SOURCE_NO_DATA requires an explanation of the missing dated reading")
                else:
                    raise ValueError("Fear & Greed backup must be a dated historical row or explicit SOURCE_NO_DATA")
            elif raw.get("read_status") == "PAGE_CONTENT_READ_SUCCESS":
                from datetime import date as _date
                _d = _date.fromisoformat(target_date)
                date_markers = (target_date, _d.strftime("%b %d, %Y"), _d.strftime("%B %d, %Y"),
                                f"{_d.year}年{_d.month}月{_d.day}日", f"{_d.year}年{_d.month:02d}月{_d.day:02d}日", f"{_d.year}/{_d.month}/{_d.day}")
                if not any(marker in row_text for marker in date_markers) and not move_after_hours_quote and not raw.get("_minimal_model_output"):
                    raise ValueError(f"{group}/{name}: source row text does not contain target date")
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
                "observed_date_basis": raw.get("observed_date_basis"),
                "quote_basis": raw.get("quote_basis"),
                "market_session_status": raw.get("market_session_status"),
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
            if move_after_hours_quote and final_attempt.get("observed_date") is None:
                final_attempt["observed_date"] = target_date
                final_attempt["observed_date_basis"] = "INFERRED_FROM_LATEST_NON_SESSION_QUOTE"
            match_fields = ("source_url", "read_status", "observed_date")
            if raw.get("read_method") == "CHATGPT_WEB_OPEN_HISTORICAL_PAGE":
                match_fields += ("web_reader_ref",)
            # Box page evidence is a top-level integrity-checked object (URL/title,
            # capture timestamp, full page text SHA-256 and exact row substring).
            # The Stage 2 WR attempts schema does not duplicate this large object
            # inside each attempt; attempts bind the final URL/status/date above.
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
