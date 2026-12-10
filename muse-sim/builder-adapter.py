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
  Euronext/Reuters wire). Energy/metals URLs are NOT rewritten to HK:
  HK re-reads need a live browser and are still pending (Stage 4 item 7).
- --diagnostic fills already-recorded blockers with clearly labelled
  DIAGNOSTIC-PLACEHOLDER values ONLY to reveal the NEXT Builder error.
  Diagnostic output must never be committed as a real fixture.

Usage:
  python3 adapt_muse.py [--diagnostic] <main_commit_sha> <out.json>
"""
import json, re, sys, copy
from pathlib import Path

BASE = Path("/tmp/builder")
MUSE = BASE / "muse"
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
    "WTI原油期貨": ("WTI 原油期貨", "WTI原油期貨 - 2027年1月 (CLF7)"),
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
    market = json.load(open(MUSE / "2026-12-10-market-observations.json"))
    ed = json.load(open(MUSE / "2026-12-10-editorial.json"))
    tpl = json.load(open(TEMPLATE))
    items = {it["name"]: it for it in market["items"]}
    log = []

    d = copy.deepcopy(tpl)
    d["report_date"] = "2026-12-10"
    d["trading_date"] = "2026-12-09"
    d["timezone"] = "Asia/Taipei"
    d["report_cutoff_taipei"] = "2026-12-10 05:25"
    d["news_cutoff_taipei"] = "2026-12-10 05:25"
    d["news_window_taipei"] = {"start": "2026-12-09T12:00:00+08:00",
                               "cutoff": "2026-12-10T05:25:00+08:00",
                               "rule": "Tue–Fri window: previous calendar day 12:00 through production-day cutoff (MUSE sim)."}
    d["run_metadata"] = {"run_id": "MUSE-SIM-2026-12-10",
                         "fixture_path": "muse-sim/2026-12-10-builder-input.json"}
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
    d["core_observation"] = {"heading": out_label or "接下來怎麼看", "text": out_text, "points": []}
    log.append("ADAPTER JUDGEMENT: outlook repurposed as core_observation (no new words added)")

    # ---- market_comments: Stage 4 editorial text (US/Asia/Europe, from verified closes) ----
    d["market_comments"] = {"global_markets": ed.get("market_comments", {}).get("global_markets", [])}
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
                       "url": it["source_url"], "data_date": "2026-12-09",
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

    # ---- bonds (3) ----
    for key in ["2年期美債殖利率", "10年期美債殖利率", "30年期美債殖利率"]:
        it = items[key]
        close_num = float(str(it["close"]).rstrip("%"))
        d["bonds"][key] = {"display": str(it["close"]),
                           "change_display": fmt_change(it["change_pct"]),
                           "source": {"name": f"Investing.com｜{key}歷史資料",
                                      "url": it["source_url"], "data_date": "2026-12-09",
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
    log.append("BONDS: change_display uses MUSE relative % (-0.91% etc.), official used bp format (-2.6 bp); format differs, values are MUSE reads")

    # ---- fx (6) ----
    for key in ["美元指數", "美元／新台幣", "歐元／美元", "英鎊／美元", "澳幣／美元", "美元／日圓"]:
        it = items[key]
        qt = "provider_index_reference_series" if key == "美元指數" else "spot_daily_close"
        d["fx"][key] = {"display": fmt_close(it["close"]),
                        "change_display": fmt_change(it["change_pct"]),
                        "source": {"name": f"Investing.com｜{key}歷史資料",
                                   "url": it["source_url"], "data_date": "2026-12-09",
                                   "quote_type": qt, "verification_status": "VERIFIED",
                                   "instrument_identity": FX_IDENTITY[key],
                                   "source_page_fetched": True,
                                   "close_value": it["close"], "daily_change_percent": it["change_pct"],
                                   "history_close": fmt_close(it["close"]),
                                   "history_change": fmt_change(it["change_pct"]),
                                   "source_role": "PRIMARY",
                                   "read_method": "LIVE_BROWSER_DIRECT_HISTORICAL_PAGE"}}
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
                                       "url": url, "data_date": "2026-12-09",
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
        d["metals"][key] = {"display": fmt_close(it["close"]),
                            "change_display": fmt_change(it["change_pct"]),
                            "instrument_url": url,
                            "display_name": disp_name, "contract_label": contract,
                            "source": {"name": f"Investing.com｜{disp_name}歷史數據",
                                       "url": url, "data_date": "2026-12-09",
                                       "quote_type": "investing_historical_close",
                                       "verification_status": "VERIFIED",
                                       "instrument_identity": disp_name,
                                       "source_page_fetched": True,
                                       "close_value": it["close"], "daily_change_percent": it["change_pct"],
                                       "history_close": fmt_close(it["close"]),
                                       "history_change": fmt_change(it["change_pct"]),
                                       "source_role": "PRIMARY",
                                       "read_method": "LIVE_BROWSER_DIRECT_HISTORICAL_PAGE"}}
    log.append("CONTRACTS: contract_label built from MUSE-verified code+month (CLF7 Jan 27 / LCOG7 Feb 27 / GCG7 Feb 27 / SIH7 Mar 27)")

    # ---- risk ----
    vix = items["vix"]; move = items["move"]; fg = items["fear_greed"]
    d["risk"]["vix"] = {"display": fmt_close(vix["close"]), "change_display": fmt_change(vix["change_pct"]),
                        "source": {"name": "Investing.com HK｜CBOE Volatility Index 歷史資料",
                                   "url": vix["source_url"], "data_date": "2026-12-09",
                                   "quote_type": "cash_index_close", "verification_status": "VERIFIED",
                                   "instrument_identity": "CBOE Volatility Index (VIX)",
                                   "source_page_fetched": True, "close_value": vix["close"],
                                   "daily_change_percent": vix["change_pct"],
                                   "history_close": fmt_close(vix["close"]),
                                   "history_change": fmt_change(vix["change_pct"]),
                                   "source_role": "PRIMARY",
                                   "read_method": "LIVE_BROWSER_DIRECT_HISTORICAL_PAGE"}}
    d["risk"]["move"] = {"display": fmt_close(move["close"]), "change_display": fmt_change(move["change_pct"]),
                         "source": {"name": "Investing.com｜ICE BofAML MOVE 歷史資料",
                                    "url": move["source_url"], "data_date": "2026-12-09",
                                    "quote_type": "displayed_close", "verification_status": "VERIFIED",
                                    "instrument_identity": "ICE BofAML MOVE (MOVE)",
                                    "source_page_fetched": True, "close_value": move["close"],
                                    "daily_change_percent": move["change_pct"],
                                    "history_close": fmt_close(move["close"]),
                                    "history_change": fmt_change(move["change_pct"]),
                                    "source_role": "PRIMARY",
                                    "read_method": "LIVE_BROWSER_DIRECT_HISTORICAL_PAGE"}}
    d["risk"]["fear_greed"] = {"display": "29", "change_display": "Fear", "value": 29,
                               "as_of": "2026-12-09",
                               "source": {"name": "CNN｜Fear & Greed Index 官方儀表板",
                                          "url": "https://edition.cnn.com/markets/fear-and-greed",
                                          "data_date": "2026-12-09",
                                          "quote_type": "cnn_official_dashboard",
                                          "verification_status": "VERIFIED",
                                          "instrument_identity": "CNN Fear & Greed Index",
                                          "source_page_fetched": True, "close_value": 29.0,
                                          "history_close": 29, "score_value": 29,
                                          "source_role": "PRIMARY",
                                          "note": "CNN official: 29/100 Fear; Last updated Dec 9 6:59:43 PM ET; Previous Close 30.",
                                          "read_method": "LIVE_BROWSER_DIRECT"}}

    # ---- fedwatch: probability_pct -> probability; 3 outcomes stay 3 (Builder renders pending) ----
    fw = market["fedwatch"]
    d["fedwatch"] = {"status": "VERIFIED",
                     "source_name": "Investing.com Fed Rate Monitor",
                     "source_url": "https://www.investing.com/central-banks/fed-rate-monitor",
                     "report_date": "2026-12-10", "trading_date": "2026-12-09",
                     "target_meeting": "2027-01-27",
                     "current_target_range": None,
                     "updated_at_tw": "Dec 09, 2026 09:55PM EST (Fed Rate Monitor page time; no TW timestamp on page)",
                     "probabilities": [{"outcome": p.get("outcome"),
                                        "rate_range": p["rate_range"].replace("%-", " - ").replace("%", "%"),
                                        "probability": p["probability_pct"]} for p in fw["probabilities"]],
                     "future_price": fw.get("future_price")}
    # normalise rate_range spacing: "4.00%-4.25%" -> "4.00 - 4.25%"
    for p in d["fedwatch"]["probabilities"]:
        p["rate_range"] = re.sub(r"(\d+\.\d+)%-(\d+\.\d+)%", r"\1 - \2%", p["rate_range"])
    log.append("FEDWATCH: 3 outcomes kept (Builder mother has 2 slots -> pending render, non-fatal); current_target_range stays null per WR 7a")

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
    d["key_levels"] = {}
    # Remaining known gap after Stage 4 fixes: energy/metals instrument URLs are
    # www.investing.com pages; Builder requires hk.investing.com links, and HK
    # re-reads need a live browser (Stage 4 item 7, still pending). Listed here
    # honestly so review_ready stays false until that re-read is done.
    remaining_gaps = []
    if not d["sentiment"]:
        remaining_gaps.append("sentiment")
    if len(d["market_comments"]["global_markets"]) != 3:
        remaining_gaps.append("market_comments")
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
    d["review_ready_blockers"] = [
        {"id": "stage2-energy-metals-hk-reread", "status": "BLOCKER",
         "detail": "WTI/Brent/Gold/Silver values were read on www.investing.com Historical Data pages; "
                   "Builder requires hk.investing.com instrument links and the HK pages must be re-read "
                   "in a live browser before the URLs can be changed (Stage 4 item 7, pending)."}]
    d["pending_items"] = [
        {"id": "builder-not-run", "status": "PENDING",
         "detail": "Builder has not produced a review HTML from MUSE data (see builder run log)."}]
    return d, log


if __name__ == "__main__":
    diagnostic = "--diagnostic" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    main_commit = args[0] if args else ""
    out = args[1] if len(args) > 1 else "/tmp/builder-work/stage5-muse-data.json"
    data, log = build(diagnostic=diagnostic)
    if main_commit:
        data["run_metadata"]["main_commit_sha"] = main_commit
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {out} diagnostic={diagnostic}")
    for line in log:
        print(" -", line)
