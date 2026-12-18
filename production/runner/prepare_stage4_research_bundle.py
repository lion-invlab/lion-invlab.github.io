#!/usr/bin/env python3
"""Build a deterministic, Run-bound research packet for Stage 4 editorial generation."""
from __future__ import annotations
import argparse, hashlib, json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[2]
MARKET_GROUPS=("global_markets","sectors","sector_sources","bonds","fx","energy","metals","risk","fedwatch")
POLITICAL_DOMAINS=("us_policy","us_china","geopolitics","trade_sanctions","major_economies","energy_resources")

def sha(path:Path)->str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read_json(path:Path)->dict:
    return json.loads(path.read_text(encoding="utf-8"))

def market_digest(data:dict)->str:
    groups={key:data.get(key) for key in MARKET_GROUPS}
    raw=json.dumps(groups,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
    return hashlib.sha256(raw).hexdigest()

def market_rows(data:dict)->tuple[list[dict],list[dict]]:
    rows=[]; unresolved=[]
    for group in ("global_markets","bonds","fx","energy","metals","risk"):
        for name,item in (data.get(group) or {}).items():
            source=item.get("source") or {}
            row={"group":group,"name":name,"display":item.get("display"),
                 "change_display":item.get("change_display"),
                 "verification_status":source.get("verification_status","MISSING"),
                 "data_date":source.get("data_date"),"quote_type":source.get("quote_type"),
                 "source_name":source.get("name"),"source_url":source.get("url"),
                 "instrument_identity":source.get("instrument_identity")}
            rows.append(row)
            if row["verification_status"] not in ("VERIFIED","BACKUP_VERIFIED"):
                unresolved.append(row)
    for name,value in (data.get("sectors") or {}).items():
        source=(data.get("sector_sources") or {}).get(name) or {}
        row={"group":"sectors","name":name,"display":value,
             "change_display":source.get("change_display"),
             "verification_status":source.get("verification_status","MISSING"),
             "data_date":source.get("data_date"),"quote_type":source.get("quote_type"),
             "source_name":source.get("name"),"source_url":source.get("url"),
             "instrument_identity":source.get("instrument_identity")}
        rows.append(row)
        if row["verification_status"] not in ("VERIFIED","BACKUP_VERIFIED"):
            unresolved.append(row)
    return rows,unresolved

def read_optional(path:Path, default):
    if path.is_symlink() or not path.is_file():
        return default
    return read_json(path)

def _compact(value, limit=320):
    if isinstance(value,str):
        value=" ".join(value.split())
        return value if len(value)<=limit else value[:limit-1]+"…"
    return value

def _project_events(doc, fields, limit):
    values=doc.get("events",[]) if isinstance(doc,dict) else []
    return [{k:_compact(item.get(k),140 if k=="impact" else 90 if k in ("previous","forecast","actual") else 100 if k in ("eps_comparison_reason","revenue_comparison_reason","eps_actual_display","eps_estimate_display","revenue_actual_display","revenue_estimate_display") else 140 if k=="source_url" else 100)
             for k in fields if item.get(k) is not None}
            for item in values[:limit] if isinstance(item,dict)]

def _candidate_news(data, run_dir):
    source_doc=read_optional(run_dir/"stage4-news-candidates.json",{})
    raw=list(source_doc.get("items",[])) if isinstance(source_doc,dict) else []
    raw+=(data.get("focus_news") or [])+(data.get("headlines") or [])
    result=[]; seen_ids=set(); seen_links=set(); seen_titles=set()
    def add(item, prefix=""):
        if not isinstance(item,dict) or len(result)>=30: return
        title=_compact(item.get("title") or item.get("headline") or item.get("name") or item.get("company"),180)
        link=str(item.get("url") or item.get("link") or item.get("source_url") or "").strip()
        publisher=_compact(item.get("source") or item.get("source_name") or item.get("publisher"),70)
        if not publisher and link.startswith("https://"): publisher=link.split("/")[2]
        published=_compact(item.get("published_at") or item.get("date") or item.get("published_date") or item.get("event_date"),40)
        if not title or not publisher or not published or not link.startswith("https://"): return
        canonical_link=link.split("#",1)[0].split("?",1)[0].rstrip("/").casefold()
        canonical_title=" ".join(str(title).casefold().split())
        if canonical_link in seen_links or canonical_title in seen_titles: return
        ident=str(item.get("id") or hashlib.sha256((title+"|"+link).encode()).hexdigest()[:12])
        if prefix and not item.get("id"): ident=prefix+ident
        if ident in seen_ids: return
        seen_ids.add(ident); seen_links.add(canonical_link); seen_titles.add(canonical_title)
        result.append({"id":ident,"title":title,"source":publisher,"date":published,"link":link})
    for item in raw: add(item)
    if len(result)<25:
        for filename,prefix in (("calendar.json","cal-"),("earnings.json","earn-")):
            doc=read_optional(run_dir/filename,{})
            for event in doc.get("events",[]) if isinstance(doc,dict) else []:
                add(event,prefix)
                if len(result)>=30: break
            if len(result)>=30: break
    def priority(item):
        source=str(item.get("source") or "").casefold(); link=str(item.get("link") or "").casefold()
        if "鉅亨" in source or "cnyes.com" in link: return 0
        if "investing.com" in source or "investing.com" in link: return 1
        if "reuters" in source or "reuters.com" in link or "ap " in source or "apnews.com" in link: return 2
        return 3
    result.sort(key=priority)
    return result[:25]

def build_bundle(run_dir:Path,root:Path=ROOT)->dict:
    context=read_json(run_dir/"run-context.json"); data=read_json(run_dir/"report-data.json")
    run_id=context.get("run_id")
    if run_id!=run_dir.name: raise ValueError("Run ID does not match the Run directory")
    report_date=date.fromisoformat(context["report_date"])
    if data.get("report_date")!=context["report_date"] or data.get("trading_date")!=context["trading_date"]:
        raise ValueError("Run dates do not match the working report data")
    rows,unresolved=market_rows(data); compact_rows=[]
    keep=("group","name","display","change_display","verification_status","data_date","source_name")
    for row in rows: compact_rows.append({k:_compact(row.get(k),180) for k in keep if row.get(k) is not None})
    counts={}
    for row in compact_rows:
        status=row.get("market_data_status") or row.get("verification_status") or "MISSING"
        counts[status]=counts.get(status,0)+1
    unresolved_compact=[{"group":r.get("group"),"name":r.get("name"),"status":r.get("verification_status","MISSING")} for r in compact_rows if r.get("verification_status") not in ("VERIFIED","BACKUP_VERIFIED")]
    cal=read_optional(run_dir/"calendar.json",{}); prior_cal=read_optional(run_dir/"last-week-calendar.json",{})
    earn=read_optional(run_dir/"earnings.json",{}); prior_earn=read_optional(run_dir/"last-week-earnings.json",{})
    cf=("id","date","event_date","region","name","stars","time_known","status","previous","forecast","actual","source_name")
    ef=("id","date","event_date","company","ticker","industry","stars","session","time_type","time_known","status","reporting_period","eps_actual_display","eps_estimate_display","eps_comparison_status","eps_comparison_reason","revenue_actual_display","revenue_estimate_display","revenue_comparison_status","revenue_comparison_reason","source_name")
    ce=_project_events(cal,cf,100); pce=_project_events(prior_cal,cf,40)
    ee=_project_events(earn,ef,80); pee=_project_events(prior_earn,ef,40)
    terms=("fed","federal reserve","fomc","powell","聯準會","聯儲","鮑爾","央行官員","媒體訪談","訪談","interview")
    raw_calendar=(cal.get("events",[]) if isinstance(cal,dict) else [])+(prior_cal.get("events",[]) if isinstance(prior_cal,dict) else [])
    fed=[{k:_compact(e.get(k),120 if k=="impact" else 160) for k in ("id","date","event_date","name","source_url","source_name","impact") if e.get(k) is not None} for e in raw_calendar if isinstance(e,dict) and any(t.casefold() in " ".join(str(e.get(k,"")) for k in ("name","region","impact","source_name")).casefold() for t in terms)]
    production_date=date.fromisoformat(context.get("production_date") or (report_date-timedelta(days=2) if report_date.weekday()==0 else report_date).isoformat())
    start_day=report_date-timedelta(days=3 if report_date.weekday()==0 else 1)
    start_tw=datetime.combine(start_day,time(12,0)).isoformat(timespec="minutes")
    cutoff=(datetime.now(ZoneInfo("Asia/Taipei")).replace(second=0,microsecond=0).isoformat(timespec="minutes")
            if report_date.weekday()==0 else datetime.combine(production_date,time(5,25)).isoformat(timespec="minutes"))
    fw0=data.get("fedwatch") or {}
    fw={k:_compact(fw0.get(k),500) for k in ("status","target_meeting","current_target_range","probabilities","updated_at_tw","source_name","source_url","reason") if fw0.get(k) is not None}
    return {"schema_version":"1.0","bundle_type":"TAC_STAGE4_RESEARCH_DIGEST",
      "run_binding":{"run_id":run_id,"report_date":context["report_date"],"trading_date":context["trading_date"],"production_date":production_date.isoformat(),"timezone":"Asia/Taipei"},
      "market_snapshot_sha256":market_digest(data),
      "frozen_market_summary":{"row_count":len(compact_rows),"rows":compact_rows,"unresolved_rows":unresolved_compact,"market_status_counts":counts,"fedwatch":fw},
      "calendar":{"current_week":ce,"previous_week":pce},
      "earnings":{"current_week":ee,"previous_week":pee,"classification_timezone":"Asia/Taipei","cutoff":"05:25","cutoff_taipei":context["report_date"]+" 05:25"},
      "fed_schedule":{"events":fed,"includes_media_interviews":True},
      "candidate_news":_candidate_news(data,run_dir),
      "news_window":{"start_taipei":start_tw,"cutoff_taipei":cutoff,"rule":"Original publication time in Asia/Taipei; report-date and earnings classification use 05:25 Taipei cutoff. Monday report reviews prior week."},
      "notes":{"news_priority":["鉅亨網","Investing.com"],"international_primary":["Reuters","AP"],"deduplicate":"Same event appears once across focus_news and headlines."}}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--run-dir",required=True)
    args=ap.parse_args()
    run_dir=Path(args.run_dir)
    if not run_dir.is_absolute():run_dir=ROOT/run_dir
    runs=ROOT/"production/runs"
    if runs.is_symlink() or runs.resolve()!=runs.absolute() or run_dir.is_symlink():
        raise SystemExit("Research bundle run directory must be a direct non-symlink child of production/runs")
    run_dir=run_dir.resolve()
    if run_dir.parent!=runs.resolve():
        raise SystemExit("Research bundle run directory must be a direct child of production/runs")
    bundle=build_bundle(run_dir)
    output=run_dir/"stage4-research-bundle.json"
    raw=(json.dumps(bundle,ensure_ascii=False,separators=(",",":"))+"\n").encode("utf-8")
    if len(raw)>50000: raise SystemExit(f"Stage 4 digest exceeds 50 KB: {len(raw)} bytes")
    output.write_bytes(raw)
    receipt={"status":"PASS","run_id":bundle["run_binding"]["run_id"],"report_date":bundle["run_binding"]["report_date"],
             "trading_date":bundle["run_binding"]["trading_date"],
             "market_snapshot_sha256":bundle["market_snapshot_sha256"],
             "bundle_path":str(output.relative_to(ROOT)),
             "bundle_sha256":sha(output),"size_bytes":output.stat().st_size,
             "market_rows":bundle["frozen_market_summary"]["row_count"],
             "unresolved_market_rows":len(bundle["frozen_market_summary"]["unresolved_rows"]),
             "candidate_news":len(bundle["candidate_news"]),
             "calendar_events":len(bundle["calendar"]["current_week"]),
             "earnings_events":len(bundle["earnings"]["current_week"]),
             "fed_schedule_events":len(bundle["fed_schedule"]["events"])}
    (run_dir/"stage4-research-bundle-receipt.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(receipt,ensure_ascii=False,indent=2))

if __name__=="__main__":main()
