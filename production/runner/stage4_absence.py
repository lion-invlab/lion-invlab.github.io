"""Explicit, non-analytical editorial payload for a Stage 4 06:45 absence."""
from __future__ import annotations

ANALYSIS_LAYERS=("political","policy_industry","macro","markets","strategy")

def apply_stage4_absence_payload(fixture:dict, receipt:dict, context:dict)->dict:
    if receipt.get("status")!="SKIPPED_DEADLINE":
        raise ValueError("Stage 4 absence payload requires SKIPPED_DEADLINE receipt")
    if receipt.get("error_code")!="DELIVERY_DEADLINE_EXCEEDED_STAGE4_ABSENT":
        raise ValueError("Stage 4 absence receipt has an unexpected error_code")
    for key in ("run_id","report_date","trading_date"):
        if receipt.get(key)!=context.get(key):
            raise ValueError(f"Stage 4 absence receipt {key} differs from the current Run")
    error_code=str(receipt.get("error_code") or "").strip()
    reason=str(receipt.get("absence_reason") or "").strip()
    if not error_code or not reason:
        raise ValueError("Stage 4 absence receipt must retain error_code and reason")
    marker=f"本日分析缺席，僅行情與行事曆。缺席原因：{error_code}｜{reason}"
    fixture["editorial_absence"]={
        "status":"ABSENT_DEADLINE","run_id":context["run_id"],
        "report_date":context["report_date"],"trading_date":context["trading_date"],
        "error_code":error_code,"reason":reason,"display_text":marker
    }
    fixture["summary_title"]="本日分析缺席，僅行情與行事曆"
    fixture["summary"]=marker
    fixture["summary_points"]=[
        {"label":"總結","text":marker+" 不提供市場總結或方向判斷。"},
        {"label":"市場情緒","text":"本日市場情緒分析缺席；不引用舊文、不推測市場情緒。原因："+error_code+"｜"+reason},
        {"label":"投資策略","text":"本日投資策略分析缺席；不提供買賣建議或深度解析。原因："+error_code+"｜"+reason}
    ]
    fixture["sentiment"]="本日市場情緒分析缺席。原因："+error_code+"｜"+reason
    fixture["market_analysis"]={
        key:{"paragraphs":[marker],"sources":[]} for key in ANALYSIS_LAYERS
    }
    fixture["focus_news"]=[]
    fixture["headlines"]=[]
    fixture["special_focus"]=None
    absence_only_note="本日分析缺席；僅列示行情數據，不提供市場解讀。"
    fixture["market_comments"]={
        "global_markets":[absence_only_note,absence_only_note,absence_only_note],
        "sectors":absence_only_note,"bonds":absence_only_note,"fx":absence_only_note,
        "energy":absence_only_note,"metals":absence_only_note
    }
    fixture["political_scan"]={
        "status":"ABSENT_DEADLINE","checked_at":receipt.get("declared_at_taipei"),
        "domains_checked":[],"findings":[],"no_material_change_note":"",
        "absence_reason":reason
    }
    fixture["core_observation"]={"heading":"本日分析缺席","text":marker,"points":[]}
    fixture["observation"]={"heading":"盤面觀察重點","text":marker,"points":[]}
    return {
        "status":"APPLIED","error_code":error_code,"reason":reason,
        "analysis_layers":list(ANALYSIS_LAYERS),"source_evidence_count":0,
        "focus_news_count":0,"headline_count":0,
        "rule":"No previous report copy, synthetic analysis, invented sources, or market interpretation."
    }
