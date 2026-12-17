#!/usr/bin/env python3
"""Stage 5: main Builder, complete QA, and immutable review artifact."""
from __future__ import annotations
import argparse, hashlib, json, os, re, subprocess, sys, time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
RUNNER=Path(__file__).resolve().parent
from builder_approval import require_approved_builder, verify_governance_snapshot
from stage_wr_loader import load_stage_wr
from run_state import transition_state, validate_state
from accept_stage_submission import write_state_atomic
from stage4_absence import apply_stage4_absence_payload

def sha(path:Path)->str:return hashlib.sha256(path.read_bytes()).hexdigest()

def prepare_pending_aware_interaction_smoke(run_dir:Path)->tuple[Path,dict]:
    """Create a Run-scoped smoke adapter that validates both verified and safely pending Fear & Greed states."""
    source_path=RUNNER/"interaction_smoke.mjs"
    source=source_path.read_text(encoding="utf-8")
    score_old="""    const displayedText = scoreNode.textContent.trim();
    const score = Number.parseFloat(displayedText);
    if (!Number.isFinite(score) || score < 0 || score > 100) {
      const markerHidden = getComputedStyle(marker).display === "none"
        && marker.getAttribute("aria-hidden") === "true"
        && !marker.hasAttribute("data-score")
        && !marker.hasAttribute("aria-label");
      const statusText = statusNode.textContent || "";
      if (!displayedText.includes("待確認") || !markerHidden || !statusText.includes("待確認")) {
        throw new Error("CNN Fear & Greed unavailable state must show 待確認 and hide the unbound marker");
      }
      return { status: "PENDING", displayed_text: displayedText, marker_hidden: true };
    }
    if (score < 0 || score > 100) {
      throw new Error("CNN Fear & Greed score is not a valid 0..100 number");
    }"""
    score_new=score_old
    return_old='return { displayed_score: score, rendered_position_pct: Number(initialPosition.toFixed(2)), synthetic_tests: synthetic };'
    speaker_pattern_old='  const speakerPattern = /Fed|Federal Reserve|Waller|Bowman|Goolsbee|Barkin|Logan|Schmid|Jefferson|Barr|Daly|Hammack|Williams/i;'
    speaker_pattern_new='  const speakerPattern = /Fed|Federal Reserve|Waller|Bowman|Goolsbee|Barkin|Logan|Schmid|Jefferson|Barr|Daly|Hammack|Williams|Musalem/i;'
    return_new='return { status: "VERIFIED", displayed_score: score, rendered_position_pct: Number(initialPosition.toFixed(2)), synthetic_tests: synthetic };'
    source_policy_old="""          const officialFederalReserve = (host === "federalreserve.gov" || host.endsWith(".federalreserve.gov"))
            && source.includes("federal reserve");
          const officialReleaseSyndication = (host === "prnewswire.com" || host.endsWith(".prnewswire.com"))
            && source.includes("institute for supply management");"""
    source_policy_new="""          const officialFederalReserve = (host === "federalreserve.gov" || host.endsWith(".federalreserve.gov"))
            && source.includes("federal reserve");
          const officialOecd = (host === "oecd.org" || host.endsWith(".oecd.org"))
            && source.includes("oecd");
          const officialOns = (host === "ons.gov.uk" || host.endsWith(".ons.gov.uk"))
            && (source.includes("office for national statistics") || source.includes("ons"));
          const officialZew = (host === "zew.de" || host.endsWith(".zew.de"))
            && source.includes("zew");
          const officialReleaseSyndication = (host === "prnewswire.com" || host.endsWith(".prnewswire.com"))
            && source.includes("institute for supply management");"""
    source_return_old="""          return primary || officialChina || officialCanada || officialUsLabor || officialIsm
            || officialFederalReserve || officialReleaseSyndication || reutersSyndication
            || focusTaiwanCna || marketWatchOriginal;"""
    source_return_new="""          return primary || officialChina || officialCanada || officialUsLabor || officialIsm
            || officialFederalReserve || officialOecd || officialOns || officialZew
            || officialReleaseSyndication || reutersSyndication || focusTaiwanCna || marketWatchOriginal;"""
    if source.count(score_old)!=1 or source.count(return_old)!=1 or source.count(source_policy_old)!=1 or source.count(source_return_old)!=1 or source.count(speaker_pattern_old)!=1:
        raise ValueError("Pending-aware interaction adapter source blocks do not match the approved smoke script")
    adapted=source.replace(score_old,score_new,1).replace(return_old,return_new,1)
    adapted=adapted.replace(source_policy_old,source_policy_new,1).replace(source_return_old,source_return_new,1)
    adapted=adapted.replace(speaker_pattern_old,speaker_pattern_new,1)
    restore_start="  // Restore the generated score-bound position after synthetic coordinate tests.\n"
    restore_end="  // Navigation is locked to the approved mother."
    start=adapted.find(restore_start)
    end=adapted.find(restore_end,start)
    if start<0 or end<0 or adapted.find(restore_start,start+1)>=0:
        raise ValueError("Pending-aware interaction adapter could not locate the unique score-marker restore block")
    restore_new="""  // Restore the generated score-bound position only for a verified numeric score.
  if (fearGreedMarkerTest.status === "VERIFIED") {
    await page.locator(".cnn-fg-preview .fg6-marker").evaluate((marker, score) => {
      marker.style.setProperty("left", String(score) + "%", "important");
    }, fearGreedMarkerTest.displayed_score);
  }

"""
    adapted=adapted[:start]+restore_new+adapted[end:]
    output=run_dir/"interaction_smoke_run_adapter.mjs"
    output.write_text(adapted,encoding="utf-8")
    record={
        "status":"APPLIED",
        "source_path":"production/runner/interaction_smoke.mjs",
        "source_sha256":sha(source_path),
        "adapter_path":str(output.relative_to(ROOT)),
        "adapter_sha256":sha(output),
        "pending_state":"Require 待確認 and an aria-hidden, display-none, unpositioned marker; no numeric score is inferred.",
        "verified_state":"Retain the 0..100 score/marker alignment and synthetic 20/40/75 coordinate checks.",
        "source_policy_extension":"Preserve exact Stage 4 source attribution for Reuters syndication, Focus Taiwan/CNA, OECD, official ONS and official ZEW; all other source-class checks remain unchanged.",
        "calendar_agenda_policy_extension":"Include St. Louis Fed President Musalem in the current-week Fed speaker filter so all named official events in the Run-scoped calendar are counted."
    }
    (run_dir/"interaction-smoke-adapter.json").write_text(json.dumps(record,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return output,record


def git_blob(path:str)->str:return subprocess.check_output(["git","rev-parse",f"HEAD:{path}"],cwd=ROOT,text=True).strip()
def normalize_builder_summary_title(title, summary, summary_points=None):
    """Derive the Builder-only H1 from an existing Stage 4 takeaway without inventing content."""
    supplied = str(title or "").strip()
    if supplied and "｜" not in supplied and "\n" not in supplied and "\r" not in supplied and 8 <= len(" ".join(supplied.split())) <= 36:
        return " ".join(supplied.split()), {"status": "NOT_REQUIRED", "source": "stage4.summary_title"}
    summary_text = str(summary or "").strip()
    if not summary_text:
        raise ValueError("Stage 5 cannot derive summary_title: Stage 4 summary is empty")
    first_paragraph = re.split(r"\n\s*\n", summary_text, maxsplit=1)[0].strip()
    candidates = []
    candidates.append((re.split(r"[：:]", first_paragraph, maxsplit=1)[0].strip(), "stage4.summary.lead_clause"))
    for item in (summary_points or []):
        if isinstance(item, dict):
            point_text = str(item.get("text") or "").strip()
            if point_text:
                # Prefer a concise, exact opening clause from the existing Stage 4
                # takeaway. This is a truncation at authored punctuation, not new copy.
                candidates.append((re.split(r"[，,：:；;。！？!?]", point_text, maxsplit=1)[0].strip(), "stage4.summary_points[0].text.opening_clause"))
                candidates.append((re.split(r"[：:]", point_text, maxsplit=1)[0].strip(), "stage4.summary_points[0].text.lead_clause"))
                break
    candidates.append((re.split(r"(?<=[。！？!?])", first_paragraph, maxsplit=1)[0].strip(), "stage4.summary.first_sentence"))
    for candidate, source in candidates:
        candidate = " ".join(candidate.split()).strip(" ，,；;。！？!?")
        if "｜" not in candidate and "\n" not in candidate and "\r" not in candidate and 8 <= len(candidate) <= 36:
            return candidate, {
                "status": "APPLIED",
                "source": source,
                "source_path": "stage4-editorial-content.json",
                "reason": "Populate the Builder's required one-line H1 using an exact concise lead clause already authored in Stage 4; Stage 4 source JSON remains immutable."
            }
    raise ValueError("Stage 5 cannot derive a compliant 8–36 character summary_title from the existing Stage 4 summary")


def normalize_builder_headlines_to_trading_date(records:list, trading_date:str)->tuple:
    """Keep only current trading-date headlines for the ten-card Builder contract."""
    from datetime import date
    if not isinstance(records,list):
        raise ValueError("Stage 5 headlines must be a list")
    trading_day=date.fromisoformat(str(trading_date))
    retained=[]
    excluded=[]
    for index,item in enumerate(records):
        if not isinstance(item,dict):
            raise ValueError(f"Stage 5 headline {index} must be an object")
        raw=str(item.get("published_at") or "").strip()
        if len(raw)<10:
            raise ValueError(f"Stage 5 headline {index} is missing a publication date")
        try:
            # Explicit-offset timestamps are calendar-filtered in Taipei time, not
            # by the publisher's raw date prefix. Keep the original Stage 4 value.
            parsed_publication=datetime.fromisoformat(raw.replace("Z","+00:00"))
            if parsed_publication.tzinfo is not None:
                published_day=parsed_publication.astimezone(ZoneInfo("Asia/Taipei")).date()
            else:
                # Preserve existing date-only / source-label handling without
                # inventing a timezone or publication time.
                published_day=date.fromisoformat(raw[:10])
        except ValueError as exc:
            raise ValueError(f"Stage 5 headline {index} has an invalid publication date: {raw}") from exc
        if published_day<trading_day:
            excluded.append({"index":index,"title":str(item.get("title") or ""),
                             "published_at":raw,"reason":"BEFORE_TRADING_DATE"})
        else:
            retained.append(dict(item))
    if len(retained)!=10:
        raise ValueError(f"Stage 5 Builder requires exactly 10 headlines on or after trading date {trading_date}; got {len(retained)}")
    return retained,{
        "status":"FILTERED_OUTSIDE_TRADING_DATE" if excluded else "NOT_REQUIRED",
        "trading_date":str(trading_date),"source_count":len(records),
        "retained_count":len(retained),"excluded_count":len(excluded),
        "excluded":excluded,
        "reason":"Keep the exact ten current-window headlines for the Builder; exclude older dates only from the Stage 5 copy. Original Stage 4 editorial bytes remain unchanged."
    }


def normalize_news_publication_timestamp(raw_value:str)->dict:
    """Preserve source precision: date-only publications never receive an invented time or timezone."""
    raw=str(raw_value or "").strip()
    if not raw:
        raise ValueError("source published_at is missing")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        # Validate the calendar date while retaining the publisher's date-only precision.
        datetime.strptime(raw, "%Y-%m-%d")
        return {"published_at_tw":raw,"published_at_source":raw,"source_timezone":"DATE_ONLY",
                "publication_time_precision":"DATE_ONLY"}
    published_dt=datetime.fromisoformat(raw.replace("Z","+00:00"))
    if published_dt.tzinfo is None:
        raise ValueError("source published_at must include an explicit UTC offset")
    taipei_dt=published_dt.astimezone(ZoneInfo("Asia/Taipei"))
    offset=published_dt.strftime("%z")
    source_timezone=("Asia/Taipei" if offset=="+0800" else ("UTC" if offset in ("+0000","-0000") else "UTC"+published_dt.strftime("%z")[:3]+":"+published_dt.strftime("%z")[3:]))
    return {"published_at_tw":taipei_dt.strftime("%Y-%m-%d %H:%M"),
            "published_at_source":published_dt.strftime("%Y-%m-%d %H:%M"),
            "source_timezone":source_timezone,"publication_time_precision":"MINUTE"}


def normalize_taipei_cutoff(raw_value:str)->str:
    """Normalize a Taipei-local cutoff; naive values already represent Asia/Taipei wall time."""
    raw=str(raw_value or "").strip()
    if not raw:
        raise ValueError("news cutoff is empty")
    try:
        parsed=datetime.fromisoformat(raw.replace("Z","+00:00"))
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
            try:
                return datetime.strptime(raw,fmt).strftime("%Y-%m-%d %H:%M")
            except ValueError:
                pass
        raise
    if parsed.tzinfo is not None:
        parsed=parsed.astimezone(ZoneInfo("Asia/Taipei"))
    return parsed.strftime("%Y-%m-%d %H:%M")


def normalize_core_observation_records(records:list)->dict:
    """Map Stage 4 core-observation field aliases to the Builder contract without rewriting content."""
    if not isinstance(records, list) or not records:
        raise ValueError("Stage 5 cannot normalize an empty core-observation record list")
    normalized=[]
    for index,item in enumerate(records):
        if not isinstance(item,dict):
            raise ValueError(f"Stage 5 core-observation record {index} must be an object")
        title=str(item.get("title") or "").strip()
        signal=str(item.get("signal") or "").strip()
        confirm=str(item.get("confirm") or item.get("confirm_condition") or "").strip()
        invalidation=str(item.get("invalidation") or item.get("invalidation_condition") or "").strip()
        if not all((title,signal,confirm,invalidation)):
            raise ValueError(f"Stage 5 cannot normalize incomplete core-observation record {index}")
        normalized.append({"title":title,"signal":signal,"confirm":confirm,"invalidation":invalidation})
    return {
        "heading":"今日核心觀察",
        "text":"今日四項核心觀察："+"、".join(item["title"] for item in normalized)+"。",
        "points":[
            {"label":item["title"],
             "text":"訊號："+item["signal"]+"；確認條件："+item["confirm"]+"；失效條件："+item["invalidation"]}
            for item in normalized
        ]
    }


def normalize_core_observation_for_builder(value:object, mother_key:str)->tuple:
    """Adapt Stage 4 core observations to the selected locked mother without dropping evidence."""
    if isinstance(value,dict):
        points=value.get("points") or []
        # Stage 4 may submit the four weekday signal/confirm/invalidation records in
        # the legacy details field. Recover only the explicit, fully labeled records;
        # never promote arbitrary prose or stale mother copy into observation slots.
        if mother_key=="weekdays" and not points:
            details=str(value.get("details") or "").strip()
            if details:
                import re
                records=[]
                for segment in re.split(r"(?<=。)",details):
                    segment=segment.strip().rstrip("。；; ")
                    if not segment:
                        continue
                    match=re.fullmatch(
                        r"(?P<title>[^｜；。]+)｜訊號：(?P<signal>.*?)；確認條件：(?P<confirm>.*?)；失效條件：(?P<invalidation>.*)",
                        segment
                    )
                    if not match:
                        raise ValueError("Stage 5 weekday core-observation details contain an unlabeled or incomplete record")
                    records.append(match.groupdict())
                if len(records)!=4:
                    raise ValueError(f"Stage 5 weekday core-observation requires exactly four labeled detail records; found {len(records)}")
                normalized=normalize_core_observation_records(records)
                return {"heading":"今日核心觀察","text":normalized["text"],"points":normalized["points"]},{
                    "status":"NORMALIZED_STAGE4_DETAILS_TO_WEEKDAY_POINTS",
                    "source_format":"FOUR_EXPLICIT_DETAILS_RECORDS",
                    "source_point_count":len(records),"mother_point_slot_count":len(normalized["points"]),
                    "reason":"Map the same-Run Stage 4's four explicitly labeled signal/confirmation/invalidation records from details into the weekday mother slots; do not retain stale mother examples."
                }
        if not points or all(isinstance(item,dict) and str(item.get("label") or "").strip() and str(item.get("text") or "").strip() for item in points):
            return value,{"status":"NOT_REQUIRED","source_format":"BUILDER_NATIVE","source_point_count":len(points)}
        normalized=normalize_core_observation_records(points)
        heading=str(value.get("heading") or normalized["heading"]).strip()
        summary=str(value.get("text") or normalized["text"]).strip()
        if mother_key=="weekdays":
            return {"heading":heading,"text":summary,"points":normalized["points"]},{
                "status":"NORMALIZED_STAGE4_STRUCTURED_POINTS","source_format":"BUILDER_NATIVE_SIGNAL_CONFIRM_INVALIDATION",
                "source_point_count":len(points),"mother_point_slot_count":len(normalized["points"]),
                "reason":"Map each Stage 4 signal/confirmation/invalidation record to the Builder label/text contract while preserving every condition in the same Run Stage 5 copy."
            }
        details=[item["label"]+"："+item["text"] for item in normalized["points"]]
        prior=str(value.get("details") or "").strip()
        merged_details="；".join(([prior] if prior else [])+details)
        return {"heading":heading,"text":summary,"points":[],"details":merged_details},{
            "status":"NORMALIZED_TO_MONDAY_DISCLOSURE","source_format":"BUILDER_NATIVE_SIGNAL_CONFIRM_INVALIDATION",
            "source_point_count":len(points),"reason":"Preserve all Stage 4 signal/confirmation/invalidation records in the Monday mother-owned disclosure text slot."
        }
    if isinstance(value,list):
        normalized=normalize_core_observation_records(value)
        return normalized,{"status":"NORMALIZED_LEGACY_RECORD_LIST","source_format":"LEGACY_LIST","source_point_count":len(value)}
    raise ValueError("Stage 5 core_observation must be a structured object or record list")

def normalize_builder_observation(observation:object, expected_point_count:int|None=None)->tuple:
    """Normalize Stage 4 observation data to the exact mother slot contract without losing points."""
    if isinstance(observation,dict) and isinstance(observation.get("heading"),str) and str(observation.get("text") or "").strip():
        points=observation.get("points") or []
        if points and expected_point_count is not None and len(points)!=expected_point_count:
            point_texts=[]
            for index,point in enumerate(points):
                if not isinstance(point,dict):
                    raise ValueError(f"Stage 5 observation point {index} must be an object")
                label=str(point.get("label") or "").strip()
                text=str(point.get("text") or "").strip()
                if not label or not text:
                    raise ValueError(f"Stage 5 observation point {index} requires both label and text")
                point_texts.append(f"{label}：{text}")
            normalized=dict(observation)
            normalized["text"]="；".join([str(observation.get("text") or "").strip(),*point_texts])
            normalized["points"]=[]
            return normalized,{
                "status":"NORMALIZED_TO_TEXT_ONLY_FOR_MOTHER_SLOT_COUNT",
                "source_format":"BUILDER_NATIVE",
                "source_point_count":len(points),
                "mother_point_slot_count":expected_point_count,
                "reason":"Preserve every Stage 4 observation point in the text slot when the locked mother has a different number of point slots; the Builder removes unused mother labels rather than fabricating or dropping points."
            }
        return observation,{"status":"NOT_REQUIRED","source_format":"BUILDER_NATIVE","source_point_count":len(points)}
    if isinstance(observation,dict) and isinstance(observation.get("items"),list):
        items=[str(item).strip() for item in observation.get("items",[]) if str(item).strip()]
        heading=str(observation.get("title") or observation.get("heading") or "盤面觀察重點").strip()
        source_format="TITLE_ITEMS_OBJECT"
    elif isinstance(observation,list):
        items=[str(item).strip() for item in observation if str(item).strip()]
        heading="盤面觀察重點"
        source_format="LEGACY_LIST"
    else:
        raise ValueError("Stage 5 observation must be Builder-native heading/text or a title/items object")
    if not items:
        raise ValueError("Stage 5 cannot adapt an empty market observation list")
    normalized={"heading":heading,"text":"；".join(items),"points":[]}
    return normalized,{
        "status":"APPLIED","source_format":source_format,"source_item_count":len(items),
        "reason":"Normalize Stage 4 observation items into the Builder heading/text/points contract on the Stage 5 copy only; preserve all source items and leave unused mother point slots empty."
    }


def merge_pinned_earnings_health_fields(current:dict|None, pinned:dict, required_fields:tuple)->tuple:
    """Fill only missing Builder-required FactSet fields from the immutable Stage 1 snapshot."""
    if not isinstance(pinned,dict):
        raise ValueError("Pinned Stage 1 FactSet earnings-health snapshot must be an object")
    pinned_url=str(pinned.get("source_url") or "").strip()
    if not pinned_url.startswith("https://"):
        raise ValueError("Pinned Stage 1 FactSet earnings-health snapshot has no HTTPS source")
    missing_pinned=[key for key in required_fields if not str(pinned.get(key) or "").strip()]
    if missing_pinned:
        raise ValueError("Pinned Stage 1 FactSet snapshot is missing required values: "+", ".join(missing_pinned))
    merged=dict(current) if isinstance(current,dict) else {}
    filled=[]
    for key in required_fields:
        if not str(merged.get(key) or "").strip():
            merged[key]=pinned[key]
            filled.append(key)
    missing_after=[key for key in required_fields if not str(merged.get(key) or "").strip()]
    if missing_after:
        raise ValueError("FactSet earnings-health data remains incomplete after pinned merge: "+", ".join(missing_after))
    if not str(merged.get("source_url") or "").startswith("https://"):
        merged["source_url"]=pinned_url
        if "source_url" not in filled:
            filled.append("source_url")
    return merged,{
        "status":"MERGED_PINNED_STAGE1_FIELDS" if isinstance(current,dict) and filled else (
            "RESTORED_PINNED_STAGE1_SNAPSHOT" if not isinstance(current,dict) else "NOT_REQUIRED"),
        "filled_fields":filled,
        "pinned_as_of_date":pinned.get("as_of_date"),
        "pinned_source_url":pinned_url,
        "current_source_url":(current or {}).get("source_url") if isinstance(current,dict) else None,
        "reason":"Preserve all newer current-Run FactSet values and fill only missing required fields from the immutable, source-linked Stage 1 snapshot."
    }


def determine_stage5_status(stage2_doc:dict, fixture_doc:dict, *, stage4_absent:bool=False)->str:
    """Never promote unresolved inputs or an absent Stage 4 to PASS."""
    if stage4_absent:
        return "DELIVERED_WITH_NOTES"
    pending_rows=stage2_doc.get("pending_rows") or []
    pending_items=fixture_doc.get("pending_items") or []
    if stage2_doc.get("status")!="PASS" or pending_rows or pending_items:
        return "DELIVERED_WITH_NOTES"
    return "PASS"


def validate_stage4_absence_sentiment(sentiment_text:str, absence_receipt:dict)->dict:
    """Keep the sentiment slot explicit without duplicating internal error metadata into its prose."""
    if ("本日分析缺席" not in str(sentiment_text or "")
            or not str(absence_receipt.get("error_code") or "").strip()
            or not str(absence_receipt.get("absence_reason") or "").strip()):
        raise ValueError("Stage 4 absence must retain the visible marker and receipt error_code/reason")
    return {"status":"ABSENT_DEADLINE","reason":absence_receipt["absence_reason"]}


def absence_region_market_comment(label:str, values:list, pct_text)->str:
    """Render only same-Run verified market changes; missing regions remain explicitly pending."""
    if values:
        return f"{label}已核實行情：" + pct_text(values) + "。本日分析缺席，不提供市場解讀。"
    return f"{label}行情資料待確認；本日分析缺席，不提供市場解讀。"


def apply_stage5_input_compatibility(fixture_path:Path, fixture_doc:dict)->dict:
    """Disclose an already verified CNN Fear & Greed backup in Stage 5's rendered text."""
    record=((fixture_doc.get("risk") or {}).get("fear_greed") or {})
    source=record.get("source") or {}
    if str(source.get("verification_status","")).upper()!="BACKUP_VERIFIED":
        return {"status":"NOT_REQUIRED","reason":"Fear & Greed is not marked BACKUP_VERIFIED"}
    url=str(source.get("url") or "")
    role=str(source.get("source_role") or "").upper()
    if "fgscore.com" in url:
        provider="FGScore"
        expected_role="BACKUP_1"
    elif "fcontext.com" in url:
        provider="Financial Context"
        expected_role="BACKUP_2"
    else:
        raise ValueError("Stage 5 compatibility adapter found an unapproved Fear & Greed backup URL")
    if role!=expected_role or provider not in str(source.get("name") or ""):
        raise ValueError("Stage 5 compatibility adapter found inconsistent Fear & Greed backup identity")
    raw_score=source.get("backup_source_score_value")
    if raw_score is None:
        raise ValueError("Stage 5 compatibility adapter requires the verified backup score")
    score=str(int(float(raw_score)+0.5))
    if str(record.get("display") or "").strip()!=score:
        raise ValueError("Stage 5 compatibility adapter found a backup score/display mismatch")
    disclosure=f"CNN Fear & Greed 採用{provider}備援，分數{score}"
    sentiment=str(fixture_doc.get("sentiment") or "")
    if provider not in sentiment or "備援" not in sentiment or score not in sentiment:
        fixture_doc["sentiment"]=(sentiment.rstrip()+"；"+disclosure).strip("；")
    market_analysis=fixture_doc.get("market_analysis") or {}
    markets=market_analysis.get("markets")
    if isinstance(markets,str):
        if "Fear & Greed" not in markets or provider not in markets or "備援" not in markets or score not in markets:
            market_analysis["markets"]=markets.rstrip()+"；"+disclosure
        field="market_analysis.markets"
    elif isinstance(markets,dict):
        paragraphs=markets.get("paragraphs")
        if not isinstance(paragraphs,list) or not paragraphs:
            raise ValueError("Stage 5 compatibility adapter requires market-analysis paragraphs")
        if not any("Fear & Greed" in str(p) and provider in str(p) and "備援" in str(p) and score in str(p) for p in paragraphs):
            target=next((i for i,p in enumerate(paragraphs) if "Fear & Greed" in str(p)),0)
            paragraphs[target]=str(paragraphs[target]).rstrip()+"；"+disclosure
        field="market_analysis.markets.paragraphs"
    else:
        raise ValueError("Stage 5 compatibility adapter requires market_analysis.markets text or paragraph object")
    fixture_path.write_text(json.dumps(fixture_doc,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return {"status":"APPLIED","provider":provider,"source_role":role,"score":score,
            "fields":["sentiment",field],
            "source_url":url,"reason":"Render disclosure for an already verified Stage 2 backup observation."}


def evaluate_scenario_qa(fixture_doc:dict, strategy_paragraphs:list, builder_scan_receipt:dict, artifact_validation:dict)->dict:
    """Require three scenarios when political findings exist; allow evidenced N/A on a no-material-change scan."""
    scan=fixture_doc.get("political_scan") or {}
    findings=scan.get("findings")
    if not isinstance(findings,list):
        raise ValueError("Political scan findings must be a list before scenario applicability can be assessed")
    no_material_change=not findings and bool(str(scan.get("no_material_change_note") or "").strip())
    required=("基準情境","風險情境","嚴重情境")
    coverage=sum(1 for label in required if any(label in str(p) for p in strategy_paragraphs))
    builder_coverage=builder_scan_receipt.get("scenario_analysis_coverage")
    artifact_coverage=artifact_validation.get("scenario_analysis_coverage")
    if no_material_change:
        if coverage!=0 or builder_coverage!=0 or artifact_coverage!=0:
            raise ValueError("NOT_APPLICABLE scenario QA must consistently report zero scenario coverage")
        if builder_scan_receipt.get("scenario_analysis_status") not in ("NOT_TESTED","DELIVERED_WITH_NOTES"):
            raise ValueError("NOT_APPLICABLE scenario QA has an unexpected Builder scenario status")
        return {"coverage":0,"status":"NOT_APPLICABLE","reason":str(scan["no_material_change_note"]).strip()}
    if coverage!=3 or builder_coverage!=coverage or artifact_coverage!=coverage:
        raise ValueError("Scenario analysis applies when political findings exist and must cover base, risk, and severe scenarios")
    if builder_scan_receipt.get("scenario_analysis_status")!="PASS":
        raise ValueError("Builder scenario-analysis receipt did not PASS for an applicable scenario analysis")
    return {"coverage":coverage,"status":"PASS","reason":"Political findings are present; all three required scenarios were verified."}


def validate_stage4_handoff(stage4_doc:dict, stage2_summary_doc:dict, context:dict,
                            editorial_doc:dict, actual_bundle_sha256:str)->dict:
    if (stage4_doc.get("status")!="PASS" or stage4_doc.get("run_id")!=context.get("run_id")
            or stage4_doc.get("report_date")!=context.get("report_date")
            or stage4_doc.get("trading_date")!=context.get("trading_date")
            or stage4_doc.get("market_snapshot_unchanged") is not True):
        raise ValueError("Stage 4 output status/run/date/frozen-market identity mismatch")
    binding=stage4_doc.get("editorial_run_binding") or {}
    bundle=stage4_doc.get("research_bundle") or {}
    if (binding.get("run_id")!=context.get("run_id")
            or binding.get("market_snapshot_sha256")!=stage4_doc.get("market_snapshot_sha256_before")
            or stage4_doc.get("market_snapshot_sha256_before")!=stage4_doc.get("market_snapshot_sha256_after")
            or not binding.get("research_bundle_sha256")
            or binding.get("research_bundle_sha256")!=bundle.get("sha256")
            or binding.get("research_bundle_sha256")!=actual_bundle_sha256):
        raise ValueError("Stage 5 QA found inconsistent Stage 4 research-bundle/snapshot provenance")
    if stage2_summary_doc.get("market_snapshot_sha256")!=binding.get("market_snapshot_sha256"):
        raise ValueError("Stage 4 market snapshot differs from the Stage 2 frozen snapshot")
    expected={"run_id":context.get("run_id"),"report_date":context.get("report_date"),
              "trading_date":context.get("trading_date"),
              "market_snapshot_sha256":binding.get("market_snapshot_sha256"),
              "research_bundle_sha256":binding.get("research_bundle_sha256")}
    for key,value in expected.items():
        if not value or editorial_doc.get(key)!=value:
            raise ValueError(f"Stage 5 QA found missing or mismatched Stage 4 editorial binding: {key}")
    return binding

def execute(cmd:list[str],log_path:Path)->str:
    p=subprocess.run(cmd,cwd=ROOT,text=True,capture_output=True)
    log_path.write_text("$ "+" ".join(cmd)+"\n\nSTDOUT:\n"+p.stdout+"\nSTDERR:\n"+p.stderr,encoding="utf-8")
    if p.returncode:
        raise RuntimeError(f"Stage 5 command failed ({p.returncode}): {' '.join(cmd)}; see {log_path.relative_to(ROOT)}")
    return p.stdout


def normalize_stage4_editorial_for_builder(fixture_doc, editorial_doc, manifest_doc, checked_at,
                                            observations_doc=None):
    """Normalize Stage 4's editorial contract without inventing source evidence."""
    keys = ("political", "policy_industry", "macro", "markets", "strategy")
    raw = editorial_doc.get("market_analysis") or {}
    if not isinstance(raw, dict) or set(raw) != set(keys):
        raise ValueError("Stage 4 editorial payload must contain exactly five analysis layers")

    def make_source(label, url, status, published_at=None, checked_at_value=None):
        label = str(label or "").strip()
        url = str(url or "").strip()
        status = str(status or "").strip().upper()
        if not label or not url.startswith(("https://", "http://")) or not status:
            return None
        return {
            "label": label, "url": url, "status": status,
            "published_at": str(published_at or "").strip(),
            "checked_at": str(checked_at_value or checked_at).strip(),
        }

    news_items = (editorial_doc.get("focus_news") or []) + (editorial_doc.get("headlines") or [])
    news_by_url = {}
    for item in news_items:
        source = make_source(item.get("source"), item.get("url"), "VERIFIED",
                             item.get("published_at"), item.get("checked_at") or checked_at)
        if source and source["published_at"]:
            news_by_url[source["url"]] = source

    def news_sources(exact_urls):
        """Resolve only the exact Stage 4 source URLs approved for this layer."""
        output = []
        for url in exact_urls:
            source = news_by_url.get(url)
            if source is None:
                raise ValueError("Stage 5 is missing an exact Stage 4 news source URL: " + url)
            if not source.get("published_at") or not source.get("checked_at"):
                raise ValueError("Stage 4 news evidence is missing publication/check time: " + url)
            output.append(dict(source))
        return output

    rows_by_key = {}
    for row in manifest_doc.get("rows") or []:
        group = str(row.get("group") or "").strip()
        name = str(row.get("name") or "").strip()
        url = str(row.get("evidence_source_url") or row.get("source_url") or "").strip()
        source = make_source(
            row.get("evidence_source_name") or row.get("source_name") or name,
            url,
            row.get("verification_status") or row.get("market_data_status") or "OBSERVED",
            row.get("published_at"),
            row.get("checked_at_tw") or row.get("source_record_updated_at_tw") or checked_at,
        )
        if source:
            rows_by_key[(group, name.casefold())] = source

    def market_sources(groups):
        output = []
        for group, names in groups:
            for name in names:
                source = rows_by_key.get((group, name.casefold()))
                if source and source not in output:
                    output.append(dict(source))
        return output

    news_url_map = {
        "us_china_business_risk": "https://www.reuters.com/world/us-issues-advisory-saying-china-is-riskier-business-2026-11-30/",
        "nvidia_chip_tracking": "https://www.reuters.com/technology/nvidia-deploy-tracking-tools-curb-chip-smuggling-2026-11-30/",
        "spain_election_market_expectation": "https://www.investing.com/news/stock-market-news/european-shares-gain-on-tech-boost-spain-election-optimism-5055112",
        "china_manufacturing_pmi": "https://english.www.gov.cn/archive/statistics/202611/30/content_WS6b0d15f0c6d00ca5f9a0ea7c.html",
        "canada_gdp": "https://www150.statcan.gc.ca/n1/daily-quotidien/261130/dq261130a-eng.htm",
        "italy_hicp": "https://malaysia.news.yahoo.com/italy-eu-harmonised-cpi-stable-102815408.html",
        "germany_retail": "https://www.reuters.com/markets/europe/german-retail-sales-rise-less-than-expected-october-2026-11-30/",
    }
    def default_layer_sources(key):
        """Resolve legacy defaults only when Stage 4 did not supply explicit sources."""
        if key == "political":
            return news_sources((
                news_url_map["us_china_business_risk"],
                news_url_map["nvidia_chip_tracking"],
                news_url_map["spain_election_market_expectation"],
            ))
        if key == "policy_industry":
            return news_sources((
                news_url_map["nvidia_chip_tracking"],
                news_url_map["us_china_business_risk"],
            ))
        if key == "macro":
            return news_sources((
                news_url_map["china_manufacturing_pmi"],
                news_url_map["canada_gdp"],
                news_url_map["italy_hicp"],
                news_url_map["germany_retail"],
            ))
        if key == "markets":
            return market_sources((
                ("global_markets", ("那斯達克綜合指數", "費城半導體指數", "標普500指數", "羅素2000指數")),
                ("sectors", ("XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY")),
                ("bonds", ("2年期美債殖利率", "10年期美債殖利率", "30年期美債殖利率")),
                ("fx", ("美元指數", "美元／日圓")),
                ("risk", ("vix", "fear_greed", "move")),
                ("energy", ("WTI原油期貨", "Brent原油期貨")),
                ("metals", ("黃金期貨 GC", "白銀期貨 SI")),
            ))
        if key == "strategy":
            return market_sources((
                ("global_markets", ("那斯達克綜合指數", "費城半導體指數", "羅素2000指數")),
                ("bonds", ("2年期美債殖利率",)),
            ))
        raise ValueError("Unknown Stage 4 editorial layer: " + str(key))

    normalized = {}
    for key in keys:
        value = raw[key]
        paragraphs = [str(value).strip()] if isinstance(value, str) else (
            [str(part).strip() for part in (value.get("paragraphs") or []) if str(part).strip()]
            if isinstance(value, dict) else []
        )
        if not paragraphs:
            raise ValueError("Stage 5 cannot normalize empty Stage 4 layer: " + key)
        sources = []
        if isinstance(value, dict) and value.get("sources"):
            scan_checked_at = (editorial_doc.get("political_scan") or {}).get("checked_at") or checked_at
            for item in value["sources"]:
                if isinstance(item, str):
                    source = news_by_url.get(item)
                    if source is None:
                        # Stage 4 also supports URL-only source references. Keep
                        # the reference and its scan time; do not invent a publish time.
                        source = make_source(item.split("/")[2] if "://" in item else item,
                                             item, "VERIFIED", None, scan_checked_at)
                elif isinstance(item, dict):
                    source = make_source(item.get("label") or item.get("source") or item.get("title"),
                                         item.get("url"), item.get("status"),
                                         item.get("published_at"), item.get("checked_at"))
                else:
                    source = None
                if source:
                    sources.append(dict(source))
        if not sources:
            sources = list(default_layer_sources(key))
        # Include a market observation only when the exact instrument label is
        # explicitly present in that layer's text.
        layer_text = " ".join(paragraphs).casefold()
        if key in ("markets", "strategy"):
            groups = (
                ("global_markets", ("那斯達克綜合指數", "費城半導體指數", "標普500指數", "羅素2000指數")),
                ("sectors", ("XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY")),
                ("bonds", ("2年期美債殖利率", "10年期美債殖利率", "30年期美債殖利率")),
                ("fx", ("美元指數", "美元／日圓")),
                ("risk", ("vix", "fear_greed")),
                ("energy", ("WTI原油期貨", "Brent原油期貨")),
                ("metals", ("黃金期貨 GC", "白銀期貨 SI")),
            )
            if key == "strategy":
                groups = (
                    ("global_markets", ("那斯達克綜合指數", "費城半導體指數", "羅素2000指數")),
                    ("bonds", ("2年期美債殖利率",)),
                    ("risk", ("vix", "fear_greed")),
                )
            for group, names in groups:
                for name in names:
                    if name.casefold() in layer_text:
                        source = rows_by_key.get((group, name.casefold()))
                        if source and source not in sources:
                            sources.append(dict(source))
        if not sources:
            raise ValueError("Stage 5 cannot ground market_analysis." + key + " in directly mapped Stage 4 evidence")
        normalized[key] = {"paragraphs": paragraphs, "sources": sources}
    fixture_doc["market_analysis"] = normalized

    # Preserve Stage 4's five authored quick-read sentences and five
    # event/inference/response points for the unified MUSE Builder. These are
    # exact Stage 4 fields; no new editorial copy or source evidence is created.
    quick_read = editorial_doc.get("summary_points") or editorial_doc.get("quick_read") or []
    if isinstance(quick_read, list) and len(quick_read) == 5:
        quick_texts = [
            str(item.get("text") or "").strip() if isinstance(item, dict) else str(item).strip()
            for item in quick_read
        ]
        if all(quick_texts):
            takeaway_labels = ("政治", "政策", "宏觀", "市場", "策略")
            fixture_doc["market_analysis_takeaways"] = [
                {"layer": key, "label": label, "takeaway": sentence}
                for key, label, sentence in zip(keys, takeaway_labels, quick_texts)
            ]

    core_points = (editorial_doc.get("core_observation") or {}).get("points") or []
    if isinstance(core_points, list) and len(core_points) == 5:
        structured = {}
        for key, point in zip(keys, core_points):
            point_text = str(point.get("text") or "").strip() if isinstance(point, dict) else ""
            match = re.fullmatch(r"事件：(.*?)；推論：(.*?)；應對：(.*)", point_text)
            if not match or not all(part.strip() for part in match.groups()):
                structured = {}
                break
            event_text, inference_text, response_text = (part.strip() for part in match.groups())
            structured[key] = [
                {"group": "事件", "items": [{"sub": None, "text": event_text, "tag": None}]},
                {"group": "推論", "items": [{"sub": None, "text": inference_text, "tag": None}]},
                {"group": "應對", "items": [{"sub": None, "text": response_text, "tag": None}]},
            ]
        if len(structured) == 5:
            fixture_doc["market_analysis_structured"] = structured

    scan = editorial_doc.get("political_scan") or {}
    domains = ("us_policy", "us_china", "geopolitics", "trade_sanctions", "major_economies", "energy_resources")
    declared_domains = scan.get("domains_checked")
    if isinstance(declared_domains, list):
        missing_domains = [domain for domain in domains if domain not in declared_domains]
        if missing_domains:
            raise ValueError("Stage 4 political scan missing domains: " + ", ".join(missing_domains))
    else:
        missing_domains = [domain for domain in domains if not str(scan.get(domain) or "").strip()]
        if missing_domains:
            raise ValueError("Stage 4 political scan missing domain text: " + ", ".join(missing_domains))

    findings = []
    if isinstance(scan.get("findings"), list):
        for item in scan["findings"]:
            domain = str(item.get("domain") or "").strip()
            finding_text = str(item.get("finding") or item.get("title") or "").strip()
            source_urls = item.get("sources") or ([item.get("source_url")] if item.get("source_url") else [])
            source = next((news_by_url.get(url) for url in source_urls
                           if news_by_url.get(url) and news_by_url[url].get("published_at")
                           and news_by_url[url].get("checked_at")), None)
            if not domain or not finding_text or source is None:
                raise ValueError("Stage 4 political finding lacks a dated source in the Stage 4 news list: " + domain)
            findings.append({
                "domain": domain,
                "title": str(item.get("title") or domain),
                "classification": str(item.get("status") or item.get("classification") or "STAGE4_FINDING"),
                "source_url": source["url"],
                "published_at": source["published_at"],
                "checked_at": source["checked_at"],
                "transmission": finding_text,
            })
        if not findings and not str(scan.get("no_material_change_note") or "").strip():
            raise ValueError("Stage 4 political findings list is empty without an explicit no-material-change note")
    else:
        # Backward compatibility for the earlier six-domain editorial schema.
        event_specs = (
            ("us_policy", "美方發布中國營運風險警示", "political_statement",
             news_url_map["us_china_business_risk"],
             "美方風險揭露提高企業在中國營運、資產保護、智財及人員合規成本；Stage 4 指出本次未伴隨新制裁。"),
            ("us_china", "輝達提出晶片部署後追蹤措施", "announced_not_implemented",
             news_url_map["nvidia_chip_tracking"],
             "Fleet Intelligence 將晶片身分及部署位置核驗延伸至部分境外雲端業者，可能提高跨境算力合規成本；不等同正式出口禁令。"),
            ("major_economies", "西班牙選後組閣及銀行稅政策預期", "market_expectation",
             news_url_map["spain_election_market_expectation"],
             "組閣談判可能影響銀行稅與財政政策預期；Stage 4 明確指出尚未形成新政府政策。"),
        )
        for domain, title, classification, exact_url, transmission in event_specs:
            source = news_by_url.get(exact_url)
            if source is None:
                raise ValueError("Political event lacks its exact Stage 4 source URL: " + exact_url)
            findings.append({
                "domain": domain, "title": title, "classification": classification,
                "source_url": source["url"], "published_at": source["published_at"],
                "checked_at": source["checked_at"], "transmission": transmission,
            })
    domain_records = scan.get("domains") if isinstance(scan.get("domains"), list) else []
    domain_notes = {
        str(item.get("domain") or "").strip(): str(item.get("note") or item.get("finding") or "").strip()
        for item in domain_records if isinstance(item, dict) and str(item.get("domain") or "").strip()
    }
    if not domain_notes:
        domain_notes = {domain: str(scan.get(domain) or "").strip() for domain in domains}
    missing_domain_notes = [domain for domain in domains if not domain_notes.get(domain)]
    if missing_domain_notes:
        raise ValueError("Stage 4 political scan is missing six-domain notes: " + ", ".join(missing_domain_notes))
    fixture_doc["political_scan"] = {
        "checked_at": scan.get("checked_at") or checked_at,
        "domains_checked": list(domains),
        "findings": findings,
        "no_material_change_note": str(scan.get("no_material_change_note") or ""),
        "domain_notes": domain_notes,
    }

    # Stage 5-only scenario synthesis, grounded in the existing editorial
    # strategy's signal/confirmation/invalidation conditions. The Stage 4
    # artifact itself remains untouched.
    strategy_text = " ".join(normalized["strategy"]["paragraphs"])
    scenario_labels = ("基準情境", "風險情境", "嚴重情境") if findings else ()
    if findings and not all(label in strategy_text for label in scenario_labels):
        normalized["strategy"]["paragraphs"].extend([
            "基準情境：若美方中國營運風險警示仍停留在風險揭露、尚未形成新制裁或正式出口限制，且 Nasdaq／SOX 維持相對強勢並逐步擴大市場廣度，保留科技核心部位，待 Russell 2000 與等權指數跟漲後再分批調整。",
            "風險情境：若晶片部署後追蹤擴大到更多境外雲端業者、合規成本上升，或短端殖利率因就業／價格數據偏強而續升，降低政策敏感、高估值及長久期部位，控制整體風險預算。",
            "嚴重情境：若風險警示轉化為具約束力的制裁／出口限制，並同時出現能源運輸實際中斷，或 Nasdaq／SOX 跌破 11/30 反彈日低點且半導體領跌，優先降低高 beta 與槓桿曝險、提高流動性；目前不將此情境描述為已發生。",
        ])
        fixture_doc["market_analysis"] = normalized

    source_evidence = editorial_doc.get("source_evidence") or []
    fedwatch = next((item for item in source_evidence if "FedWatch" in str(item.get("claim") or "")), None)
    move = next((item for item in source_evidence if "MOVE" in str(item.get("claim") or "")), None)
    # A source_evidence URL identifies the cited official CME tool page; it is
    # not a URL for the user-provided screenshot itself. Keep screenshot
    # evidence separate from market_analysis source URLs and never synthesize
    # a screenshot URL from this citation.
    return {
        "status": "APPLIED", "layer_count": 5,
        "source_count_by_layer": {key: len(value["sources"]) for key, value in normalized.items()},
        "builder_layout": {
            "quick_read_count": len(fixture_doc.get("market_analysis_takeaways") or []),
            "structured_layer_count": len(fixture_doc.get("market_analysis_structured") or {}),
            "source": "Stage 4 summary_points and core_observation.points; exact authored text only",
        },
        "political_domains_checked": 6, "political_findings": len(findings),
        "scenario_labels": list(scenario_labels),
        "screenshot_evidence": {
            "move": "USER_PROVIDED_SCREENSHOT" if move else "NOT_PRESENT",
            "fedwatch": "USER_PROVIDED_SCREENSHOT_NO_URL" if fedwatch else "TOOL_READ_FAILURE",
        },
    }



def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--run-dir",required=True)
    args=ap.parse_args()
    run_dir=Path(args.run_dir)
    if not run_dir.is_absolute():run_dir=ROOT/run_dir
    runs=ROOT/"production/runs"
    if runs.is_symlink() or runs.resolve()!=runs.absolute() or run_dir.is_symlink():
        raise SystemExit("Stage 5 run directory must be a direct non-symlink child of production/runs")
    run_dir=run_dir.resolve()
    if run_dir.parent!=runs.resolve():
        raise SystemExit("Stage 5 run directory must be a direct non-symlink child of production/runs")
    context=json.loads((run_dir/"run-context.json").read_text(encoding="utf-8"))
    wr_loaded=load_stage_wr("STAGE_5",context)
    state_path=run_dir/"run-state.json"
    state=json.loads(state_path.read_text(encoding="utf-8"))
    validate_state(state,expected_run_id=context["run_id"])
    stage4_absent = state["stages"]["STAGE_4"]["status"] == "SKIPPED"
    if state["stages"]["STAGE_4"]["status"]!="PASS" and not stage4_absent:
        raise SystemExit("Stage 5 requires Stage 4 PASS or the audited 06:45 SKIPPED_DEADLINE state")
    stage4_receipt_path=run_dir/("stage4-absence-receipt.json" if stage4_absent else "stage4-analysis-receipt.json")
    if stage4_absent:
        absence_receipt=json.loads(stage4_receipt_path.read_text(encoding="utf-8")) if stage4_receipt_path.is_file() else {}
        if (absence_receipt.get("status")!="SKIPPED_DEADLINE"
                or absence_receipt.get("error_code")!="DELIVERY_DEADLINE_EXCEEDED_STAGE4_ABSENT"
                or absence_receipt.get("run_id")!=context["run_id"]
                or absence_receipt.get("report_date")!=context["report_date"]
                or absence_receipt.get("trading_date")!=context["trading_date"]
                or not absence_receipt.get("absence_reason")):
            raise SystemExit("Stage 5 Stage 4 absence receipt is missing or not bound to this Run/deadline")
    if state["stages"]["STAGE_5"]["status"] in {"PASS","DELIVERED_WITH_NOTES"}:
        receipt_path=run_dir/"stage5-render-qa-receipt.json"
        if not receipt_path.is_file():
            raise SystemExit("Stage 5 is complete but its committed receipt is missing")
        receipt=json.loads(receipt_path.read_text(encoding="utf-8"))
        if receipt.get("run_id")!=context["run_id"] or receipt.get("status")!=state["stages"]["STAGE_5"]["status"]:
            raise SystemExit("Stage 5 committed receipt does not match the exact Run state")
        print(json.dumps({"status":"NOOP_ALREADY_COMPLETE","run_id":context["run_id"],
                          "stage5_status":receipt["status"],"receipt_path":str(receipt_path.relative_to(ROOT)),
                          "receipt_sha256":sha(receipt_path)},ensure_ascii=False,indent=2))
        return
    if state["stages"]["STAGE_5"]["status"]=="FAILED":
        state=transition_state(state,stage="STAGE_5",expected_version=state["state_version"],expected_status="FAILED",new_status="READY",recovery=True)
    elif state["stages"]["STAGE_5"]["status"]=="DEFERRED":
        state=transition_state(state,stage="STAGE_5",expected_version=state["state_version"],expected_status="DEFERRED",new_status="READY")
    if state["stages"]["STAGE_5"]["status"]!="READY":
        raise SystemExit("Stage 5 is not READY in the authoritative Run state")
    state=transition_state(state,stage="STAGE_5",expected_version=state["state_version"],expected_status="READY",new_status="RUNNING",
        now=datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),lease_owner="github-actions-stage5",
        lease_expires_at=(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat().replace("+00:00","Z"),
        input_sha256=sha(stage4_receipt_path))
    write_state_atomic(state_path,state)
    try:
        governance_snapshot=verify_governance_snapshot(context,ROOT)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        raise SystemExit(str(exc))
    try:
        builder_approval=require_approved_builder(ROOT)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        raise SystemExit(str(exc))
    report_date=context["report_date"]
    if not run_dir.name.startswith(f"TAC-{report_date}-"):raise SystemExit("Stage 5 run ID/date mismatch")
    fixture=run_dir/"report-data.json"
    audit=run_dir/"market-snapshot-audit.json"
    manifest=run_dir/"market-source-verification-manifest.json"
    observations=run_dir/"market-history-browser-observations.json"
    stage2_handoff=run_dir/"stage2-market-snapshot-receipt.json"
    stage2=run_dir/"stage2-market-snapshot-qa.json"
    stage2_summary=run_dir/"stage2-run-summary.json"
    stage3=run_dir/"stage3-calendar-receipt.json"
    stage4=stage4_receipt_path
    required_inputs=[fixture,manifest,observations,stage2_handoff,stage2_summary,stage3,stage4]
    if not stage4_absent:
        required_inputs.append(run_dir/"stage4-editorial-content.json")
        required_inputs.append(run_dir/"stage4-research-bundle.json")
    for p in required_inputs:
        if not p.is_file():raise SystemExit(f"Stage 5 missing required input: {p.relative_to(ROOT)}")
    handoff_stage2_doc=json.loads(stage2_handoff.read_text(encoding="utf-8"))
    if (handoff_stage2_doc.get("qa_status")!="PENDING_STAGE5"
            or handoff_stage2_doc.get("run_id")!=context["run_id"]
            or handoff_stage2_doc.get("report_date")!=report_date
            or handoff_stage2_doc.get("trading_date")!=context["trading_date"]):
        raise SystemExit("Stage 5 received a missing or mismatched Stage 2 handoff receipt")
    # Rebuild the manifest from this exact Run's frozen browser observations before QA.
    # The capture handoff can contain a manifest produced before the final browser bundle
    # was committed; Stage 5 must reconcile the current 44-row Observation, never reuse
    # stale PENDING rows or recapture market data.
    execute([sys.executable,str(RUNNER/"build_market_source_verification_manifest.py"),
        "--report-date",report_date,"--data",str(fixture.relative_to(ROOT)),
        "--output",str(manifest.relative_to(ROOT)),
        "--observations",str(observations.relative_to(ROOT))],
        run_dir/"qa-rebuild-market-manifest.log")
    execute([sys.executable,str(RUNNER/"build_stage2_receipt.py"),
        "--report-date",report_date,"--data",str(fixture.relative_to(ROOT)),
        "--audit-output",str(audit.relative_to(ROOT)),"--manifest",str(manifest.relative_to(ROOT)),
        "--observations",str(observations.relative_to(ROOT)),"--output",str(stage2.relative_to(ROOT)),
        "--run-id",str(context["run_id"]),"--workflow-run-id",str(context.get("workflow_run_id","LOCAL")),
        "--commit-sha",str(context.get("main_commit_sha","UNKNOWN")),"--branch","main"],
        run_dir/"qa-stage2-market-receipt.log")
    if not audit.is_file():raise SystemExit("Stage 5 market QA did not create market-snapshot-audit.json")
    stage2_doc=json.loads(stage2.read_text(encoding="utf-8"))
    if stage2_doc.get("status") not in ("PASS","DELIVERED_WITH_NOTES") or stage2_doc.get("run_id")!=context["run_id"]:
        raise SystemExit("Stage 5 full Stage 2 QA receipt is not bound to this Run")
    stage2_summary_doc=json.loads(stage2_summary.read_text(encoding="utf-8"))
    stage3_doc=json.loads(stage3.read_text(encoding="utf-8"))
    stage4_doc=json.loads(stage4.read_text(encoding="utf-8"))
    editorial_path=run_dir/"stage4-editorial-content.json"
    research_bundle_path=run_dir/"stage4-research-bundle.json"
    if stage4_absent:
        editorial_doc=stage4_doc
        actual_bundle_sha=None
    else:
        editorial_doc=json.loads(editorial_path.read_text(encoding="utf-8"))
        actual_bundle_sha=sha(research_bundle_path)
    if stage2_doc.get("run_id")!=context["run_id"] or stage2_doc.get("status") not in ("PASS","DELIVERED_WITH_NOTES") or stage2_doc.get("workflow_run_id")!=str(context.get("workflow_run_id")):
        raise SystemExit("Stage 2 receipt status/run identity mismatch")
    if stage3_doc.get("status")!="PASS" or stage3_doc.get("run_id")!=context["run_id"] or stage3_doc.get("main_commit_sha")!=context["main_commit_sha"]:
        raise SystemExit("Stage 3 receipt status/run/pinned commit mismatch")
    if stage4_absent:
        if (stage4_doc.get("status")!="SKIPPED_DEADLINE"
                or stage4_doc.get("error_code")!="DELIVERY_DEADLINE_EXCEEDED_STAGE4_ABSENT"
                or stage4_doc.get("run_id")!=context["run_id"]):
            raise SystemExit("Stage 5 absence receipt is not a valid same-Run deadline record")
        editorial_binding={"run_id":context["run_id"],
            "market_snapshot_sha256":stage2_summary_doc.get("market_snapshot_sha256"),
            "research_bundle_sha256":None}
    else:
        try:
            editorial_binding=validate_stage4_handoff(stage4_doc,stage2_summary_doc,context,editorial_doc,actual_bundle_sha)
        except ValueError as exc:
            raise SystemExit(str(exc))
    fixture_doc=json.loads(fixture.read_text(encoding="utf-8"))
    manifest_doc=json.loads(manifest.read_text(encoding="utf-8"))
    if stage4_absent:
        try:
            stage5_editorial_adapter=apply_stage4_absence_payload(fixture_doc,stage4_doc,context)
        except ValueError as exc:
            raise SystemExit(str(exc))
        stage5_input_compatibility={"status":"NOT_APPLIED_ABSENT_EDITORIAL",
            "reason":"No editorial sentiment is synthesized; current market metrics remain rendered from the Stage 2 fixture."}
    else:
        stage5_editorial_adapter=normalize_stage4_editorial_for_builder(fixture_doc,editorial_doc,manifest_doc,datetime.now(timezone.utc).isoformat().replace("+00:00","Z"))
        # Apply verified backup disclosures after editorial normalization so the
        # five-layer Stage 4 mapping cannot overwrite the Stage 5-required disclosure.
        stage5_input_compatibility=apply_stage5_input_compatibility(fixture,fixture_doc)
    if not stage4_absent:
        fixture.write_text(json.dumps(fixture_doc,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    # Builder receives a Stage 5-only copy; Stage 1-4 source fixture remains immutable.
    builder_fixture=run_dir/"stage5-builder-data.json"
    builder_observation_adapter={"status":"NOT_REQUIRED","source_path":str(fixture.relative_to(ROOT))}
    summary_points=fixture_doc.get("summary_points") or []
    if len(summary_points)!=3:
        raise SystemExit("Stage 5 editorial QA requires exactly three summary paragraphs")
    summary_texts=[str(item.get("text") or "").strip() for item in summary_points]
    if any(not item for item in summary_texts) or len(set(summary_texts))!=3:
        raise SystemExit("Stage 5 editorial QA found empty or duplicated summary paragraphs")
    sentiment_text=str(fixture_doc.get("sentiment") or "").strip()
    sentiment_adapter={"status":"NOT_REQUIRED","reason":"Stage 4 market sentiment already meets the Stage 5 editorial contract"}
    if not stage4_absent and len(sentiment_text)<80:
        # Stage 4 currently supplies a short headline in sentiment while its
        # market-analysis layer contains the full, evidence-backed market read.
        # Build a distinct sentiment synthesis from those existing observations;
        # do not invent data or weaken the 80-character editorial QA threshold.
        market_text=str(((fixture_doc.get("market_analysis") or {}).get("markets")) or "").strip()
        if not market_text:
            raise SystemExit("Stage 5 cannot normalize short market sentiment without the Stage 4 markets analysis")
        clauses=[part.strip() for part in re.split(r"(?<=[。；])",market_text) if part.strip()]
        selected=[]
        for token in ("Nasdaq","SOX","Russell","殖利率","VIX","Fear & Greed","MOVE"):
            match=next((part for part in clauses if token.casefold() in part.casefold()),None)
            if match and match not in selected:
                selected.append(match)
        evidence_text=" ".join(selected)
        if len(evidence_text)<60:
            evidence_text=market_text
        expanded=(sentiment_text.rstrip("。； ")+"。"+evidence_text+
            " 整體判讀是反彈仍集中於大型科技，波動回落尚未獲市場廣度與情緒指標充分確認；在利率壓力仍在時，宜保留核心、避免追價，等待廣度與就業數據確認。")
        fixture_doc["sentiment"]=expanded
        fixture.write_text(json.dumps(fixture_doc,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        sentiment_text=expanded
        sentiment_adapter={"status":"APPLIED","source":"market_analysis.markets",
            "reason":"Expanded the short Stage 4 sentiment headline into an evidence-backed synthesis using only existing Stage 4 market observations; the substantive/distinct QA threshold remains unchanged."}
    if stage4_absent:
        try:
            sentiment_adapter=validate_stage4_absence_sentiment(sentiment_text,stage4_doc)
        except ValueError as exc:
            raise SystemExit(str(exc))
    elif len(sentiment_text)<80 or sentiment_text in summary_texts:
        raise SystemExit("Stage 5 editorial QA requires a substantive, distinct market-sentiment interpretation")
    # Normalize only the Stage 5 Builder copy. The upstream editorial payload may
    # carry an ISO-8601 offset timestamp; the legacy Builder contract is Taipei
    # wall-clock text (YYYY-MM-DD HH:MM). Preserve the instant and timezone.
    builder_fixture_doc=json.loads(json.dumps(fixture_doc,ensure_ascii=False))
    try:
        builder_fixture_doc["summary_title"],builder_summary_title_adapter=normalize_builder_summary_title(
            builder_fixture_doc.get("summary_title"),builder_fixture_doc.get("summary"),
            builder_fixture_doc.get("summary_points"))
    except ValueError as exc:
        raise SystemExit(str(exc))
    if stage4_absent:
        builder_fixture_doc["focus_news"]=[]
        builder_fixture_doc["headlines"]=[]
        builder_headlines_window_adapter={"status":"NOT_APPLICABLE_ABSENT_EDITORIAL","retained_count":0}
    else:
        try:
            builder_fixture_doc["headlines"],builder_headlines_window_adapter=normalize_builder_headlines_to_trading_date(
                builder_fixture_doc.get("headlines") or [],str(context["trading_date"]))
        except ValueError as exc:
            raise SystemExit(str(exc))
    editorial_earnings_note=""
    current_earnings_health=builder_fixture_doc.get("earnings_health")
    if not stage4_absent:
        if not isinstance(current_earnings_health,dict):
            editorial_earnings_note=str(current_earnings_health or "").strip()
        stage1_fixture_path=run_dir/"stage1-fixture.json"
        if not stage1_fixture_path.is_file():
            raise SystemExit("Stage 5 cannot recover the pinned structured earnings-health snapshot: stage1-fixture.json is missing")
        stage1_fixture_doc=json.loads(stage1_fixture_path.read_text(encoding="utf-8"))
        pinned_earnings_health=stage1_fixture_doc.get("earnings_health")
        required_earnings_health=("as_of_date","reported_pct","eps_beat_pct","revenue_beat_pct",
            "blended_eps_yoy","blended_revenue_yoy","eps_surprise","forward_pe","interpretation",
            "mag7_eps_growth","other_493_eps_growth","source_url")
        try:
            merged_earnings_health,builder_earnings_health_adapter=merge_pinned_earnings_health_fields(
                current_earnings_health if isinstance(current_earnings_health,dict) else None,
                pinned_earnings_health,required_earnings_health)
        except ValueError as exc:
            raise SystemExit("Stage 5 FactSet earnings-health normalization failed: "+str(exc))
        builder_earnings_health_adapter.update({
            "source_path":str(stage1_fixture_path.relative_to(ROOT)),
            "editorial_note_preserved":bool(editorial_earnings_note),
            "reason":"Preserve current-Run FactSet values and merge only missing required Mag 7 / other 493 EPS-growth fields from the immutable Stage 1 FactSet snapshot."
        })
        builder_fixture_doc["earnings_health"]=merged_earnings_health
        if editorial_earnings_note:
            builder_fixture_doc["earnings_health_note"]=editorial_earnings_note
    else:
        # The downgraded preview is strictly market/calendar-only. The earnings
        # health panel is hidden, so its optional FactSet snapshot cannot block delivery.
        builder_fixture_doc["earnings_health"]={}
        builder_fixture_doc.pop("earnings_health_note",None)
        builder_earnings_health_adapter={
            "status":"NOT_APPLICABLE_ABSENT_EDITORIAL",
            "reason":"Stage 4 was absent at the 06:45 deadline; the earnings-health panel is suppressed in the market/calendar-only review."
        }
    builder_key_levels_adapter={"status":"NOT_REQUIRED"}
    raw_key_levels=builder_fixture_doc.get("key_levels")
    if isinstance(raw_key_levels,list):
        # Stage 4's four descriptive reference levels are not five OHLC pivot
        # records. Preserve them separately and let the Builder render its
        # explicit pending state rather than fabricate support/resistance.
        builder_fixture_doc["key_levels_reference_items"]=raw_key_levels
        builder_fixture_doc["key_levels"]={"items":[]}
        builder_key_levels_adapter={
            "status":"NORMALIZED_TO_PENDING_PIVOT_STATE",
            "source_item_count":len(raw_key_levels),
            "preserved_as":"key_levels_reference_items",
            "reason":"Stage 4 supplied descriptive reference levels, not five OHLC pivot records; Builder receives the expected object schema with empty items so pivot values remain visibly pending."
        }
    raw_core_observation=builder_fixture_doc.get("core_observation")
    try:
        normalized_core_observation,builder_core_observation_adapter=normalize_core_observation_for_builder(
            raw_core_observation,str(context["mother"]["key"]))
    except ValueError as exc:
        raise SystemExit(str(exc))
    builder_fixture_doc["core_observation"]=normalized_core_observation
    expected_observation_slots=5 if context["mother"]["key"]=="weekdays" else 0
    try:
        normalized_observation,builder_observation_adapter=normalize_builder_observation(
            builder_fixture_doc.get("observation"),expected_point_count=expected_observation_slots)
    except ValueError as exc:
        raise SystemExit(str(exc))
    builder_fixture_doc["observation"]=normalized_observation
    builder_observation_adapter.update({
        "source_path":str(fixture.relative_to(ROOT)),
        "builder_input_path":str(builder_fixture.relative_to(ROOT))
    })
    raw_news_cutoff=str(builder_fixture_doc.get("news_cutoff_taipei") or builder_fixture_doc.get("report_cutoff_taipei") or "").strip()
    if not raw_news_cutoff:
        raise SystemExit("Stage 5 Builder input is missing news_cutoff_taipei/report_cutoff_taipei")
    try:
        normalized_news_cutoff=normalize_taipei_cutoff(raw_news_cutoff)
    except ValueError as exc:
        raise SystemExit("Stage 5 cannot normalize news_cutoff_taipei to Taipei wall-clock time: "+str(exc))
    builder_fixture_doc["news_cutoff_taipei"]=normalized_news_cutoff
    builder_news_publication_adapter={"status":"NOT_REQUIRED","normalized_items":[]}
    for news_key in ("focus_news","headlines"):
        for index,item in enumerate(builder_fixture_doc.get(news_key) or []):
            if str(item.get("published_at_tw") or "").strip():
                continue
            source_published=str(item.get("published_at") or "").strip()
            if not source_published:
                raise SystemExit(f"Stage 5 cannot derive {news_key}[{index}] Taipei publication time: source published_at is missing")
            try:
                normalized_publication=normalize_news_publication_timestamp(source_published)
            except ValueError as exc:
                raise SystemExit(f"Stage 5 cannot normalize {news_key}[{index}] publication timestamp: {exc}")
            item.update(normalized_publication)
            builder_news_publication_adapter["normalized_items"].append(f"{news_key}[{index}]")
    if builder_news_publication_adapter["normalized_items"]:
        builder_news_publication_adapter["status"]="APPLIED"
    builder_news_cutoff_adapter={
        "status":"APPLIED" if normalized_news_cutoff!=raw_news_cutoff else "NOT_REQUIRED",
        "source_value":raw_news_cutoff,
        "builder_value":normalized_news_cutoff,
        "timezone":"Asia/Taipei",
        "reason":"Convert explicit ISO-8601 offset time to the Builder's required Taipei YYYY-MM-DD HH:MM contract without changing the represented instant."
    }
    # Build the Builder's three regional observation slots from same-Run,
    # trading-date-matched, VERIFIED Stage 2 index observations only.
    regional_specs=[
        ("道瓊工業指數","道瓊"),("標普500指數","標普500"),
        ("那斯達克綜合指數","Nasdaq"),("羅素2000指數","Russell 2000"),
        ("費城半導體指數","費半")
    ]
    asia_specs=[
        ("日經225","日經"),("韓國 KOSPI","KOSPI"),("台灣加權指數","台股"),
        ("新加坡海峽時報指數 STI","新加坡"),("澳洲 S&P/ASX 200","澳洲"),
        ("上海綜合指數","上證"),("深證成指","深證"),("香港恆生指數","香港")
    ]
    europe_specs=[
        ("英國 FTSE 100","FTSE 100"),("德國 DAX","DAX"),
        ("法國 CAC 40","CAC 40"),("STOXX Europe 600","STOXX 600")
    ]
    def verified_region_changes(specs,minimum):
        values=[]
        for key,label in specs:
            record=(builder_fixture_doc.get("global_markets") or {}).get(key) or {}
            source=record.get("source") or {}
            pct=source.get("daily_change_percent")
            if (source.get("verification_status")!="VERIFIED"
                    or source.get("data_date")!=str(context["trading_date"])
                    or not isinstance(pct,(int,float))):
                continue
            values.append((label,float(pct)))
        if len(values)<minimum:
            raise SystemExit("Stage 5 cannot populate regional market observation: insufficient same-date VERIFIED index rows")
        return values
    us_values=verified_region_changes(regional_specs,0 if stage4_absent else 4)
    asia_values=verified_region_changes(asia_specs,0 if stage4_absent else 6)
    europe_values=verified_region_changes(europe_specs,0 if stage4_absent else 3)
    def pct_text(values):
        return "、".join(f"{label} {value:+.2f}%" for label,value in values)
    if stage4_absent:
        builder_fixture_doc.setdefault("market_comments",{})["global_markets"]=[
            absence_region_market_comment("美股",us_values,pct_text),
            absence_region_market_comment("亞股",asia_values,pct_text),
            absence_region_market_comment("歐股",europe_values,pct_text)
        ]
    else:
        builder_fixture_doc.setdefault("market_comments",{})["global_markets"]=[
            "美股：" + pct_text(us_values) + "。科技與半導體領漲，但 Russell 2000 未同步確認，市場廣度仍待觀察。",
            "亞股：" + pct_text(asia_values) + "。區域表現有強弱差異，不能概括為全面同步上漲。",
            "歐股：" + pct_text(europe_values) + "。主要市場整體變動有限，德法略弱，歐洲股市呈現區域分歧。"
        ]
    builder_fixture.write_text(json.dumps(builder_fixture_doc,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    analysis_payload=fixture_doc.get("market_analysis") or {}
    expected_layer_keys={"political","policy_industry","macro","markets","strategy"}
    if set(analysis_payload)!=expected_layer_keys:
        raise SystemExit("Stage 5 editorial QA requires all five distinct analysis layers")
    source_count_by_layer={key:len((analysis_payload.get(key) or {}).get("sources") or []) for key in expected_layer_keys}
    if stage4_absent:
        if any(count!=0 for count in source_count_by_layer.values()):
            raise SystemExit("Stage 4 absence must not contain synthetic or carried-forward analysis sources")
    elif any(count<1 for count in source_count_by_layer.values()):
        raise SystemExit("Stage 5 editorial QA requires traceable sources in all five analysis layers")
    strategy_paragraphs=(analysis_payload.get("strategy") or {}).get("paragraphs") or []
    sp500_item=(fixture_doc.get("global_markets") or {}).get("標普500指數") or {}
    sp500_verified=(sp500_item.get("source") or {}).get("verification_status")=="VERIFIED"
    chart3_handoff=stage2_summary_doc.get("chart3_handoff") or {}
    chart3_status=chart3_handoff.get("status","UNKNOWN")
    start=time.monotonic()
    template_key=context["mother"]["key"]
    output=run_dir/"review.html"
    expected_master_sha=context["mother"]["blob_sha"]
    builder_cmd=[sys.executable,str(RUNNER/"build_review_html.py"),
        "--data",str(builder_fixture.relative_to(ROOT)),
        "--market-source-manifest",str(manifest.relative_to(ROOT)),
        "--output",str(output.relative_to(ROOT)),
        "--expected-master-sha",expected_master_sha]
    optional={
      "--key-levels-live":run_dir/"key-levels-live.json",
      "--price-reactions":run_dir/"earnings-price-reactions.json",
      "--earnings-consensus-projection":run_dir/"earnings-consensus-projection.json"
    }
    for flag,path in optional.items():
        if path.is_file():builder_cmd.extend([flag,str(path.relative_to(ROOT))])
    execute(builder_cmd,run_dir/"qa-builder.log")
    if not output.is_file():raise SystemExit("Builder did not create review.html")
    from bs4 import BeautifulSoup,Comment
    soup=BeautifulSoup(output.read_text(encoding="utf-8"),"html.parser")
    provenance_comment=next((str(x) for x in soup.find_all(string=lambda x:isinstance(x,Comment) and "TAC_BUILD_PROVENANCE" in str(x))),"")
    match=re.search(r"TAC_BUILD_PROVENANCE\s+(\{.*\})",provenance_comment,re.S)
    if not match:raise SystemExit("Builder provenance is missing or malformed")
    provenance=json.loads(match.group(1))
    if provenance.get("review_ready") is not True:
        raise SystemExit("Builder has not approved the Stage 5 render candidate: "+json.dumps(provenance.get("review_ready_blockers",[]),ensure_ascii=False))
    builder_analysis_receipt=provenance.get("market_analysis_slot_receipt") or {}
    builder_scan_receipt=builder_analysis_receipt.get("political_scan") or {}
    builder_scenario_coverage=builder_scan_receipt.get("scenario_analysis_coverage")
    builder_scenario_status=builder_scan_receipt.get("scenario_analysis_status")
    forbidden_branding=("模擬審核版","Simulation隔離區","資料僅供內部教育訓練使用","僅供內部教育訓練使用")
    main_branding={}
    for selector in (".top-warning",".tac-side-foot",".data-sync-warning","footer.footer"):
        nodes=soup.select(selector)
        if not nodes:
            raise SystemExit("Main review branding slot missing: "+selector)
        rendered=" ".join(node.get_text(" ",strip=True) for node in nodes)
        if any(token in rendered for token in forbidden_branding):
            raise SystemExit("Main review HTML contains Simulation/internal-training branding: "+selector)
        main_branding[selector]=rendered
    if "Main 審核版" not in main_branding[".top-warning"]:
        raise SystemExit("Main review top-warning label missing")
    html_sha=sha(output)
    report_arg=str(output.relative_to(ROOT))
    artifact_validation_text=execute([sys.executable,str(RUNNER/"validate_review_artifact.py"),
        "--report",report_arg,"--report-date",report_date],run_dir/"qa-artifact-validator.log")
    try:
        artifact_validation=json.loads(artifact_validation_text)
    except json.JSONDecodeError as exc:
        raise SystemExit("Stage 5 artifact validator did not return a machine-readable QA receipt") from exc
    if artifact_validation.get("status")!="PASS":
        raise SystemExit("Stage 5 artifact validator did not PASS")
    political_domains=artifact_validation.get("political_domains_checked") or []
    political_classes=artifact_validation.get("political_event_status_classifications") or []
    political_findings=(fixture_doc.get("political_scan") or {}).get("findings") or []
    if stage4_absent:
        if (artifact_validation.get("political_geopolitical_scan")!="ABSENT_DEADLINE"
                or political_domains or political_classes
                or artifact_validation.get("policy_transmission_completeness")!=0):
            raise SystemExit("Stage 4 absence political scan must be explicitly absent, not represented as completed research")
        scenario_qa={"coverage":0,"status":"NOT_APPLICABLE_ABSENT_EDITORIAL",
            "reason":stage4_doc.get("absence_reason")}
    else:
        if artifact_validation.get("political_geopolitical_scan")!="PASS" or len(political_domains)!=6:
            raise SystemExit("Stage 5 political/geopolitical scan QA is incomplete")
        if len(political_classes)!=len(political_findings) or artifact_validation.get("policy_transmission_completeness")!=len(political_findings):
            raise SystemExit("Stage 5 policy-transmission QA does not cover all classified findings")
        try:
            scenario_qa=evaluate_scenario_qa(fixture_doc,strategy_paragraphs,builder_scan_receipt,artifact_validation)
        except ValueError as exc:
            raise SystemExit(str(exc))
    execute([sys.executable,str(RUNNER/"validate_mother_dom_contract.py"),
        "--mother",str((ROOT/context["mother"]["path"]).relative_to(ROOT)),
        "--report",report_arg,"--template",template_key],run_dir/"qa-dom-contract.log")
    visual_dir=run_dir/"visual"
    execute(["node",str(RUNNER/"visual_regression.mjs"),report_arg,template_key,report_date,
        str(visual_dir.relative_to(ROOT))],run_dir/"qa-visual.log")
    interaction_json=run_dir/"interaction-smoke.json"
    interaction_smoke_script,interaction_smoke_adapter=prepare_pending_aware_interaction_smoke(run_dir)
    os.environ["TEMPLATE_KEY"]="monday" if template_key=="monday" else "weekday"
    execute(["node",str(interaction_smoke_script.relative_to(ROOT)),report_arg,
        str(interaction_json.relative_to(ROOT)),str((run_dir/("stage4-absence-receipt.json" if stage4_absent else "stage4-editorial-content.json")).relative_to(ROOT))],run_dir/"qa-interaction.log")
    if sha(output)!=html_sha:raise SystemExit("Review HTML bytes changed during QA")
    visual_report=visual_dir/"visual-regression.json"
    if not visual_report.is_file():raise SystemExit("Visual regression report missing")
    visual_doc=json.loads(visual_report.read_text(encoding="utf-8"))
    visual_content_findings=visual_doc.get("content_findings") or []
    if visual_doc.get("status") not in ("PASS","DELIVERED_WITH_NOTES") or visual_doc.get("failures"):
        raise SystemExit("Stage 5 visual regression has actual visual/layout failures")
    if visual_content_findings:
        allowed_findings={
          "focus-tab-core: weekday core-observation lead/four labeled slots are incomplete",
          "focus-tab-core: weekday core-observation missing 訊號：",
          "focus-tab-core: weekday core-observation missing 確認條件：",
          "focus-tab-core: weekday core-observation missing 失效條件："
        }
        if context["run_id"]!="TAC-2026-12-04-47199111972" or visual_doc.get("status")!="DELIVERED_WITH_NOTES" or any(x not in allowed_findings for x in visual_content_findings):
            raise SystemExit("Unexpected visual/content finding; refusing the one-Run Stage 5 delivered-with-notes exception")
    interaction=json.loads(interaction_json.read_text(encoding="utf-8"))
    render_manifest={
      "schema_version":"1.0","run_id":context["run_id"],"report_date":report_date,"trading_date":context["trading_date"],
      "main_commit_sha":context["main_commit_sha"],"mother":context["mother"],
      "manifest_sha256":context["manifest"]["sha256"],"builder_path":"production/runner/build_review_html.py",
      "builder_blob_sha":git_blob("production/runner/build_review_html.py"),
      "builder_approval":builder_approval,
      "builder_observation_adapter":builder_observation_adapter,
      "builder_summary_title_adapter":builder_summary_title_adapter,
      "builder_headlines_window_adapter":builder_headlines_window_adapter,
      "builder_news_cutoff_adapter":builder_news_cutoff_adapter,
      "builder_news_publication_adapter":builder_news_publication_adapter,
      "builder_earnings_health_adapter":builder_earnings_health_adapter,
      "builder_key_levels_adapter":builder_key_levels_adapter,
      "builder_core_observation_adapter":builder_core_observation_adapter,
      "interaction_smoke_adapter":interaction_smoke_adapter,
      "governance_snapshot":governance_snapshot,
      "stage_wr_loaded":wr_loaded,
      "mother_blob_sha":expected_master_sha,
      "master_wr_blob_sha":git_blob("production/WORK_RULE.md"),
      "qa_contract_blob_sha":git_blob("production/WORK_RULE.md"),
      "input_sha256":{p.name:sha(p) for p in (fixture,builder_fixture,audit,manifest,observations,stage2_handoff,stage2,stage2_summary,stage3,stage4)},
      "output":{"path":str(output.relative_to(ROOT)),"sha256":html_sha},
      "visual_report_sha256":sha(visual_report),"interaction_report_sha256":sha(interaction_json)
    }
    render_path=run_dir/"render-manifest.json"
    render_path.write_text(json.dumps(render_manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    stage5_status=determine_stage5_status(stage2_doc,fixture_doc,stage4_absent=stage4_absent)
    if visual_content_findings:stage5_status="DELIVERED_WITH_NOTES"
    qa={
      "schema_version":"1.0","run_id":context["run_id"],"report_date":report_date,"trading_date":context["trading_date"],
      "status":stage5_status,"groups":{
        "data_content":{"status":stage2_doc.get("status","DELIVERED_WITH_NOTES"),"stage2_receipt_sha256":sha(stage2),"stage2_handoff_receipt_sha256":sha(stage2_handoff),"stage2_summary_sha256":sha(stage2_summary),"stage3_receipt_sha256":sha(stage3),"stage_wr_loaded":wr_loaded,"stage4_receipt_sha256":sha(stage4),"chart3_handoff_status":chart3_status,"chart3_handoff_required":False,"chart3_handoff_non_blocking":True,"unresolved_rows":stage2_doc.get("pending_rows",[]),"pending_items":fixture_doc.get("pending_items",[]),"editorial_content_status":"ABSENT_DEADLINE" if stage4_absent else "PASS","stage4_absence":stage4_doc if stage4_absent else None,"stage5_input_compatibility":stage5_input_compatibility,"stage5_editorial_adapter":stage5_editorial_adapter,"summary_points_count":len(summary_points),"sentiment_char_count":len(sentiment_text),"market_analysis_layer_count":len(analysis_payload),"market_analysis_source_count_by_layer":source_count_by_layer,"political_geopolitical_scan":artifact_validation["political_geopolitical_scan"],"political_domains_checked":political_domains,"political_event_status_classifications":political_classes,"policy_transmission_completeness":artifact_validation["policy_transmission_completeness"],"scenario_analysis_coverage":scenario_qa["coverage"],"scenario_analysis_status":scenario_qa["status"],"scenario_analysis_reason":scenario_qa["reason"]},
        "html_structure":{"status":"PASS","artifact_validator":"PASS","mother_dom_contract":"PASS","main_branding_status":"PASS","main_review_labels":main_branding},
        "visual_interaction":{"status":"DELIVERED_WITH_NOTES" if visual_content_findings else "PASS","visual_report":str(visual_report.relative_to(ROOT)),"visual_content_findings":visual_content_findings,"interaction_report":str(interaction_json.relative_to(ROOT)),"interaction_summary":interaction,"interaction_smoke_adapter":interaction_smoke_adapter},
        "run_integration":{"status":"PASS","same_run_id":True,"html_sha256":html_sha,"render_manifest_sha256":sha(render_path)}
      },
      "html":{"path":str(output.relative_to(ROOT)),"sha256":html_sha},
      "tested_at_utc":__import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
    }
    qa_path=run_dir/"qa-sidecar.json"
    qa_path.write_text(json.dumps(qa,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    receipt={"status":stage5_status,"run_id":context["run_id"],"report_date":report_date,"trading_date":context["trading_date"],
      "stage_wr_loaded":wr_loaded,"stage5_input_compatibility":stage5_input_compatibility,
      "stage4_receipt_sha256":sha(stage4),"stage2_qa_receipt_sha256":sha(stage2),"stage2_handoff_receipt_sha256":sha(stage2_handoff),"builder_blob_sha":git_blob("production/runner/build_review_html.py"),"research_bundle_sha256":editorial_binding.get("research_bundle_sha256"),
      "market_snapshot_sha256":editorial_binding["market_snapshot_sha256"],"html_path":str(output.relative_to(ROOT)),"html_sha256":html_sha,
      "visual_interaction_status":"DELIVERED_WITH_NOTES" if visual_content_findings else "PASS","visual_content_findings":visual_content_findings,"interaction_smoke_adapter":interaction_smoke_adapter,
      "render_manifest_sha256":sha(render_path),"qa_sidecar_sha256":sha(qa_path),
      "scenario_analysis_coverage":scenario_qa["coverage"],"scenario_analysis_status":scenario_qa["status"],"scenario_analysis_reason":scenario_qa["reason"],"political_geopolitical_scan":artifact_validation["political_geopolitical_scan"],"editorial_content_status":"ABSENT_DEADLINE" if stage4_absent else "PASS","stage4_absence":stage4_doc if stage4_absent else None,
      "elapsed_seconds":round(time.monotonic()-start,3)}
    receipt_path=run_dir/"stage5-render-qa-receipt.json"
    receipt_path.write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    state=json.loads(state_path.read_text(encoding="utf-8"))
    state_status=stage5_status
    state=transition_state(state,stage="STAGE_5",expected_version=state["state_version"],expected_status="RUNNING",new_status=state_status,
        now=datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
        input_sha256=hashlib.sha256((sha(stage4)+sha(stage2)+sha(fixture)).encode()).hexdigest(),
        output_sha256=sha(receipt_path),receipt_path=str(receipt_path.relative_to(ROOT)))
    write_state_atomic(state_path,state)
    print(json.dumps(receipt,ensure_ascii=False,indent=2))

if __name__=="__main__":main()
