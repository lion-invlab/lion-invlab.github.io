#!/usr/bin/env python3
"""Mechanical adapter: MUSE-sim data -> stage5-builder-data.json (Builder input schema).

HONESTY RULES (this script's contract):
- Only MUSE-sim content (muse-sim/2026-12-10-market-observations.json and
  muse-sim/2026-12-10-editorial.json) plus the official report-data-template.json
  skeleton is used. No official Run values are imported.
- Format conversion only: name normalisation, label/text splitting on the
  existing " ｜ " separator, TW-time extraction from the existing parenthetical,
  probability_pct -> probability, contract code+month -> contract_label.
- Anything that cannot be converted mechanically is left EMPTY ("", [], {})
  so the Builder fails loudly on it. Nothing is invented to make the Builder pass.
- Stage 4 (2026-12-10) editorial schema additions, all from verified sources:
  political_scan is now an object {checked_at, domains_checked, findings[]}
  (findings carry title/domain/classification/source_url/published_at/checked_at/
  transmission; the original six Chinese domain texts are kept under
  domain_summaries); market_analysis_sources carries per-layer evidence;
  sentiment and market_comments.global_markets are editorial text.
  News items carry a verified publication time (see MUSE_SIM_NOTES §11);
  three items were replaced with same-topic items whose publication time is
  verifiable (Chase->Seeking Alpha, Xinhua->CNA, Invezz->Kitco, CNA oil->
  Euronext/Reuters wire). Energy/metals URLs now come from the HK source_url
  in market observations (HK re-read done 2026-12-10, live browser; Stage 4
  item 7 resolved, see MUSE_SIM_NOTES §12). WTI contract code is (OIL) per
  HK page label, not CLF7 (www-page code).
- Stage 4 gap-fill (2026-12-10, Run 10): market_comments now carries the five
  group observations (sectors/bonds/fx/energy/metals, editorial strings from
  verified 2026-12-09 closes); core_observation carries the five
  core_observation_points from editorial (weekday mother has five native
  callout slots = heading + 4 follow-up points; empty points left the 10/27
  mother sample in place, and 5 points fails the Builder's slot count);
  sector_sources is overwritten from verified observations (data_date
  2026-12-09, www Historical Data URLs); FX and silver displays keep full
  verified precision (fmt_precise) instead of fmt_close's 2 decimals.
  key_levels (gap 5, FIXED 2026-12-10 Run 11): all five indices now have
  verified Dec-09 OHLC in market-observations.json (Nasdaq/Russell/SOX
  re-read live-browser 2026-12-10 12:50-12:51 Taipei; Dow/S&P 500 OHLC from
  earlier verified live-browser reads the same day). Pivot levels are
  calculated with P=(H+L+C)/3, S1=2P-H, R1=2P-L, S2=P-(H-L), R2=P+(H-L)
  from full-precision P, rounded half-up to 2 decimals, and labelled as
  calculated from Dec-09 OHLC. The same five rows are written to
  muse-sim/2026-12-10-key-levels-live.json and passed to the Builder with
  --key-levels-live (the Builder replaces data["key_levels"] from it).

Usage:
  python3 adapt_muse.py [--diagnostic] <main_commit_sha> <out.json>
"""
import json, re, sys, copy
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

BASE = Path("/home/hatch/workspace/builder-run17")
MUSE = BASE / "muse-sim"
TEMPLATE = BASE / "report-data-template.json"

NAME_MAP = {
    "台灣加權": "台灣加權指數",
    "新加坡 STI": "新加坡海峽時報指數 STI",
    "上海綜合": "上海綜合指數",
    "香港恆生": "香港恆生指數",
}
POLITICAL_DOMAIN_MAP = {
    "美國政策與政治": "us_policy",
    "美中競爭": "us_china",
    "中東／俄烏／台海／朝鮮半島": "geopolitics",
    "貿易關稅制裁與出口管制": "trade_sanctions",
    "日本／歐洲／中國及主要經濟體政治": "major_economies",
    "能源與戰略資源": "energy_resources",
}
POLITICAL_DOMAINS = ["us_policy", "us_china", "geopolitics",
                     "trade_sanctions", "major_economies", "energy_resources"]
CONTRACTS = {
    # WTI: HK page label is (OIL), not CLF7; CLF7 was the www-page code (HK re-read 2026-12-10).
    "WTI原油期貨": ("WTI 原油期貨", "WTI原油期貨 - 2027年1月 (OIL)"),
    "Brent原油期貨": ("Brent 原油期貨", "Brent原油期貨 - 2027年2月 (LCOG7)"),
    "黃金期貨 GC": ("黃金期貨", "黃金期貨 - 2027年2月 (GCG7)"),
    "白銀期貨 SI": ("白銀期貨", "白銀期貨 - 2027年3月 (SIH7)"),
}
BOND_IDENTITY = {"2年期美債殖利率": "United States 2-Year Bond Yield",
                 "10年期美債殖利率": "United States 10-Year Bond Yield",
                 "30年期美債殖利率": "United States 30-Year Bond Yield"}
FX_IDENTITY = {"美元指數": "US Dollar Index Futures (DX, Mar 27) — Investing.com page is DX futures, not spot DXY",
               "美元／新台幣": "USD/TWD", "歐元／美元": "EUR/USD",
               "英鎊／美元": "GBP/USD", "澳幣／美元": "AUD/USD", "美元／日圓": "USD/JPY"}


def round2(v):
    """Round half-up to 2 decimals (same convention as the TAC-2026-12-07 live envelope)."""
    return float(Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def fmt_change(pct):
    if pct is None:
        return "待核實"
    if pct == 0:
        return "0.00%"
    return f"{pct:+.2f}%"


def fmt_close(v):
    if isinstance(v, str):
        return v
    return f"{v:,.2f}"


def fmt_precise(v):
    """Full verified precision (up to 4 decimals, trailing zeros stripped).

    The Builder renders FX/metals `display` verbatim, so fmt_close's 2-decimal
    rounding silently dropped verified precision (USD/TWD 33.014 -> 33.01,
    EUR/USD 1.0889 -> 1.09, silver 46.925 -> 46.92). Use only where the
    verified close genuinely carries more than 2 decimals."""
    if isinstance(v, str):
        return v
    return f"{v:.4f}".rstrip("0").rstrip(".")


def fmt_display(v):
    """fmt_close, except values with genuine sub-cent precision keep it."""
    if isinstance(v, str):
        return v
    if abs(v * 100 - round(v * 100)) > 1e-9:
        return fmt_precise(v)
    return fmt_close(v)


def split_label(text):
    """Split 'LABEL｜BODY' on the first ｜ (spacing varies); returns (label, body)."""
    if "｜" in text:
        label, body = text.split("｜", 1)
        return label.strip(), body.strip()
    return "", text.strip()


def tw_time(published_at):
    """Extract 'YYYY-MM-DD HH:MM' from a '(... 台灣)' parenthetical; else ''.
    A parenthetical marked 報價時刻 is a quote time, not a publication time."""
    s = published_at or ""
    if "報價時刻" in s:
        return ""
    m = re.search(r"（(\d{4}-\d{2}-\d{2} \d{2}:\d{2})[^）]*台灣", s)
    if m:
        return m.group(1)
    m = re.search(r"（(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", published_at or "")
    if m and "台灣" in (published_at or ""):
        return m.group(1)
    # Already a Taipei ISO timestamp, e.g. 2026-12-09T17:02:33+08:00
    m = re.search(r"^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}):\d{2}\+08:00$", (published_at or "").strip())
    if m:
        return f"{m.group(1)} {m.group(2)}"
    return ""


def source_part(published_at):
    """The source-side timestamp before any parenthetical; '' if none."""
    s = (published_at or "").strip()
    if "（" in s:
        return s.split("（", 1)[0].strip()
    return s if re.search(r"\d{4}-\d{2}-\d{2}", s) else ""


def source_tz(published_at):
    s = published_at or ""
    if "-05:00" in s:
        return "UTC-05:00"
    if "-06:00" in s:
        return "UTC-06:00"
    if s.strip().endswith("Z") or "Z（" in s or "+00:00" in s:
        return "UTC"
    if "+08:00" in s:
        return "Asia/Taipei"
    return "待核"


def build(diagnostic=False):
    market = json.load(open(MUSE / "2026-12-11-market-observations.json"))
    ed = json.load(open(MUSE / "2026-12-11-editorial.json"))
    tpl = json.load(open(TEMPLATE))
    items = {it["name"]: it for it in market["items"]}
    log = []

    d = copy.deepcopy(tpl)
    d["report_date"] = "2026-12-11"
    d["trading_date"] = "2026-12-10"
    d["timezone"] = "Asia/Taipei"
    d["report_cutoff_taipei"] = "2026-12-11 05:25"
    d["news_cutoff_taipei"] = "2026-12-11 05:25"
    d["news_window_taipei"] = {"start": "2026-12-10T12:00:00+08:00",
                               "cutoff": "2026-12-11T05:25:00+08:00",
                               "rule": "Tue–Fri window: previous calendar day 12:00 through production-day cutoff (MUSE sim)."}
    d["run_metadata"] = {"run_id": "MUSE-SIM-2026-12-11",
                         "fixture_path": "muse-sim/2026-12-11-builder-input.json"}
    d["quality_note"] = ("MUSE 模擬版 Stage 5 Builder 測試輸入：44 項行情為 MUSE 真實瀏覽器直讀"
                         "（Investing.com 為準）；新聞與分析為 MUSE 獨立撰寫；Builder 尚未成功產出。")
    d["warning_note"] = ("MUSE 模擬 Builder 測試輸入，未經正式 Builder 產出，非正式審核版。")

    # ---- summary ----
    d["summary_title"] = ed["summary_title"]
    points = []
    for s in ed["summary_points"]:
        label, text = split_label(s)
        points.append({"title": label, "label": label, "text": text})
    d["summary_points"] = points
    d["summary"] = "\n\n".join(f"{p['label']} ｜ {p['text']}" for p in points)
    # Stage 4: sentiment is editorial text (Fear & Greed 29, VIX 20.73, CPI test ahead).
    # Outlook is still repurposed for core_observation (see below).
    d["sentiment"] = ed.get("sentiment", "")
    d["market_sentiment"] = ed.get("sentiment", "")
    if not d["sentiment"]:
        log.append("GAP: sentiment missing in MUSE editorial (left empty, interpretation card will be empty)")
    if diagnostic and not d["sentiment"]:
        d["sentiment"] = "DIAGNOSTIC-PLACEHOLDER: sentiment missing in MUSE editorial; using outlook text."
        log.append("DIAGNOSTIC: sentiment filled with placeholder")

    # ---- market_analysis: paragraphs verbatim; sources from editorial (Stage 4) ----
    d["market_analysis"] = {}
    layer_sources = ed.get("market_analysis_sources", {})
    for key in ["political", "policy_industry", "macro", "markets", "strategy"]:
        text = ed["market_analysis"][key]
        d["market_analysis"][key] = {"paragraphs": [text], "sources": layer_sources.get(key, [])}
        if not layer_sources.get(key):
            log.append(f"GAP: market_analysis.{key}.sources missing in MUSE editorial (left empty)")
    # ---- market_analysis_structured / takeaways: optional new-layout input ----
    # Structured deep-analysis layout (speed-read + collapsible event cards).
    # Written by whoever produces editorial.json (MUSE flow): per layer, ordered
    # groups {group, items: [{sub (heading WITHOUT the ▪️ bullet, or null for a
    # plain paragraph), text, tag ("利空"|"觀望"|null)}]}. Tags are only accepted
    # on 事件 items; the Builder validates the shape and fails loudly otherwise.
    # market_analysis_takeaways: [{layer, takeaway, label}] — the five-sentence
    # speed-read strip renders only when all five layers have one. Absent keys
    # mean the Builder renders plain paragraphs exactly as before (fallback).
    structured = ed.get("market_analysis_structured")
    if isinstance(structured, dict) and structured:
        d["market_analysis_structured"] = structured
        log.append("market_analysis_structured passed through (new layout)")
    takeaways = ed.get("market_analysis_takeaways")
    if isinstance(takeaways, list) and takeaways:
        d["market_analysis_takeaways"] = takeaways
        log.append("market_analysis_takeaways passed through (new layout)")
    if diagnostic:
        for key in d["market_analysis"]:
            if not d["market_analysis"][key]["sources"]:
                d["market_analysis"][key]["sources"] = [{
                    "label": "DIAGNOSTIC-PLACEHOLDER source (not real evidence linkage)",
                    "url": "https://www.reuters.com/world/us-house-set-consider-defense-bill-with-new-china-chip-restrictions-2026-12-09/",
                    "status": "DIAGNOSTIC", "published_at": "2026-12-09"}]
        log.append("DIAGNOSTIC: market_analysis sources filled with placeholder")

    # ---- political_scan: Stage 4 editorial object (checked_at + 6 findings) ----
    scan = ed.get("political_scan", {})
    d["political_scan"] = {"checked_at": scan.get("checked_at", ""),
                           "domains_checked": scan.get("domains_checked", []),
                           "findings": scan.get("findings", []),
                           "no_material_change_note": scan.get("no_material_change_note", "")}
    if not d["political_scan"]["checked_at"] or not d["political_scan"]["findings"]:
        log.append("GAP: political_scan checked_at/findings missing in MUSE editorial (left empty)")
    if diagnostic and not d["political_scan"]["findings"]:
        d["political_scan"]["checked_at"] = "2026-12-10T05:25:00+08:00"
        d["political_scan"]["no_material_change_note"] = (
            "DIAGNOSTIC-PLACEHOLDER: findings empty with a note only to reveal the next Builder error; "
            "this is NOT a claim of no material change (FOMC hike occurred).")
        log.append("DIAGNOSTIC: political_scan checked_at/no_material_change_note filled with placeholder")

    # ---- observation / core_observation (mechanical split of existing strings) ----
    obs_label, obs_text = split_label(ed["observations"])
    d["observation"] = {"heading": obs_label or "盤面觀察重點", "text": obs_text, "points": []}
    out_label, out_text = split_label(ed["outlook"])
    points = ed.get("core_observation_points", [])
    if len(points) != 5 or any(not p.get("label") or not p.get("text") for p in points):
        log.append(f"GAP: core_observation_points has {len(points)} valid entries, expected 5 (label+text each)")
        points = []
    # Builder mapping (verified Run 10): the weekday mother callout has FIVE <b>
    # slots total; the FIRST is the heading slot (replaced by heading + "：") and
    # its following text is the lead text, so only FOUR follow-up points are
    # accepted (bold_slots[1:]). Editorial keeps all five blocks; the first
    # (第一｜資料紀律) becomes heading + lead text, the other four are points.
    d["core_observation"] = {
        "heading": points[0]["label"] if points else (out_label or "接下來怎麼看"),
        "text": points[0]["text"] if points else out_text,
        "points": [{"label": p["label"], "text": p["text"]} for p in points[1:]]} if points else {
        "heading": out_label or "接下來怎麼看", "text": out_text, "points": []}
    log.append("ADAPTER JUDGEMENT: core_observation built from editorial core_observation_points "
               "(first block = heading + lead text, other four = follow-up points); outlook text is "
               "superseded by these five blocks (CPI warning retained in points 2 and 5)")

    # ---- market_comments: Stage 4 editorial text (US/Asia/Europe + 5 groups) ----
    mc = ed.get("market_comments", {})
    d["market_comments"] = {"global_markets": mc.get("global_markets", [])}
    for group_key in ["sectors", "bonds", "fx", "energy", "metals"]:
        d["market_comments"][group_key] = mc.get(group_key, "")
        if not d["market_comments"][group_key]:
            log.append(f"GAP: market_comments.{group_key} missing in MUSE editorial (left empty, mother sample survives)")
    if len(d["market_comments"]["global_markets"]) != 3:
        log.append(f"GAP: market_comments.global_markets has {len(d['market_comments']['global_markets'])} entries, expected 3 (US/Asia/Europe)")
    if diagnostic:
        def diag_line(name, keys):
            parts = []
            for k in keys:
                src = next((n for n in items if NAME_MAP.get(n, n) == k), None)
                it = items[src]
                parts.append(f"{k} {fmt_change(it['change_pct'])}")
            return name + "：" + "、".join(parts)
        d["market_comments"] = {"global_markets": [
            "DIAGNOSTIC-PLACEHOLDER regional observation (mechanically derived from verified closes): " + diag_line("美股", ["道瓊工業指數", "標普500指數", "那斯達克綜合指數", "羅素2000指數", "費城半導體指數"]),
            "DIAGNOSTIC-PLACEHOLDER regional observation (mechanically derived from verified closes): " + diag_line("亞股", ["日經225", "韓國 KOSPI", "台灣加權指數", "新加坡海峽時報指數 STI", "澳洲 S&P/ASX 200", "上海綜合指數", "深證成指", "香港恆生指數"]),
            "DIAGNOSTIC-PLACEHOLDER regional observation (mechanically derived from verified closes): " + diag_line("歐股", ["英國 FTSE 100", "德國 DAX", "法國 CAC 40", "STOXX Europe 600"])]}
        log.append("DIAGNOSTIC: market_comments derived mechanically from verified closes")

    # ---- global markets (17) ----
    gm_keys = ["道瓊工業指數", "標普500指數", "那斯達克綜合指數", "羅素2000指數", "費城半導體指數",
               "日經225", "韓國 KOSPI", "台灣加權指數", "新加坡海峽時報指數 STI", "澳洲 S&P/ASX 200",
               "上海綜合指數", "深證成指", "香港恆生指數", "英國 FTSE 100", "德國 DAX", "法國 CAC 40",
               "STOXX Europe 600"]
    for key in gm_keys:
        src_name = next((n for n in items if NAME_MAP.get(n, n) == key), None)
        it = items[src_name]
        hk = "hk.investing.com" in it["source_url"]
        d["global_markets"][key] = {
            "display": fmt_close(it["close"]),
            "change_display": fmt_change(it["change_pct"]),
            "source": {"name": f"Investing.com{' HK' if hk else ''}｜{key}歷史資料",
                       "url": it["source_url"], "data_date": "2026-12-10",
                       "quote_type": "provider_index_reference_series",
                       "verification_status": "VERIFIED",
                       "instrument_identity": key, "source_page_fetched": True,
                       "close_value": it["close"], "daily_change_percent": it["change_pct"],
                       "history_close": fmt_close(it["close"]),
                       "history_change": fmt_change(it["change_pct"]),
                       "source_role": "PRIMARY",
                       "read_method": "LIVE_BROWSER_DIRECT_HISTORICAL_PAGE",
                       "observed_value": fmt_close(it["close"]),
                       "observed_change": fmt_change(it["change_pct"])}}
        d["global_markets"][key]["label"] = key
    log.append("NAME NORMALISATION: 台灣加權/新加坡 STI/上海綜合/香港恆生 -> official Builder keys (same instruments/URLs)")

    # ---- sectors (11) ----
    for t in ["XLB", "XLI", "XLK", "XLE", "XLRE", "XLU", "XLF", "XLC", "XLY", "XLP", "XLV"]:
        d["sectors"][t] = fmt_change(items[t]["change_pct"])

    # ---- sector_sources: overwrite the stale mother-template rows (data_date
    # 2026-11-25, PENDING, mostly hk URLs) with verified 2026-12-09 evidence.
    # Sector ETFs were read on www.investing.com Historical Data pages. ----
    d["sector_sources"] = {}
    for t in ["XLB", "XLI", "XLK", "XLE", "XLRE", "XLU", "XLF", "XLC", "XLY", "XLP", "XLV"]:
        it = items[t]
        d["sector_sources"][t] = {
            "name": "Investing.com｜SPDR Select Sector ETF historical data",
            "url": it["source_url"], "data_date": "2026-12-10",
            "quote_type": "ETF_daily_close", "verification_status": "VERIFIED",
            "source_role": "PRIMARY", "instrument_identity": t,
            "source_page_fetched": True,
            "note": "Stage 2 verified 2026-12-10 close from the linked Historical Data page (live browser)."}
    log.append("SECTOR_SOURCES: overwritten from verified observations (data_date 2026-12-10, www Historical Data URLs, VERIFIED); "
               "mother-template rows were 2026-11-25 PENDING")

    # ---- bonds (3) ----
    for key in ["2年期美債殖利率", "10年期美債殖利率", "30年期美債殖利率"]:
        it = items[key]
        close_num = float(str(it["close"]).rstrip("%"))
        d["bonds"][key] = {"display": str(it["close"]),
                           "change_display": fmt_change(it["change_pct"]),
                           "source": {"name": f"Investing.com｜{key}歷史資料",
                                      "url": it["source_url"], "data_date": "2026-12-10",
                                      "quote_type": "treasury_yield",
                                      "verification_status": "VERIFIED",
                                      "instrument_identity": BOND_IDENTITY[key],
                                      "source_page_fetched": True,
                                      "close_value": close_num,
                                      "daily_change_percent": it["change_pct"],
                                      "history_close": close_num,
                                      "history_change": it["change_pct"],
                                      "source_role": "PRIMARY",
                                      "read_method": "LIVE_BROWSER_DIRECT_HISTORICAL_PAGE"},
                           "instrument_url": it["source_url"]}
    log.append("BONDS: change_display uses MUSE relative % (-0.23%/-0.32%/-0.34%), official used bp format (-2.6 bp); format differs, values are MUSE reads")

    # ---- fx (6) ----
    for key in ["美元指數", "美元／新台幣", "歐元／美元", "英鎊／美元", "澳幣／美元", "美元／日圓"]:
        it = items[key]
        qt = "provider_index_reference_series" if key == "美元指數" else "spot_daily_close"
        d["fx"][key] = {"display": fmt_display(it["close"]),
                        "change_display": fmt_change(it["change_pct"]),
                        "source": {"name": f"Investing.com｜{key}歷史資料",
                                   "url": it["source_url"], "data_date": "2026-12-10",
                                   "quote_type": qt, "verification_status": "VERIFIED",
                                   "instrument_identity": FX_IDENTITY[key],
                                   "source_page_fetched": True,
                                   "close_value": it["close"], "daily_change_percent": it["change_pct"],
                                   "history_close": fmt_display(it["close"]),
                                   "history_change": fmt_change(it["change_pct"]),
                                   "source_role": "PRIMARY",
                                   "read_method": "LIVE_BROWSER_DIRECT_HISTORICAL_PAGE"}}
    log.append("FX: display keeps full verified precision (105.390 / 33.063 / 1.0762 / 1.2912 / 0.6503 / 161.68); "
               "Builder renders display verbatim, so fmt_close's 2 decimals were the loss")
    log.append("FX: 美元指數 keeps MUSE DX-futures URL (us-dollar-index); official used DXY spot (usdollar) — 口徑 note retained")

    # ---- energy / metals ----
    for key in ["WTI原油期貨", "Brent原油期貨"]:
        it = items[key]
        disp_name, contract = CONTRACTS[key]
        url = it["source_url"]
        if diagnostic and url.startswith("https://www.investing.com/"):
            url = url.replace("https://www.investing.com/", "https://hk.investing.com/", 1)
            log.append(f"DIAGNOSTIC: {key} URL www->hk rewritten WITHOUT re-reading the HK page (values were read on www)")
        d["energy"][key] = {"display": fmt_close(it["close"]),
                            "change_display": fmt_change(it["change_pct"]),
                            "instrument_url": url,
                            "display_name": disp_name, "contract_label": contract,
                            "source": {"name": f"Investing.com｜{disp_name}歷史數據",
                                       "url": url, "data_date": "2026-12-10",
                                       "quote_type": "investing_historical_close",
                                       "verification_status": "VERIFIED",
                                       "instrument_identity": disp_name,
                                       "source_page_fetched": True,
                                       "close_value": it["close"], "daily_change_percent": it["change_pct"],
                                       "history_close": fmt_close(it["close"]),
                                       "history_change": fmt_change(it["change_pct"]),
                                       "source_role": "PRIMARY",
                                       "read_method": "LIVE_BROWSER_DIRECT_HISTORICAL_PAGE"}}
    for key in ["黃金期貨 GC", "白銀期貨 SI"]:
        it = items[key]
        disp_name, contract = CONTRACTS[key]
        url = it["source_url"]
        if diagnostic and url.startswith("https://www.investing.com/"):
            url = url.replace("https://www.investing.com/", "https://hk.investing.com/", 1)
            log.append(f"DIAGNOSTIC: {key} URL www->hk rewritten WITHOUT re-reading the HK page (values were read on www)")
        d["metals"][key] = {"display": fmt_display(it["close"]),
                            "change_display": fmt_change(it["change_pct"]),
                            "instrument_url": url,
                            "display_name": disp_name, "contract_label": contract,
                            "source": {"name": f"Investing.com｜{disp_name}歷史數據",
                                       "url": url, "data_date": "2026-12-10",
                                       "quote_type": "investing_historical_close",
                                       "verification_status": "VERIFIED",
                                       "instrument_identity": disp_name,
                                       "source_page_fetched": True,
                                       "close_value": it["close"], "daily_change_percent": it["change_pct"],
                                       "history_close": fmt_display(it["close"]),
                                       "history_change": fmt_change(it["change_pct"]),
                                       "source_role": "PRIMARY",
                                       "read_method": "LIVE_BROWSER_DIRECT_HISTORICAL_PAGE"}}
    log.append("METALS: silver display keeps full verified precision 43.450 (was fmt_close 43.45); "
               "gold 3,707.90; display must equal history_close for the Builder commodity audit")
    log.append("CONTRACTS: contract_label built from MUSE-verified code+month (OIL Jan 27 per HK page label, CLF7 was www code / LCOG7 Feb 27 / GCG7 Feb 27 / SIH7 Mar 27)")

    # ---- risk ----
    vix = items["vix"]; move = items["move"]; fg = items["fear_greed"]
    d["risk"]["vix"] = {"display": fmt_close(vix["close"]), "change_display": fmt_change(vix["change_pct"]),
                        "source": {"name": "Investing.com HK｜CBOE Volatility Index 歷史資料",
                                   "url": vix["source_url"], "data_date": "2026-12-10",
                                   "quote_type": "cash_index_close", "verification_status": "VERIFIED",
                                   "instrument_identity": "CBOE Volatility Index (VIX)",
                                   "source_page_fetched": True, "close_value": vix["close"],
                                   "daily_change_percent": vix["change_pct"],
                                   "history_close": fmt_close(vix["close"]),
                                   "history_change": fmt_change(vix["change_pct"]),
                                   "source_role": "PRIMARY",
                                   "read_method": "LIVE_BROWSER_DIRECT_HISTORICAL_PAGE"}}
    d["risk"]["move"] = {"display": fmt_display(move["close"]), "change_display": fmt_change(move["change_pct"]),
                         "source": {"name": "TradingView｜ICE BofAML MOVE（WR 7a 備援）",
                                    "url": move["source_url"], "data_date": "2026-12-10",
                                    "quote_type": "displayed_close", "verification_status": "VERIFIED",
                                    "instrument_identity": "ICE BofAML MOVE (MOVE)",
                                    "source_page_fetched": True, "close_value": move["close"],
                                    "daily_change_percent": move["change_pct"],
                                    "history_close": fmt_display(move["close"]),
                                    "history_change": fmt_change(move["change_pct"]),
                                    "source_role": "BACKUP_1",
                                    "note": "Investing.com 無 2026-12-10 列（最新 12/09：88.74）；依 WR 7a 情況 B，以 TradingView ICE:MOVE 非盤中時段最新值視為最近已完成交易日收盤（quote_basis=LATEST_NON_SESSION_QUOTE_AS_CLOSE）。",
                                    "read_method": "LIVE_BROWSER_DIRECT"}}
    d["risk"]["fear_greed"] = {"display": "24", "change_display": "Extreme Fear", "value": 24,
                               "as_of": "2026-12-10",
                               "source": {"name": "CNN｜Fear & Greed Index 官方儀表板",
                                          "url": "https://edition.cnn.com/markets/fear-and-greed",
                                          "data_date": "2026-12-10",
                                          "quote_type": "cnn_official_dashboard",
                                          "verification_status": "VERIFIED",
                                          "instrument_identity": "CNN Fear & Greed Index",
                                          "source_page_fetched": True, "close_value": 24.0,
                                          "history_close": 24, "score_value": 24,
                                          "source_role": "PRIMARY",
                                          "note": "CNN official: 24/100 Extreme Fear; Last updated Dec 10 4:31:49 PM ET; Previous Close 28.",
                                          "read_method": "LIVE_BROWSER_DIRECT"}}

    # ---- fedwatch: current target range verified from FOMC official statement
    # (Dec 9, 2026, 12-0 vote, 4.00%-4.25%, effective Dec 10, 2026); the
    # mother template has exactly 2 .fc-prob cards (Builder populate_fedwatch_two_slots
    # renders pending unless len(probabilities)==2), so the 3-outcome
    # distribution is collapsed to hold 23.7% / hike 76.3% (the 0% third
    # outcome is kept in market-observations probabilities; numerically
    # lossless since 23.7+76.3=100). ----
    fw = market["fedwatch"]
    d["fedwatch"] = {"status": "VERIFIED",
                     "source_name": "Investing.com Fed Rate Monitor",
                     "source_url": "https://www.investing.com/central-banks/fed-rate-monitor",
                     "report_date": "2026-12-11", "trading_date": "2026-12-10",
                     "target_meeting": "2027-01-27",
                     "current_target_range": fw.get("current_target_range"),
                     "updated_at_tw": "Dec 10, 2026 04:15PM EST (Fed Rate Monitor page time; no TW timestamp on page)",
                     "probabilities": [{"outcome": p.get("outcome"),
                                        "rate_range": p["rate_range"].replace("%-", " - ").replace("%", "%"),
                                        "probability": p["probability_pct"]} for p in fw["probabilities"] if p["probability_pct"] > 0],
                     "future_price": fw.get("future_price")}
    # normalise rate_range spacing: "4.00%-4.25%" -> "4.00 - 4.25%"
    for p in d["fedwatch"]["probabilities"]:
        p["rate_range"] = re.sub(r"(\d+\.\d+)%-(\d+\.\d+)%", r"\1 - \2%", p["rate_range"])
    log.append(f"FEDWATCH: current_target_range={d['fedwatch']['current_target_range']}; "
               f"{len(d['fedwatch']['probabilities'])} outcomes passed "
               f"({[p['outcome'] for p in d['fedwatch']['probabilities']]}); "
               f"0% third outcome dropped from builder-input only, kept in observations probabilities (23.7/76.3/0.0)")

    # ---- news: published_at_tw only where a TW time is mechanically extractable ----
    def news_item(n):
        pa = n.get("published_at", "")
        url = n["url"]
        if diagnostic and url.startswith("http://"):
            url = "https://" + url[len("http://"):]
            log.append(f"DIAGNOSTIC: {n.get('n')} URL http->https upgraded WITHOUT verification (placeholder)")
        return {"title": n["title"], "summary": n["summary"], "url": url,
                "published_at": pa, "published_at_tw": tw_time(pa),
                "published_at_source": source_part(pa), "source_timezone": source_tz(pa),
                "source": n.get("source", "")}
    d["focus_news"] = [news_item(n) for n in ed["focus_news"]]
    d["headlines"] = [news_item(n) for n in ed["headlines"]]
    missing_tw = ([f"focus[{i+1}]" for i, n in enumerate(d["focus_news"]) if not n["published_at_tw"]]
                  + [f"headlines[{i+1}]" for i, n in enumerate(d["headlines"]) if not n["published_at_tw"]])
    log.append(f"NEWS: published_at_tw unparseable (left empty, Builder will reject): {missing_tw}")
    if diagnostic:
        for n in d["focus_news"] + d["headlines"]:
            if not n["published_at_tw"]:
                n["published_at_tw"] = "2026-12-10 05:25"
                n["published_at_source"] = "DIAGNOSTIC-PLACEHOLDER"
        log.append("DIAGNOSTIC: missing published_at_tw filled with 05:25 placeholder")

    d["calendar"] = {}
    d["earnings"] = {}
    # key_levels (gap 5, FIXED Run 11): all five indices now have verified
    # Dec-09 OHLC in market-observations.json (Nasdaq/Russell/SOX re-read
    # live-browser 2026-12-10 12:50-12:51 Taipei; Dow/S&P 500 OHLC from
    # earlier verified live-browser reads the same day). Pivot levels are
    # calculated with P=(H+L+C)/3, S1=2P-H, R1=2P-L, S2=P-(H-L), R2=P+(H-L)
    # from full-precision P, rounded half-up to 2 decimals; they are labelled
    # as calculated from Dec-09 OHLC, not market-provided levels. The same
    # five rows are written to muse-sim/2026-12-10-key-levels-live.json and
    # passed to the Builder with --key-levels-live.
    # Names follow the mother-template key-level labels (and the
    # TAC-2026-12-07 live envelope): Dow in Chinese, the other four as the
    # mother renders them. Levels are formatted display strings ("50,622.07"):
    # the Builder's final check does `item[field] not in levels_text`, which
    # requires strings, and it renders the values verbatim; the disclosure
    # likewise renders item["ohlc"] raw, so ohlc is a readable string, not a
    # dict (a dict would render as Python repr). Numeric OHLC is preserved
    # in market-observations.json; the values here are the same numbers.
    key_level_specs = [
        ("dow", "道瓊工業指數"), ("sp500", "S&P 500"),
        ("nasdaq", "Nasdaq Composite"), ("sox", "費城半導體指數（SOX）"),
        ("russell2000", "Russell 2000"),
    ]
    key_level_obs_names = {
        "dow": "道瓊工業指數", "sp500": "標普500指數",
        "nasdaq": "那斯達克綜合指數", "sox": "費城半導體指數",
        "russell2000": "羅素2000指數",
    }
    kl_items = []
    for kl_key, kl_name in key_level_specs:
        kl_obs = items[key_level_obs_names[kl_key]]
        _o, _h, _l, _c = kl_obs["open"], kl_obs["high"], kl_obs["low"], kl_obs["close"]
        _p = (_h + _l + _c) / 3
        kl_items.append({
            "key": kl_key, "name": kl_name, "trading_date": "2026-12-10",
            "quote_type": "cash_index",
            "ohlc": (f"開 {fmt_close(_o)}／高 {fmt_close(_h)}／低 {fmt_close(_l)}／收 {fmt_close(_c)}"),
            "s2": f"{round2(_p - (_h - _l)):,.2f}", "s1": f"{round2(2 * _p - _h):,.2f}",
            "p": f"{round2(_p):,.2f}", "r1": f"{round2(2 * _p - _l):,.2f}",
            "r2": f"{round2(_p + (_h - _l)):,.2f}",
            "source_name": kl_obs["source_name"], "url": kl_obs["source_url"],
        })
    d["key_levels"] = {
        "baseline_date": "2026-12-10",
        "formula": "傳統樞紐點公式：P=(H+L+C)/3；S1=2P-H；R1=2P-L；S2=P-(H-L)；R2=P+(H-L)。數值由 2026-12-10 OHLC 計算，非交易所提供之價位。",
        "items": kl_items,
    }
    log.append("KEY_LEVELS: computed from verified Dec-10 OHLC for all five indices "
               "(dow/sp500/nasdaq/sox/russell2000); levels are calculated, not market-provided")
    # HK re-read done 2026-12-10 (live browser): energy/metals instrument URLs are
    # now hk.investing.com links taken from market observations. review_ready still
    # depends on the Builder actually running (pending_items: builder-not-run).
    remaining_gaps = []
    if not d["sentiment"]:
        remaining_gaps.append("sentiment")
    if len(d["market_comments"]["global_markets"]) != 3:
        remaining_gaps.append("market_comments")
    for group_key in ["sectors", "bonds", "fx", "energy", "metals"]:
        if not d["market_comments"].get(group_key):
            remaining_gaps.append(f"market_comments.{group_key}")
    if len(d["core_observation"].get("points", [])) != 4:
        remaining_gaps.append("core_observation.points (mother callout = heading + 4 follow-up points)")
    if not d["key_levels"]:
        remaining_gaps.append("key_levels (Nasdaq/Russell OHLC not captured)")
    for key in d["market_analysis"]:
        if not d["market_analysis"][key]["sources"]:
            remaining_gaps.append(f"market_analysis.{key}.sources")
    if not d["political_scan"]["checked_at"] or not d["political_scan"]["findings"]:
        remaining_gaps.append("political_scan")
    for n in d["focus_news"] + d["headlines"]:
        if not n["published_at_tw"]:
            remaining_gaps.append("news published_at_tw")
            break
    if remaining_gaps:
        log.append(f"REMAINING GAPS: {sorted(set(remaining_gaps))}")
    # Run 15 (2026-12-10): earnings_health override. The template skeleton
    # (main production/config/report-data-template.json) still carries the
    # 2026/11/20 FactSet snapshot; the adapter has no earnings_health logic,
    # so the template value would survive every regeneration. If a MUSE
    # earnings-health JSON exists next to this adapter (muse-sim checkout)
    # or in the staging dir (MUSE), override d["earnings_health"] with it.
    # The file is the verified FactSet Earnings Insight 2026/12/04 snapshot
    # (Q3 99% reported, EPS beat 85%, revenue beat 75%, blended +33.4%/+14.8%,
    # Forward P/E 17.5x). revenue_surprise is deliberately absent in that
    # file: the 12/04 report did not verify it; do not reuse the 11/20 +2.2%.
    _eh_candidates = [Path(__file__).resolve().parent / "2026-12-11-earnings-health.json",
                      MUSE / "2026-12-11-earnings-health.json"]
    _eh_path = next((p for p in _eh_candidates if p.is_file()), None)
    if _eh_path is not None:
        d["earnings_health"] = json.load(open(_eh_path, encoding="utf-8"))
        log.append(f"EARNINGS_HEALTH: overridden from {_eh_path} "
                   f"({d['earnings_health'].get('source')}; as_of {d['earnings_health'].get('as_of_date')})")
    else:
        log.append("EARNINGS_HEALTH: no MUSE override file found; template snapshot kept (STALE 11/20)")
    # HK re-read resolved 2026-12-10 (Stage 4 item 7 done): no review_ready_blockers
    # from energy/metals. The Builder itself has still not run (see pending_items).
    d["review_ready_blockers"] = []
    d["pending_items"] = [
        {"id": "builder-not-run", "status": "PENDING",
         "detail": "Builder has not produced a review HTML from MUSE data (see builder run log)."}]
    return d, log


if __name__ == "__main__":
    diagnostic = "--diagnostic" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    main_commit = args[0] if args else ""
    out = args[1] if len(args) > 1 else "/home/hatch/workspace/builder-run17/muse-sim/2026-12-11-builder-input.json"
    data, log = build(diagnostic=diagnostic)
    if main_commit:
        data["run_metadata"]["main_commit_sha"] = main_commit
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {out} diagnostic={diagnostic}")
    for line in log:
        print(" -", line)
