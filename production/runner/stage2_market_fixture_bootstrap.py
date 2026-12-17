#!/usr/bin/env python3
"""Create a zero-market-value Stage 2 input and populate it only from this run's observations.

The base report contributes non-market content and the approved 44-instrument source
catalogue. All prior market prices, changes and observation evidence are removed before
the browser capture. The apply step writes only values returned by the current run.
"""
from __future__ import annotations
import argparse, copy, hashlib, json, re
from datetime import date, datetime, time, timezone, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import urlparse
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

COUNTS = {"global_markets":17,"bonds":3,"fx":6,"energy":2,"metals":2,"risk":3,"sectors":11}
# Domains controlled by the relevant exchange, regulator, or official market operator.
# Generic hosting platforms and vendor pages are deliberately excluded.
OFFICIAL_CALENDAR_HOSTS = {
    "nyse.com", "nasdaq.com", "jpx.co.jp", "cao.go.jp", "global.krx.co.kr", "twse.com.tw",
    "sgx.com", "asx.com.au", "sse.com.cn", "szse.cn", "hkex.com.hk",
    "londonstockexchange.com", "deutsche-boerse.com", "euronext.com",
    "stoxx.com", "sifma.org", "cmegroup.com", "theice.com", "cboe.com", "ice.com",
}

def _official_calendar_url(value):
    try:
        parsed=urlparse(str(value or ""))
        host=(parsed.hostname or "").lower().rstrip(".")
        return parsed.scheme=="https" and any(host==domain or host.endswith("."+domain) for domain in OFFICIAL_CALENDAR_HOSTS)
    except ValueError:
        return False
VALUE_KEYS = {
    "close_value","daily_change_percent","history_close","history_change","score_value","score_band",
    "source_score_value","cnn_target_date_score","backup_source_score_value","band",
    "change_display","raw_response_sha256","checked_at_tw","checked_at","read_at_taipei",
    "verified_at_tw","checked_at_taipei","evidence_method","web_reader_ref","web_line_start",
    "web_line_end","read_method","read_status","observed_value","observed_change",
    "source_page_fetched","page_title","trading_date","display_value_matches_saved_observation",
    "previous_close","open","high","low","screenshot_sha256","screenshot_capture_time_taipei",
    "quote_timestamp_source","screenshot_quote_time","user_screenshot_observation","evidence_file",
    "observation_record_sha256","browser_observation_record_sha256","captured_at_tw",
    "backup_web_reader_ref","backup_web_line_start","backup_web_line_end","provenance",
    "history_page_completion_at","history_page_completion_fields","screenshot_fields_applied",
    "evidence_source_url","verified_source_role","verified_source_name","verified_source_url","attempt_history","primary_attempt_status","backup_attempt_status",
    "history_close","history_change","screenshot_evidence","screenshot_evidence_path",
    "screenshot_evidence_sha256","screenshot_observation_applied_at",
    "observed_date","closure_evidence_url","closure_evidence_reader_ref","closure_evidence_line_start",
    "closure_evidence_line_end","page_label","cross_check","cross_check_value","cross_check_name",
    "cross_check_url","cross_check_role","primary_source_url","backup_source_url",
    "observation_bundle_path","observation_bundle_blob_sha","observation_record_status",
    "market_calendar_status","market_calendar_source_type","market_calendar_url","market_calendar_date","market_calendar_evidence",
    "volume","official_settlement_cross_check","change_basis_points","change_points","close",
}
# Selected futures contract is instrument identity metadata, not a reusable quote value.
# Preserve it through blank-first capture so a read failure cannot erase the contract label.
ITEM_VALUE_KEYS = {"change_basis_points","change_points","band","qa_status","value","as_of"}

def _decimal(value):
    text=str(value).strip().replace(",","").replace("$","").replace("%","").replace("+","").replace("−","-")
    try: return Decimal(text)
    except (InvalidOperation, ValueError): raise ValueError(f"Not a numeric market value: {value!r}")

def _format_spec(value):
    s=str(value or "")
    numeric=re.sub(r"[^0-9.]", "", s)
    decimals=len(numeric.split(".",1)[1]) if "." in numeric else 0
    return {"decimals":decimals,"commas":"," in s,"prefix":"$" if s.startswith("$") else "",
            "suffix":"%" if s.endswith("%") else "", "plus":s.startswith("+")}

def _fmt(value, spec, force_sign=False):
    d=_decimal(value)
    q=Decimal(1).scaleb(-int(spec.get("decimals",2)))
    s=f"{d.quantize(q,rounding=ROUND_HALF_UP):,.{int(spec.get('decimals',2))}f}" if spec.get("commas") else f"{d.quantize(q,rounding=ROUND_HALF_UP):.{int(spec.get('decimals',2))}f}"
    if not spec.get("commas"): s=s.replace(",","")
    if d>0 and (force_sign or spec.get("plus")): s="+"+s
    return str(spec.get("prefix",""))+s+str(spec.get("suffix",""))

def _rows(data):
    result=[]
    for group in ("global_markets","bonds","fx","energy","metals","risk"):
        for name,item in (data.get(group) or {}).items():
            result.append((group,name,item,item.get("source") or {}))
    for name,display in (data.get("sectors") or {}).items():
        result.append(("sectors",name,{"display":display},(data.get("sector_sources") or {}).get(name) or {}))
    return result

def _assert_universe(data):
    counts={}
    for group,name,_,source in _rows(data):
        counts[group]=counts.get(group,0)+1
        for key in ("name","url","data_date","quote_type","note"):
            if not source.get(key): raise ValueError(f"{group}/{name}: source.{key} missing")
        try:
            data_date=date.fromisoformat(str(source["data_date"]))
            report_day=date.fromisoformat(str(data.get("report_date")))
        except ValueError as exc:
            raise ValueError(f"{group}/{name}: source data_date/report_date must be ISO dates") from exc
        if data_date > report_day:
            raise ValueError(f"{group}/{name}: source data_date cannot be later than report_date")
        if not str(source["url"]).startswith("https://"):
            raise ValueError(f"{group}/{name}: source URL must be HTTPS")
    if counts != COUNTS:
        raise ValueError(f"44-row universe mismatch: {counts!r}")
    return counts

def blank_fixture(source, apply_screenshots=True):
    data=copy.deepcopy(source)
    _assert_universe(data)
    for group,name,item,src in _rows(data):
        if group!="sectors":
            for key in ITEM_VALUE_KEYS:
                item.pop(key,None)
        if group=="sectors":
            if not isinstance(src.get("_stage2_format"), dict):
                src["_stage2_format"]={"close":_format_spec(src.get("history_close") or src.get("close_value")),
                                       "change":_format_spec(src.get("change_display") or item.get("display"))}
            data["sectors"][name]="待擷取"
        else:
            if not isinstance(src.get("_stage2_format"), dict):
                src["_stage2_format"]={"close":_format_spec(item.get("display")),
                                       "change":_format_spec(item.get("change_display"))}
            item["display"]="待擷取"
            item["change_display"]="待擷取"
        for key in VALUE_KEYS:
            src.pop(key,None)
        # Keep the configured primary role for MOVE separate from the
        # per-observation verified_source_role used by its TradingView fallback.
        if group=="risk" and name=="move":
            src["source_role"]="PRIMARY"
        elif not (group=="risk" and name=="fear_greed"):
            src.pop("source_role",None)
        src["verification_status"]="PENDING"
        src["source_page_fetched"]=False
        src["note"]="Stage 2 must populate this row from current-date evidence; no prior numeric value or screenshot record is carried forward."
    screenshot_rows=0; screenshot_fields=0
    sidecar=Path(f"production/input/market-screenshot-observations-{data['report_date']}.json")
    if apply_screenshots and sidecar.is_file():
        from stage2_screenshot_inputs import load_screenshot_bundle, apply_screenshot_values_to_fixture
        inputs=load_screenshot_bundle(sidecar,data,Path.cwd())
        apply_screenshot_values_to_fixture(data,inputs)
        screenshot_rows=len(inputs)
        screenshot_fields=sum(len(row.get("fields") or {}) for row in inputs.values())
    data["stage2_market_bootstrap"]={"status":"BLANK_INPUT_WITH_SCREENSHOTS" if screenshot_rows else "BLANK_INPUT",
        "preexisting_market_values_used":False,"screenshot_row_count":screenshot_rows,
        "screenshot_field_count":screenshot_fields,"row_count":44,
        "report_date":data["report_date"],"trading_date":data["trading_date"]}
    return data


def build_task_stage2(data, report_date=None, target_trading_date=None):
    """Build the per-Run model task from the approved 44-row fixture catalogue."""
    report_date = report_date or data.get("report_date")
    target_trading_date = target_trading_date or data.get("trading_date")
    if report_date != data.get("report_date") or target_trading_date != data.get("trading_date"):
        raise ValueError("task-stage2 dates must match the Run fixture")
    _assert_universe(data)
    items = []
    for group, name, item, source in _rows(data):
        primary_urls = list(source.get("approved_primary_urls") or [source["url"]])
        designated_url = primary_urls[0]
        approved_backups = list(dict.fromkeys(
            primary_urls[1:] + list(source.get("approved_backup_urls") or [])
        ))
        items.append({
            "id": f"{group}:{name}",
            "name": name,
            "url": designated_url,
            "approved_backup_urls": approved_backups,
        })
    if len(items) != 44:
        raise ValueError(f"task-stage2 must contain exactly 44 items, got {len(items)}")
    report_day = date.fromisoformat(report_date)
    production_day = report_day - timedelta(days=2) if report_day.weekday() == 0 else report_day
    deadline_at_utc = datetime.combine(
        production_day, time(6, 45), tzinfo=ZoneInfo("Asia/Taipei")
    ).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return {
        "schema_version": "1.0",
        "report_date": report_date,
        "target_trading_date": target_trading_date,
        "deadline_at_utc": deadline_at_utc,
        "items": items,
        "fedwatch": {
            "name": "Investing.com Fed Rate Monitor",
            "url": "https://www.investing.com/central-banks/fed-rate-monitor",
            "required_fields": ["target_meeting", "current_target_range", "probabilities", "updated_at_tw", "web_reader_ref", "web_line_start", "web_line_end"],
        },
        "rejected_items": [],
        "repair_round": 0,
        "model_output_fields": ["id", "close", "change_pct", "row_date", "row_text", "source_url", "captured_at"],
        "model_authored_fields": ["id", "close", "change_pct", "row_date", "row_text", "source_url"],
    }

def _get_observation_map(payload, data):
    if payload.get("report_date") != data.get("report_date") or payload.get("trading_date") != data.get("trading_date"):
        raise ValueError("Observation report/trading date does not match blank market input")
    observations=payload.get("observations") or []
    mapping={(x.get("group"),x.get("name")):x for x in observations}
    if len(mapping)!=44 or len(observations)!=44:
        raise ValueError(f"Expected 44 unique observations, got {len(mapping)}")
    expected={(g,n) for g,n,_,_ in _rows(data)}
    if set(mapping)!=expected:
        missing=sorted(expected-set(mapping)); extra=sorted(set(mapping)-expected)
        raise ValueError(f"Observation universe mismatch; missing={missing}; extra={extra}")
    return mapping

def populate_fixture(data, payload):
    out=copy.deepcopy(data)
    observations=_get_observation_map(payload,out)
    verified=0; pending=[]
    for group,name,item,src in _rows(out):
        obs=observations[(group,name)]
        observed_source_url = obs.get("source_url")
        approved_backup_urls = src.get("approved_backup_urls") or []
        is_move_tradingview_backup = (
            group == "risk" and name == "move"
            and observed_source_url == "https://www.tradingview.com/symbols/ICE-MOVE/"
            and observed_source_url in approved_backup_urls
            and (
                (
                    obs.get("source_role") == "BACKUP_1"
                    and obs.get("source_type") == "TRADINGVIEW_HISTORICAL_PAGE"
                    and obs.get("evidence_source_url") == observed_source_url
                )
                or (
                    obs.get("read_method") == "USER_PROVIDED_SCREENSHOT"
                    and obs.get("source_role") == "USER_SCREENSHOT"
                    and obs.get("source_type") == "USER_PROVIDED_SCREENSHOT"
                    and obs.get("evidence_source_url") == observed_source_url
                )
            )
        )
        is_approved_backup = (
            observed_source_url in approved_backup_urls
            and obs.get("source_role") in ("BACKUP_1", "BACKUP_2", "BACKUP", "SECONDARY")
            and obs.get("evidence_source_url") == observed_source_url
        )
        is_approved_official_alternate = (
            observed_source_url in (src.get("approved_primary_urls") or [])
            and obs.get("source_role") == "PRIMARY"
            and obs.get("evidence_source_url") == observed_source_url
        )
        if observed_source_url != src.get("url") and not is_move_tradingview_backup and not is_approved_backup and not is_approved_official_alternate:
            raise ValueError(f"{group}/{name}: observation source URL mismatch")
        target_date=obs.get("target_date")
        try:
            target_day=date.fromisoformat(str(target_date))
            report_day=date.fromisoformat(str(out["report_date"]))
        except ValueError as exc:
            raise ValueError(f"{group}/{name}: observation target_date must be an ISO date") from exc
        if target_day > report_day:
            raise ValueError(f"{group}/{name}: observation target_date cannot be later than report_date")
        is_fg=group=="risk" and name=="fear_greed"
        screenshot=obs.get("read_method")=="USER_PROVIDED_SCREENSHOT"
        valid=(obs.get("status")=="VERIFIED" and obs.get("observed_date")==target_date
               and obs.get("instrument_identity_status")=="VERIFIED"
               and obs.get("field_mapping_status")=="VERIFIED"
               and obs.get("observed_value") is not None and obs.get("observed_change") is not None
               and (screenshot or obs.get("source_page_fetched") is True))
        if not valid:
            # Use the same current-run browser + official-calendar evidence contract
            # as build_market_source_verification_manifest.py. Do not require the
            # separate market_calendar_* aliases, which the observation validator
            # does not populate.
            closure_url=obs.get("closure_evidence_url")
            screenshot_evidence=obs.get("field_evidence") or {}
            screenshot_fields_present=any(
                (field or {}).get("source_type")=="USER_PROVIDED_SCREENSHOT"
                for field in screenshot_evidence.values()
            )
            closure_ok=(
                not screenshot and not screenshot_fields_present
                and obs.get("read_status")=="MARKET_CLOSED"
                and obs.get("source_page_fetched") is True
                and obs.get("source_url")==src.get("url")
                and obs.get("target_date")==target_date
                and obs.get("instrument_identity_status")=="VERIFIED"
                and obs.get("field_mapping_status")=="VERIFIED"
                and _official_calendar_url(closure_url)
                and bool(str(obs.get("closure_evidence_text") or "").strip())
                and bool(obs.get("closure_evidence_reader_ref") or obs.get("web_reader_ref"))
                and (obs.get("closure_evidence_line_start") is not None or obs.get("web_line_start") is not None)
                and (obs.get("closure_evidence_line_end") is not None or obs.get("web_line_end") is not None)
                and obs.get("provenance")=="CURRENT_CHATGPT_WEB_OPEN_OBSERVATION"
                and obs.get("read_method")=="CHATGPT_WEB_OPEN_HISTORICAL_PAGE"
                and obs.get("prior_observation_reused") is False
                and bool(obs.get("finished_at_utc"))
            )
            if obs.get("read_status")=="MARKET_CLOSED" and closure_ok:
                if group=="sectors":
                    # The sector display is the status consumed by the 44-row snapshot
                    # validator; keep it aligned with the source's explicit CLOSED state.
                    out["sectors"][name]="休市"
                    src["history_close"]="-"
                    src["change_display"]="休市"
                else:
                    item["display"]="-"
                    item["change_display"]="休市"
                src["verification_status"]="CLOSED"
                src["read_status"]="MARKET_CLOSED"
                src["source_page_fetched"]=bool(obs.get("source_page_fetched"))
                src["market_calendar_evidence"]={
                    "status":"CLOSED","source_type":"OFFICIAL",
                    "date":obs.get("target_date"),
                    "url":closure_url,
                    "reader_ref":obs.get("closure_evidence_reader_ref") or obs.get("web_reader_ref"),
                    "line_start":obs.get("closure_evidence_line_start") if obs.get("closure_evidence_line_start") is not None else obs.get("web_line_start"),
                    "line_end":obs.get("closure_evidence_line_end") if obs.get("closure_evidence_line_end") is not None else obs.get("web_line_end"),
                    "evidence":obs.get("closure_evidence_text") or obs.get("observed_row_text")
                }
                continue
            evidence=obs.get("field_evidence") or {}
            screenshot_fields={key for key,value in evidence.items()
                               if (value or {}).get("source_type")=="USER_PROVIDED_SCREENSHOT"}
            is_cfd="cfd" in str(src.get("quote_type") or "").lower()
            if group=="sectors":
                if "change" not in screenshot_fields:
                    out["sectors"][name]="待確認"
                    src["change_display"]="待確認"
            else:
                value_key="score" if is_fg else "close"
                change_key="band" if is_fg else "change"
                if value_key not in screenshot_fields or is_cfd:
                    item["display"]="待確認"
                if change_key not in screenshot_fields or is_cfd:
                    item["change_display"]="待確認"
            src["verification_status"]="PENDING"
            src["read_status"]=obs.get("read_status") or obs.get("status") or "PENDING"
            src["source_page_fetched"]=bool(obs.get("source_page_fetched"))
            pending.append(f"{group}/{name}")
            continue
        fmt=src["_stage2_format"]; close_spec=fmt["close"]; change_spec=fmt["change"]
        raw_close=obs["observed_value"]; raw_change=obs["observed_change"]
        if group in ("energy","metals"):
            contract_label=str(obs.get("contract_label") or "").strip()
            if not contract_label:
                row_text=str(obs.get("observed_row_text") or "")
                match=re.search(r"\s-\s(.+?)\s*\|\s*[-+]?\d",row_text)
                if match:
                    contract_label=match.group(1).strip()
            if contract_label:
                item["contract_label"]=contract_label
        close_num=_decimal(raw_close); src["close_value"]=float(close_num)
        src["daily_change_percent"]=float(_decimal(raw_change)) if not is_fg else None
        src["history_close"]=float(close_num) if group not in ("energy","metals") else _fmt(raw_close,close_spec)
        if group=="sectors":
            change_text=_fmt(raw_change,change_spec,force_sign=True)
            src["history_change"]=float(_decimal(raw_change))
            src["change_display"]=change_text
            out["sectors"][name]=change_text
        elif is_fg:
            score=int(close_num)
            band=str(raw_change)
            src["score_value"]=score; src["source_score_value"]=score
            src["cnn_target_date_score"]=score; src["band"]=band
            src["history_close"]=score; src["history_change"]=None
            item["display"]=str(score); item["change_display"]=band
        else:
            item["display"]=_fmt(raw_close,close_spec)
            if group=="bonds":
                pct=_decimal(raw_change)
                previous=close_num/(Decimal(1)+pct/Decimal(100))
                bp=(close_num-previous)*Decimal(100)
                bp_spec={"decimals":1,"commas":False,"plus":True,"prefix":"","suffix":""}
                item["change_display"]=_fmt(bp,bp_spec)+" bp"
                src["history_change"]=float(pct)
            else:
                change_text=_fmt(raw_change,change_spec,force_sign=True)
                item["change_display"]=change_text
                src["history_change"]=change_text if group in ("energy","metals") else float(_decimal(raw_change))
        if group=="risk" and name=="fear_greed":
            source_url=obs.get("source_url","")
            if source_url in (src.get("approved_primary_urls") or []):
                obs["source_role"]="PRIMARY"
            elif source_url in (src.get("approved_backup_urls") or []):
                obs["source_role"]="BACKUP_1" if "fgscore.com" in source_url else "BACKUP_2"
        backup_verified=obs.get("source_role") in ("BACKUP_1","BACKUP_2","BACKUP","SECONDARY")
        if screenshot:
            # A user screenshot is a first-class evidence method, not a claim that
            # the primary Investing.com page was fetched during this run.
            src["verification_status"]="VERIFIED"
            src["source_role"]="USER_PROVIDED_SCREENSHOT"
            src.pop("verified_source_role",None)
        else:
            src["verification_status"]="BACKUP_VERIFIED" if backup_verified else "VERIFIED"
            if group=="risk" and name=="fear_greed":
                if obs.get("read_method")=="CNN_OFFICIAL_CURRENT_DASHBOARD":
                    src["name"]="CNN Business Fear & Greed Index"
                    src["url"]=obs.get("source_url")
                    src["source_role"]="PRIMARY"
                    src["quote_type"]="cnn_fear_greed_current_score"
                    src["instrument_identity"]="CNN Fear & Greed Index"
                elif obs.get("read_method")=="CHATGPT_WEB_OPEN_HISTORICAL_PAGE":
                    src["url"]=obs.get("source_url")
                    src["source_role"]="BACKUP_1"
                    src["quote_type"]="third_party_provider_index"
                    src["instrument_identity"]="CNN Fear & Greed Index provider score"
                    src["name"]="FGScore | CNN Provider Index" if "fgscore.com" in obs.get("source_url","") else "Financial Context | CNN Provider Index"
            is_move_tradingview_backup = (
                group=="risk" and name=="move"
                and obs.get("source_type")=="TRADINGVIEW_HISTORICAL_PAGE"
            )
            if not is_move_tradingview_backup:
                src["source_role"]=obs.get("source_role") or src.get("source_role") or "PRIMARY"
            if backup_verified:
                src["verified_source_role"]=obs.get("source_role") or "BACKUP_1"
                src["evidence_source_url"]=obs.get("evidence_source_url") or obs.get("attempt_url")
            if group=="risk" and name=="move" and obs.get("source_type")=="TRADINGVIEW_HISTORICAL_PAGE":
                src["verified_source_name"]="TradingView ICE:MOVE"
                src["verified_source_url"]=obs.get("source_url")
        src["data_date"]=target_date
        src["checked_at_tw"]=obs.get("finished_at_tw") or obs.get("captured_at_taipei")
        src["read_method"]=obs.get("read_method")
        src["read_status"]=obs.get("read_status") or "CURRENT_RUN_OBSERVATION_CONFIRMED"
        src["observed_value"]=raw_close; src["observed_change"]=raw_change
        src["instrument_identity"]=obs.get("instrument_identity")
        src["source_page_fetched"]=bool(obs.get("source_page_fetched"))
        src["browser_observation_record_sha256"]=obs.get("observation_record_sha256")
        if group=="risk" and name=="fear_greed":
            src["score_value"]=raw_close
            src["score_band"]=raw_change
            src["band"]=raw_change
            src["observation_record_status"]="VERIFIED"
            src["display_value_matches_saved_observation"]=True
            src["verified_at_tw"]=src["checked_at_tw"]
            if obs.get("source_url") in (src.get("approved_primary_urls") or []):
                src["source_score_value"]=raw_close
                src["backup_source_score_value"]=None
                src["cross_check"]={"status":"OFFICIAL_CURRENT_DASHBOARD_READ","note":"Current CNN dashboard score and band were read directly; previous_close was not substituted."}
            else:
                src["source_score_value"]=None
                src["backup_source_score_value"]=raw_close
                src["cross_check"]={"status":"DATE_MAPPING_UNRESOLVED","note":"Official CNN current dashboard was unavailable; approved CNN provider-index backup used."}
        src.pop("_stage2_format",None)
        verified+=1
    out["stage2_market_bootstrap"]={"status":"POPULATED" if not pending else "POPULATED_WITH_NOTES",
        "preexisting_market_values_used":False,"row_count":44,"verified_count":verified,
        "pending_count":len(pending),"pending_rows":pending,"report_date":out["report_date"],
        "trading_date":out["trading_date"],"observation_bundle_sha256":payload.get("bundle_sha256")}
    return out

def main():
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest="mode",required=True)
    b=sub.add_parser("blank"); b.add_argument("--data",required=True); b.add_argument("--output",required=True)
    t=sub.add_parser("task"); t.add_argument("--data",required=True); t.add_argument("--output",required=True); t.add_argument("--report-date"); t.add_argument("--target-trading-date")
    a=sub.add_parser("apply"); a.add_argument("--data",required=True); a.add_argument("--observations",required=True); a.add_argument("--output",required=True)
    args=p.parse_args()
    source=json.loads(Path(args.data).read_text(encoding="utf-8"))
    if args.mode=="blank": result=blank_fixture(source)
    elif args.mode=="task": result=build_task_stage2(source,args.report_date,args.target_trading_date)
    else:
        observation_path=Path(args.observations)
        payload=json.loads(observation_path.read_text(encoding="utf-8"))
        payload["bundle_sha256"]=hashlib.sha256(observation_path.read_bytes()).hexdigest()
        result=populate_fixture(source,payload)
    path=Path(args.output); path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    summary=result.get("stage2_market_bootstrap",{})
    print(json.dumps({"output":str(path),"status":summary.get("status", "TASK_READY" if args.mode=="task" else None),"item_count":len(result.get("items", [])) if args.mode=="task" else 44,"verified_count":summary.get("verified_count",0),"pending_count":summary.get("pending_count",0),"preexisting_market_values_used":summary.get("preexisting_market_values_used")},ensure_ascii=False))

if __name__=="__main__": main()
