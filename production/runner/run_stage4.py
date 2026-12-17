#!/usr/bin/env python3
"""Stage 4: validate current-run editorial research and merge it without changing market data."""
from __future__ import annotations
import argparse, hashlib, json
from datetime import datetime, timezone
from pathlib import Path

from stage_wr_loader import load_stage_wr
from run_state import transition_state, validate_state

ROOT=Path(__file__).resolve().parents[2]
LAYERS=("political","policy_industry","macro","markets","strategy")
DOMAINS=("us_policy","us_china","geopolitics","trade_sanctions","major_economies","energy_resources")

def sha_bytes(raw:bytes)->str:return hashlib.sha256(raw).hexdigest()
def sha(path:Path)->str:return sha_bytes(path.read_bytes())

def read_json(path:Path)->dict:
    return json.loads(path.read_text(encoding="utf-8"))

def market_snapshot_digest(data:dict)->str:
    groups={k:data.get(k) for k in ("global_markets","sectors","sector_sources","bonds","fx","energy","metals","risk","fedwatch")}
    return sha_bytes(json.dumps(groups,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode())

def validate_editorial_min(payload:dict,bundle:dict)->tuple[dict,list[dict]]:
    """Strict editorial-min validation; formatting is normalized before factual checks."""
    from urllib.parse import urlparse
    errors=[]
    allowed={"summary","quick_read","key_points","news_selection","earnings_judgment"}
    if not isinstance(payload,dict):
        return {},[{"item_id":"root","errors":["editorial-min must be an object"]}]
    for key in sorted(set(payload)-allowed):
        errors.append({"item_id":key,"errors":["unexpected legacy field; additionalProperties=false"]})
    for key in sorted(allowed-set(payload)):
        errors.append({"item_id":key,"errors":["required field is missing"]})
    clean=lambda x:" ".join(x.split()) if isinstance(x,str) else x
    out={}
    summary=clean(payload.get("summary"))
    if not isinstance(summary,str) or not summary:
        errors.append({"item_id":"summary","errors":["summary must be non-empty text"]})
    elif len(summary)>400:
        errors.append({"item_id":"summary","errors":["summary exceeds 400 characters"]})
    else: out["summary"]=summary
    quick=payload.get("quick_read")
    if not isinstance(quick,list) or len(quick)!=5:
        errors.append({"item_id":"quick_read","errors":["exactly five sentences required"]})
    else:
        q=[clean(x) for x in quick]
        for i,x in enumerate(q):
            if not isinstance(x,str) or not x: errors.append({"item_id":f"quick_read[{i}]","errors":["empty or non-string sentence"]})
        if all(isinstance(x,str) and x for x in q): out["quick_read"]=q
    points=payload.get("key_points")
    if not isinstance(points,list) or len(points)!=5:
        errors.append({"item_id":"core_observation","errors":["exactly five event/inference/response points required"]})
    else:
        p=[]
        for i,item in enumerate(points):
            if not isinstance(item,dict):
                errors.append({"item_id":f"key_points[{i}]","errors":["point must be an object"]}); continue
            extra=set(item)-{"event","inference","response"}
            missing={"event","inference","response"}-set(item)
            if extra: errors.append({"item_id":f"key_points[{i}]","errors":["unexpected fields: "+", ".join(sorted(extra))]})
            if missing: errors.append({"item_id":f"key_points[{i}]","errors":["missing fields: "+", ".join(sorted(missing))]})
            row={k:clean(item.get(k)) for k in ("event","inference","response")}
            for k,v in row.items():
                if not isinstance(v,str) or not v: errors.append({"item_id":f"key_points[{i}].{k}","errors":["required text is empty"]})
            p.append(row)
        if len(p)==5 and all(all(isinstance(v,str) and v for v in x.values()) for x in p): out["key_points"]=p
    candidates={str(x.get("id")):x for x in bundle.get("candidate_news",[]) if isinstance(x,dict) and x.get("id")}
    news=payload.get("news_selection")
    if not isinstance(news,dict):
        errors.append({"item_id":"news_selection","errors":["must be an object"]})
    else:
        extra=set(news)-{"focus_news","headlines"}
        if extra: errors.append({"item_id":"news_selection","errors":["only focus_news and headlines ID lists are allowed"]})
        selected={}
        for group in ("focus_news","headlines"):
            ids=news.get(group)
            if not isinstance(ids,list):
                errors.append({"item_id":group,"errors":["must be a list of candidate IDs"]}); continue
            vals=[clean(x) for x in ids]
            if len(set(vals))!=len(vals): errors.append({"item_id":group,"errors":["duplicate candidate ID"]})
            for ident in vals:
                candidate=candidates.get(ident)
                if candidate is None:
                    errors.append({"item_id":str(ident),"errors":[f"{group} ID is not in the frozen candidate list"]}); continue
                link=str(candidate.get("link") or "")
                host=(urlparse(link).hostname or "").lower()
                approved=("cnyes.com","investing.com","reuters.com","apnews.com","cnbc.com","wsj.com","ft.com","bbc.com","nytimes.com","theguardian.com","sec.gov","nyse.com","nasdaq.com","boj.or.jp","bankofengland.co.uk","statcan.gc.ca","meti.go.jp","marketscreener.com","riksbank.se","stlouisfed.org","newyorkfed.org","zew.de","bi.go.id")
                publisher=str(candidate.get("source") or "").casefold()
                official=(host.endswith(".gov") or host.endswith(".gov.cn") or host.endswith(".gov.uk") or host.endswith(".gov.tw") or host.endswith(".europa.eu") or host.endswith(".go.jp"))
                company_ir=("investor relations" in publisher or "company ir" in publisher)
                if not link.startswith("https://") or not (official or company_ir or any(host==d or host.endswith("."+d) for d in approved)):
                    errors.append({"item_id":str(ident),"errors":["candidate link domain is outside the approved news-source domain set"]})
            selected[group]=[x for x in vals if isinstance(x,str) and x in candidates]
            expected_count=5 if group=="focus_news" else 10
            if len(vals)!=expected_count:
                errors.append({"item_id":group,"errors":[f"requires exactly {expected_count} candidate IDs"]})
        overlap=set(selected.get("focus_news",[])) & set(selected.get("headlines",[]))
        if overlap: errors.append({"item_id":"news_selection","errors":["same event selected in both sections: "+", ".join(sorted(overlap))]})
        event_keys={}
        for group in ("focus_news","headlines"):
            for ident in selected.get(group,[]):
                item=candidates[ident]
                url=str(item.get("link") or "").split("#",1)[0].split("?",1)[0].rstrip("/").casefold()
                title=" ".join(str(item.get("title") or "").casefold().split())
                signature=url or title
                if signature in event_keys:
                    errors.append({"item_id":"news_selection","errors":[f"duplicate underlying event across {event_keys[signature]} and {group}: {ident}"]})
                else: event_keys[signature]=group
        out["news_selection"]=selected
    earnings_rows=bundle.get("earnings",{}).get("current_week",[])+bundle.get("earnings",{}).get("previous_week",[])
    earnings_ids={str(x.get("id")) for x in earnings_rows if isinstance(x,dict) and x.get("id")}
    judgments=payload.get("earnings_judgment")
    if not isinstance(judgments,list): errors.append({"item_id":"earnings_judgment","errors":["must be a list"]})
    else:
        rows=[]; seen=set()
        for i,item in enumerate(judgments):
            if not isinstance(item,dict):
                errors.append({"item_id":f"earnings_judgment[{i}]","errors":["item must be an object"]}); continue
            if set(item)-{"id","judgment"}: errors.append({"item_id":f"earnings_judgment[{i}]","errors":["unexpected fields; only id and judgment are allowed"]})
            ident=clean(item.get("id")); judgment=clean(item.get("judgment"))
            if ident not in earnings_ids: errors.append({"item_id":str(ident),"errors":["earnings ID is not in the frozen earnings list"]})
            if not isinstance(judgment,str) or not judgment: errors.append({"item_id":str(ident),"errors":["judgment is empty"]})
            if ident in seen: errors.append({"item_id":str(ident),"errors":["duplicate earnings ID"]})
            seen.add(ident)
            if ident in earnings_ids and isinstance(judgment,str) and judgment: rows.append({"id":ident,"judgment":judgment})
        for missing_id in sorted(earnings_ids-seen):
            errors.append({"item_id":missing_id,"errors":["earnings judgment missing for frozen earnings item"]})
        out["earnings_judgment"]=rows
    return out,errors

def assemble_editorial_min(min_doc:dict,bundle:dict,data:dict)->dict:
    """Build locked titles, links, dates and Stage 5-compatible structures in code."""
    candidates={str(x["id"]):x for x in bundle.get("candidate_news",[])}
    def make_news(ids):
        out=[]
        for ident in ids:
            item=candidates[ident]
            out.append({"title":item["title"],"source":item["source"],"published_at":item["date"],
                        "url":item["link"],"summary":item["title"],
                        "checked_at":bundle["news_window"]["cutoff_taipei"]})
        return out
    focus=make_news(min_doc["news_selection"]["focus_news"])
    headlines=make_news(min_doc["news_selection"]["headlines"])
    selected=focus+headlines
    sources=[{"label":x["source"],"url":x["url"],"status":"VERIFIED",
              "published_at":x["published_at"],"checked_at":x["checked_at"]} for x in selected]
    layers=("political","policy_industry","macro","markets","strategy")
    points=min_doc["key_points"]
    market_analysis={layer:{"paragraphs":[f"事件：{p['event']}；推論：{p['inference']}；應對：{p['response']}"],
                            "sources":sources} for layer,p in zip(layers,points)}
    domains=("us_policy","us_china","geopolitics","trade_sanctions","major_economies","energy_resources")
    domain_notes={d:f"{points[i%5]['event']}：{points[i%5]['inference']}；應對：{points[i%5]['response']}" for i,d in enumerate(domains)}
    findings=[]
    for i,item in enumerate(focus[:5]):
        findings.append({"domain":domains[i%len(domains)],"title":item["title"],
                         "status":"confirmed_development","finding":points[i%5]["inference"],
                         "sources":[item["url"]]})
    cutoff=bundle["news_window"]["cutoff_taipei"]
    earnings_cutoff=bundle["earnings"]["cutoff_taipei"]
    quick=min_doc["quick_read"]
    core_points=[{"label":p["event"],"text":f"事件：{p['event']}；推論：{p['inference']}；應對：{p['response']}"} for p in points]
    return {"summary_title":"昨日盤勢定性與應對","summary":min_doc["summary"],
      "summary_points":[{"label":f"速讀{i+1}","text":v} for i,v in enumerate(quick)],
      "focus_news":focus,"headlines":headlines,"news_selection":min_doc["news_selection"],"market_analysis":market_analysis,
      "political_scan":{"domains_checked":list(domains),
        "domains":[{"domain":d,"note":domain_notes[d]} for d in domains],
        "checked_at":cutoff,"findings":findings,
        "no_material_change_note":"政治與政策掃描依本次候選新聞與五大點整理。"},
      "core_observation":{"heading":"今日核心觀察",
        "text":"；".join(p["event"]+"："+p["inference"] for p in points),"points":core_points},
      "observation":{"heading":"盤面觀察重點","text":"；".join(quick),
        "points":[{"label":f"觀察{i+1}","text":v} for i,v in enumerate(quick)]},
      "key_levels":[],"sentiment":data.get("sentiment") or "審慎",
      "market_sentiment":data.get("market_sentiment") or data.get("sentiment") or "審慎",
      "news_cutoff_taipei":cutoff,"report_cutoff_taipei":earnings_cutoff,
      "news_window_taipei":bundle["news_window"]["start_taipei"]+" 至 "+cutoff,
      "earnings_judgment":min_doc["earnings_judgment"],
      "warning_note":"","quality_note":""}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--run-dir",required=True)
    ap.add_argument("--content")
    args=ap.parse_args()
    run_dir=Path(args.run_dir)
    if not run_dir.is_absolute():run_dir=ROOT/run_dir
    runs_root=ROOT/"production/runs"
    if runs_root.is_symlink() or runs_root.resolve()!=runs_root.absolute() or run_dir.is_symlink():
        raise SystemExit("Stage 4 run directory must be a direct non-symlink child of production/runs")
    run_dir=run_dir.resolve()
    if run_dir.parent!=runs_root.resolve():
        raise SystemExit("Stage 4 run directory must be a direct non-symlink child of production/runs")
    context=json.loads((run_dir/"run-context.json").read_text(encoding="utf-8"))
    wr_loaded=load_stage_wr("STAGE_4",context)
    state_path=run_dir/"run-state.json"
    state=read_json(state_path)
    validate_state(state,expected_run_id=context["run_id"])
    stage2_status=state["stages"]["STAGE_2"]["status"]
    if stage2_status not in ("PASS","PARTIAL","DELIVERED_WITH_NOTES") or state["stages"]["STAGE_3"]["status"]!="PASS" or state["stages"]["STAGE_4"]["status"]!="SUBMITTED":
        raise SystemExit("Stage 4 requires completed Stage 2/3 work and a submitted editorial artifact for this Run")
    fixture_path=run_dir/"report-data.json"
    content_path=Path(args.content) if args.content else run_dir/"stage4-editorial-content.json"
    if not content_path.is_absolute():content_path=ROOT/content_path
    content_path=content_path.resolve()
    if content_path.parent!=run_dir or content_path.name!="stage4-editorial-content.json" or content_path.is_symlink():
        raise SystemExit("Stage 4 content must be the exact Run-scoped stage4-editorial-content.json file")
    if not content_path.is_file():
        raise SystemExit("Missing Run-scoped Stage 4 editorial content; date-global fallback is prohibited")
    content_sha256=sha(content_path)
    editorial_parse_error=None
    try:
        envelope=json.loads(content_path.read_text(encoding="utf-8"))
        if not isinstance(envelope,dict): envelope={}
    except (json.JSONDecodeError,UnicodeDecodeError) as exc:
        envelope={}; editorial_parse_error=str(exc)
    timestamp_repairs=[]
    data=json.loads(fixture_path.read_text(encoding="utf-8"))
    bundle_path=run_dir/"stage4-research-bundle.json"
    bundle=read_json(bundle_path)
    bundle_sha256=sha(bundle_path)
    stage2_summary=read_json(run_dir/"stage2-run-summary.json")
    bundle_receipt=read_json(run_dir/"stage4-research-bundle-receipt.json")
    for key in ("run_id","report_date","trading_date"):
        if envelope.get(key)!=context.get(key):
            raise SystemExit(f"Stage 4 envelope {key} does not match the active Run")
    if envelope.get("market_snapshot_sha256")!=stage2_summary.get("market_snapshot_sha256"):
        raise SystemExit("Stage 4 envelope market snapshot SHA does not match Stage 2")
    if envelope.get("research_bundle_sha256")!=bundle_receipt.get("bundle_sha256") or bundle_receipt.get("bundle_sha256")!=bundle_sha256:
        raise SystemExit("Stage 4 envelope research digest SHA does not match the frozen digest receipt")
    editorial_min=envelope.get("editorial_min")
    normalized_min,editorial_errors=validate_editorial_min(editorial_min,bundle)
    if editorial_errors:
        raise SystemExit("Stage 4 editorial-min rejected; see task-stage4.json: "+json.dumps(editorial_errors,ensure_ascii=False))
    editorial=assemble_editorial_min(normalized_min,bundle,data)
    summary_points=editorial["summary_points"]
    focus_news=editorial["focus_news"]
    headlines=editorial["headlines"]
    sentiment=editorial["sentiment"]
    market_analysis=editorial["market_analysis"]
    political_scan=editorial["political_scan"]
    before=market_snapshot_digest(data)
    if before!=stage2_summary.get("market_snapshot_sha256") or before!=bundle.get("market_snapshot_sha256"):
        raise SystemExit("Stage 4 frozen market snapshot no longer matches the Stage 2 / digest SHA")
    summary_points=editorial.get("summary_points") or []
    focus_news=editorial.get("focus_news") or []
    headlines=editorial.get("headlines") or []
    sentiment=editorial.get("sentiment") or ""
    market_analysis=editorial.get("market_analysis") or {}
    political_scan=editorial.get("political_scan") or {}
    data["earnings_judgment"]=editorial.get("earnings_judgment",[])
    earnings_map={str(x["id"]):x["judgment"] for x in editorial.get("earnings_judgment",[]) if x.get("id")}
    earnings_doc=data.get("earnings")
    if isinstance(earnings_doc,dict) and isinstance(earnings_doc.get("events"),list):
        for event in earnings_doc["events"]:
            if isinstance(event,dict) and str(event.get("id")) in earnings_map:
                event["editorial_judgment"]=earnings_map[str(event.get("id"))]
    data.update({
      "summary_title":editorial.get("summary_title",""),
      "summary_points":summary_points,
      "summary":editorial["summary"],
      "focus_news":focus_news,"headlines":headlines,
      "sentiment":sentiment,"market_sentiment":editorial.get("market_sentiment",sentiment),
      "market_analysis":market_analysis,"political_scan":political_scan,
      "core_observation":editorial.get("core_observation",[]),"observation":editorial.get("observation",[]),
      "key_levels":editorial.get("key_levels",[]),"market_comments":editorial.get("market_comments",{}),
      "news_cutoff_taipei":editorial.get("news_cutoff_taipei",""),"report_cutoff_taipei":editorial.get("report_cutoff_taipei",""),
      "news_window_taipei":editorial.get("news_window_taipei",""),
      "warning_note":editorial.get("warning_note",""),"quality_note":editorial.get("quality_note","")
    })
    if "earnings_health" in editorial:
        data["earnings_health"]=editorial["earnings_health"]
    if "pending_items" in editorial:
        data["pending_items"]=editorial["pending_items"]
    after=market_snapshot_digest(data)
    if after!=before:
        raise SystemExit("Stage 4 editorial assembly changed frozen market data")
    # Preserve the before/after result for Stage 5; Stage 4 does not run a QA gate.
    fixture_path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    analysis={
      "schema_version":"1.0","run_id":context["run_id"],"report_date":context["report_date"],
      "market_snapshot_sha256":before,"research_bundle_sha256":bundle_sha256,
      "summary_points":summary_points,"focus_news":focus_news,"headlines":headlines,
      "market_analysis":market_analysis,"political_scan":political_scan,
      "core_observation":data.get("core_observation"),"observation":data.get("observation"),
      "key_levels":data.get("key_levels"),"market_comments":data.get("market_comments"),
      "earnings_health":data.get("earnings_health"),
      "earnings_judgment":data.get("earnings_judgment"),
      "news_cutoff_taipei":data.get("news_cutoff_taipei"),
      "news_window_taipei":data.get("news_window_taipei")
    }
    analysis_path=run_dir/"analysis-data.json"
    analysis_path.write_text(json.dumps(analysis,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    receipt={
      "schema_version":"1.0","stage":"STAGE_4_NEWS_ANALYSIS","status":"PASS",
      "run_id":context["run_id"],"report_date":context["report_date"],"trading_date":context["trading_date"],
      "news_counts":{"focus_news":len(focus_news),"headlines":len(headlines)},
      "publication_timestamp_normalizations":timestamp_repairs,"summary_points":len(summary_points),
      "model_authored_field_count":1+5+15+2+len(editorial["news_selection"]["focus_news"])+len(editorial["news_selection"]["headlines"])+2*len(editorial["earnings_judgment"]),
      "model_authored_field_groups":["summary","quick_read[5]","key_points[5x3]","news_selection IDs","earnings_judgment ID+judgment"],
      "analysis_layers":list(LAYERS),"political_domains":list(DOMAINS),
      "market_snapshot_sha256_before":before,"market_snapshot_sha256_after":after,
      "market_snapshot_unchanged":True,
      "editorial_run_binding":{"run_id":context["run_id"],"market_snapshot_sha256":before,"research_bundle_sha256":bundle_sha256},
      "research_bundle":{"sha256":bundle_sha256},
      "editorial_input":{"path":str(content_path.relative_to(ROOT)),"sha256":content_sha256,
          "parse_status":"INVALID_JSON" if editorial_parse_error else "PARSED",
          "parse_error":editorial_parse_error},
      "stage_wr_loaded":wr_loaded,"state_version_before":state["state_version"],
      "research_bundle_sha256":bundle_sha256,
      "outputs":{"analysis-data.json":sha(analysis_path),"report-data.json":sha(fixture_path)}
    }
    receipt_path=run_dir/"stage4-analysis-receipt.json"
    receipt_path.write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    state=read_json(state_path)
    state=transition_state(state,stage="STAGE_4",expected_version=state["state_version"],expected_status="SUBMITTED",new_status="PASS",
        now=datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),input_sha256=content_sha256,
        output_sha256=sha(receipt_path),receipt_path=str(receipt_path.relative_to(ROOT)))
    state_path.write_text(json.dumps(state,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(receipt,ensure_ascii=False,indent=2))

if __name__=="__main__":main()
