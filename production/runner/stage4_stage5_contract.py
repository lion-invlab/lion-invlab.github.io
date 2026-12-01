"""Canonical Stage 4 -> Stage 5 handoff normalization and validation."""
from __future__ import annotations
import copy, re
from datetime import datetime
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UNKNOWN_TZ_SENTINEL = "無法換算（原文未標示時區）"
LAYERS = ("political", "policy_industry", "macro", "markets", "strategy")
DOMAINS = ("us_policy", "us_china", "geopolitics", "trade_sanctions", "major_economies", "energy_resources")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")

def _valid_https(value):
    p=urlparse(str(value or ""))
    return p.scheme=="https" and bool(p.netloc)

def _taipei_time(item):
    raw=str(item.get("published_at") or item.get("published_at_source") or "").strip()
    zone=str(item.get("source_timezone") or "").strip()
    if not raw:
        return UNKNOWN_TZ_SENTINEL
    if zone in ("未標示", "頁面顯示時間；未標示時區", "unknown", "unspecified"):
        return UNKNOWN_TZ_SENTINEL
    try:
        dt=datetime.fromisoformat(raw.replace("Z","+00:00"))
        if dt.tzinfo is None:
            try: tz=ZoneInfo(zone)
            except (ZoneInfoNotFoundError, ValueError): return "無法換算（來源時區待確認）"
            dt=dt.replace(tzinfo=tz)
        return dt.astimezone(ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d %H:%M")
    except (ValueError, TypeError):
        return "無法換算（發布時間格式待確認）"

def normalize_builder_input(source: dict) -> dict:
    """Return a deep-copied Builder payload; never mutate Stage 4 source JSON."""
    data=copy.deepcopy(source)
    for key in ("focus_news","headlines"):
        for index,item in enumerate(data.get(key) or []):
            if not isinstance(item,dict):
                raise ValueError(f"{key}[{index}] must be an object")
            item.setdefault("published_at_source", item.get("published_at") or "")
            if not item.get("published_at_tw"):
                item["published_at_tw"]=_taipei_time(item)
    for layer,payload in (data.get("market_analysis") or {}).items():
        for index,item in enumerate(payload.get("sources") or []):
            if not isinstance(item,dict):
                raise ValueError(f"market_analysis.{layer}.sources[{index}] must be an object")
            if not item.get("label") and item.get("source"):
                item["label"]=item["source"]
            if not item.get("status"):
                item["status"]="PENDING"
    return data

def validate_handoff(data: dict, context: dict | None = None) -> list[str]:
    errors=[]
    def require(condition,path,message):
        if not condition: errors.append(f"{path}: {message}")
    for key in ("run_id","report_date","trading_date"):
        require(bool(data.get(key)),key,"required")
        if context is not None: require(data.get(key)==context.get(key),key,"does not match active Run")
    for key in ("market_snapshot_sha256","research_bundle_sha256"):
        require(bool(HASH_RE.fullmatch(str(data.get(key) or ""))),key,"must be a 64-character lowercase SHA-256")
    require(len(data.get("summary_points") or [])==3,"summary_points","must contain exactly 3 items")
    for key,count in (("focus_news",5),("headlines",10)):
        items=data.get(key) or []
        require(len(items)==count,key,f"must contain exactly {count} items")
        for i,item in enumerate(items):
            path=f"{key}[{i}]"
            for field in ("title","summary","source","published_at_source","published_at_tw","checked_at"):
                require(bool(str(item.get(field) or "").strip()),f"{path}.{field}","required")
            require(_valid_https(item.get("url")),f"{path}.url","must be an absolute HTTPS URL")
    analysis=data.get("market_analysis") or {}
    require(set(analysis)==set(LAYERS),"market_analysis","must contain exactly five canonical layers")
    for layer in LAYERS:
        payload=analysis.get(layer) or {}
        require(bool(payload.get("paragraphs")) and all(str(x).strip() for x in payload.get("paragraphs",[])),f"market_analysis.{layer}.paragraphs","must be a non-empty string array")
        sources=payload.get("sources") or []
        require(bool(sources),f"market_analysis.{layer}.sources","must be non-empty")
        for i,item in enumerate(sources):
            path=f"market_analysis.{layer}.sources[{i}]"
            require(bool(item.get("label")),f"{path}.label","required")
            require(_valid_https(item.get("url")),f"{path}.url","must be an absolute HTTPS URL")
            require(item.get("status") in ("VERIFIED","REFERENCE","PENDING"),f"{path}.status","must be VERIFIED, REFERENCE or PENDING")
            require(bool(item.get("published_at") or item.get("checked_at")),path,"published_at or checked_at required")
    scan=data.get("political_scan") or {}
    require(bool(scan.get("checked_at")),"political_scan.checked_at","required")
    require(scan.get("domains_checked")==list(DOMAINS),"political_scan.domains_checked","must contain the six canonical domains in order")
    require(isinstance(scan.get("findings"),list),"political_scan.findings","must be an array")
    if scan.get("findings")==[]: require(bool(scan.get("no_material_change_note")),"political_scan.no_material_change_note","required when findings is empty")
    for key in ("news_window_taipei","news_cutoff_taipei"):
        value=str(data.get(key) or "")
        require(bool(re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}",value)),key,"must be Taipei YYYY-MM-DD HH:MM without offset")
    return errors
