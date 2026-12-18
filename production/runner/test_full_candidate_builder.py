#!/usr/bin/env python3
"""Exercise the complete candidate Builder with clearly synthetic five-layer content and output-only paths."""
# 2026-11-26 candidate regression: validates the unapproved Builder SHA in isolation only.
from __future__ import annotations
import json
import re
import os
import subprocess
import sys
from pathlib import Path
from bs4 import BeautifulSoup, Comment

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "production" / "runner"
OUT = ROOT / "production" / "runs" / "candidate-validation"
FIXTURES = OUT / "fixtures"
FIXTURES.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(RUNNER))
import build_review_html as builder


def authoritative_calendar_fixture(report_date):
    previous_ref = os.environ.get("GITHUB_REF")
    os.environ["GITHUB_REF"] = "refs/heads/main"
    try:
        return builder.project_calendar_data(
            builder.load_authoritative_calendar(report_date)
        )["calendar"]
    finally:
        if previous_ref is None:
            os.environ.pop("GITHUB_REF", None)
        else:
            os.environ["GITHUB_REF"] = previous_ref


manifest = json.loads((ROOT / "production/config/mother-template-manifest.json").read_text(encoding="utf-8"))
domains = ["us_policy", "us_china", "geopolitics", "trade_sanctions", "major_economies", "energy_resources"]
layers = [
    ("political", "一、政治與地緣政治局勢"),
    ("policy_industry", "二、政策傳導與企業／產業鏈影響"),
    ("macro", "三、宏觀經濟傳導"),
    ("markets", "四、金融市場定價、情緒與風險"),
    ("strategy", "五、機構資金動向與投資策略"),
]
cases = [
    ("2026-11-23", "monday", "report-data-2026-11-23.json"),
    ("2026-11-20", "weekdays", "report-data-2026-11-20.json"),
]
outputs = []
# Candidate CI exercises the proposed Builder code with the production Main
# calendar-source execution context. The real checkout remains the candidate ref.
test_env = os.environ.copy()
test_env["GITHUB_REF"] = "refs/heads/main"
for report_date, template_key, source_name in cases:
    source = ROOT / "production" / "testdata" / source_name
    data = json.loads(source.read_text(encoding="utf-8"))
    # Regression: blank-first Stage 2 scaffolding must never leak into report copy.
    placeholder_note = "Stage 2 must populate this row from current-date evidence; no prior numeric value or screenshot record is carried forward."
    next(iter(data["global_markets"].values()))["source"]["note"] = placeholder_note
    next(iter(data["risk"].values()))["source"]["note"] = placeholder_note
    data["risk"]["fear_greed"]["source"]["note"] = placeholder_note
    data["risk"]["fear_greed"]["source"]["verification_status"] = "BACKUP_VERIFIED"
    data["risk"]["fear_greed"]["source"]["name"] = "FGScore | CNN Provider Index"
    # Synthetic cross-date candidate fixtures must not replay report-date-specific calendar overrides.
    # Those overrides are validated against their own W48 source IDs and are irrelevant to the Builder layout regression.
    data.pop("calendar_impact_overrides", None)
    # Regression: SOURCE_NO_DATA has null current_target_range, never a stale carry-forward.
    data["fedwatch"]["status"] = "SOURCE_NO_DATA"
    data["fedwatch"]["current_target_range"] = None
    data["fedwatch"]["target_meeting"] = None
    data["fedwatch"]["updated_at_tw"] = None
    data["fedwatch"]["probabilities"] = []
    data["review_ready_blockers"] = list(data.get("review_ready_blockers", [])) + ["CANDIDATE_TEST_ONLY_SYNTHETIC_ANALYSIS"]
    data["market_analysis"] = {
        key: {
            "paragraphs": [
                f"{title}｜合成 Builder 整合測試內容，僅用於驗證既有母版槽位、段落生成、來源連結與響應式排版，不代表真實市場評論。",
                f"{title}｜測試內容包含長中文文字、條件與風險敘述，驗證桌機與手機版換行，不得作為正式早報資料。",
            ],
            "sources": [{
                "label": "合成測試來源（非正式資料）",
                "url": f"https://example.com/candidate-test/{key}",
                "published_at": "2026-11-22T08:00:00+08:00",
                "checked_at": "2026-11-22T08:10:00+08:00",
                "status": "TEST_ONLY",
            }],
        }
        for key, title in layers
    }
    data["market_analysis_takeaways"] = [
        {"layer": key, "label": label, "takeaway": f"合成速讀句 {index + 1}：僅驗證 Builder 五句速讀槽位，不代表真實市場判斷。"}
        for index, ((key, _), label) in enumerate(zip(layers, ("政治", "政策", "宏觀", "市場", "策略")))
    ]
    data["political_scan"] = {
        "checked_at": "2026-11-22T08:10:00+08:00",
        "domains_checked": domains,
        "findings": [],
        "no_material_change_note": "合成測試：六領域掃描欄位完整；此文字不代表真實政治／地緣政治研究結論。",
    }
    fixture_path = FIXTURES / f"report-data-{report_date}-candidate.json"
    fixture_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    output_path = OUT / f"{report_date}-candidate.html"
    expected_sha = manifest["templates"][template_key]["blob_sha"]
    command = [
        sys.executable,
        str(RUNNER / "build_review_html.py"),
        "--data", str(fixture_path.relative_to(ROOT)),
        "--output", str(output_path.relative_to(ROOT)),
        "--expected-master-sha", expected_sha,
        "--candidate-test-output",
    ]
    print("RUN:", " ".join(command))
    subprocess.run(command, cwd=ROOT, env=test_env, check=True)
    if not output_path.exists():
        raise SystemExit(f"candidate Builder did not create {output_path}")
    soup = BeautifulSoup(output_path.read_text(encoding="utf-8"), "html.parser")
    rendered_html = output_path.read_text(encoding="utf-8")
    if placeholder_note in rendered_html:
        raise SystemExit(f"{template_key}: internal Stage 2 bootstrap note leaked into report HTML")
    if "官方 CNN 當日頁面未能取得可核實讀值，故採用已核准的 FGScore 備援來源。" not in rendered_html:
        raise SystemExit(f"{template_key}: approved Fear & Greed backup source explanation missing")
    article = soup.select_one("#market-analysis")
    if article is None:
        raise SystemExit(f"{template_key}: candidate Builder output missing #market-analysis")
    speed_read = article.select_one(".muse-speed")
    if speed_read is None or len(speed_read.select("li")) != 5:
        raise SystemExit(f"{template_key}: five authored Stage 4 quick-read lines did not render")
    if "合成速讀句 5" not in speed_read.get_text(" ", strip=True):
        raise SystemExit(f"{template_key}: fifth quick-read sentence is missing")
    required_builder_ids = (
        "tac-dated-title-fix", "tac-nav-position-fix", "tac-toolbar-unify",
        "tac-desktop-css", "tac-desktop-dark-css", "tac-desktop-theme-init",
        "tac-desktop-js", "tac-theme-toggle", "tac-unify-fix",
    )
    missing_builder_ids = [ident for ident in required_builder_ids if soup.find(id=ident) is None]
    if missing_builder_ids:
        raise SystemExit(f"{template_key}: unified MUSE Builder components missing: {missing_builder_ids}")
    if len(soup.select("span.r.pct-box")) < 40:
        raise SystemExit(f"{template_key}: change-percent outline boxes missing from market quote rows")
    if "MUSE_FED_AGENDA_LAYOUT_CSS" not in rendered_html:
        raise SystemExit(f"{template_key}: Fed official agenda responsive layout fix missing")
    if not any("早報首頁" in link.get_text(" ", strip=True) for link in soup.select("#tac-side-tools a.tac-side-link")):
        raise SystemExit(f"{template_key}: unified toolbar home link missing")
    if soup.select(".spark"):
        raise SystemExit(f"{template_key}: Builder must not invent sparklines when no intraday series was supplied")
    actual = [
        (node.get("data-analysis-layer"), node.find(["h2", "h3", "h4"], recursive=False).get_text(" ", strip=True))
        for node in article.select(":scope > .market-analysis-layer")
    ]
    expected = [(key, title) for key, title in layers]
    if actual != expected:
        raise SystemExit(f"{template_key}: candidate Builder output layer order mismatch: {actual}")
    for key, _ in layers:
        content = article.select_one(f'[data-analysis-content="{key}"]')
        if content is None or content.select("a, details.market-analysis-source-details, .source, .source-list, .market-analysis-sources") or "資料來源" in content.get_text(" ", strip=True):
            raise SystemExit(f"{template_key}: analysis layer {key} exposes forbidden visible source disclosure")
    summary = soup.select_one("#overview > section.grid.two > article.card.bluf")
    if summary is None or summary.select("a, details.source-details, details.market-analysis-source-details, .source, .source-list, .summary-source, .summary-sources, p.market-analysis-sources") or "資料來源" in summary.get_text(" ", strip=True):
        raise SystemExit(f"{template_key}: summary exposes forbidden visible source disclosure")
    provenance_comment = next(
        (str(x) for x in soup.find_all(string=lambda x: isinstance(x, Comment) and "TAC_BUILD_PROVENANCE" in str(x))),
        None,
    )
    if not provenance_comment:
        raise SystemExit(f"{template_key}: candidate Builder provenance comment missing")
    import re
    match = re.search(r"TAC_BUILD_PROVENANCE\s+(\{.*\})", provenance_comment, re.S)
    if not match:
        raise SystemExit(f"{template_key}: candidate Builder provenance JSON malformed")
    provenance = json.loads(match.group(1))
    if template_key == "weekdays":
        if provenance.get("calendar_previous_path") is not None or provenance.get("calendar_previous_blob_sha") is not None:
            raise SystemExit("weekday Builder provenance must not invent a previous-week calendar")
    elif not provenance.get("calendar_previous_path") or not provenance.get("calendar_previous_blob_sha"):
        raise SystemExit("Monday Builder provenance must retain the previous-week calendar evidence")
    if provenance.get("summary_source_receipt") != {"visible_sources": False}:
        raise SystemExit(f"{template_key}: summary source-removal receipt missing")
    analysis_receipt = provenance.get("market_analysis_slot_receipt", {})
    receipt_layers = {item.get("key"): item for item in analysis_receipt.get("layers", [])}
    for key, _ in layers:
        layer = receipt_layers.get(key)
        if not isinstance(layer, dict) or layer.get("source_count", 0) < 1 or not layer.get("sources"):
            raise SystemExit(f"{template_key}: internal source evidence missing for {key}")
    if "candidate-validation-only" not in output_path.read_text(encoding="utf-8"):
        # Provenance is JSON-escaped in the embedded HTML; still require the mode marker.
        raise SystemExit(f"{template_key}: output lacks candidate-validation-only provenance marker")
    rate_node = soup.select_one("#fed .fc-fomc-rate b")
    if rate_node is None or rate_node.get_text(" ", strip=True) != "待確認":
        raise SystemExit(f"{template_key}: SOURCE_NO_DATA null FedWatch target range must render 待確認 safely")
    if "CANDIDATE_TEST_ONLY_SYNTHETIC_ANALYSIS" not in output_path.read_text(encoding="utf-8"):
        raise SystemExit(f"{template_key}: synthetic-only blocker missing; candidate output could be mistaken for production")
    mother_path = ROOT / "production" / "templates" / (
        "monday-mother-template.html" if template_key == "monday" else "weekday-mother-template.html"
    )
    subprocess.run([
        sys.executable, str(RUNNER / "validate_mother_dom_contract.py"),
        "--mother", str(mother_path.relative_to(ROOT)),
        "--report", str(output_path.relative_to(ROOT)),
        "--template", template_key,
    ], cwd=ROOT, env=test_env, check=True)
    outputs.append(str(output_path.relative_to(ROOT)))


# Preserve normal Builder outputs before reusing their guarded date-candidate.html names.
for normal_date in ("2026-11-20", "2026-11-23"):
    normal_source = OUT / f"{normal_date}-candidate.html"
    normal_copy = FIXTURES / f"{normal_date}-normal-candidate.html"
    normal_copy.write_bytes(normal_source.read_bytes())
    outputs.append(str(normal_copy.relative_to(ROOT)))

# Explicit 06:45 Stage 4 absence fixture: exercise the real Builder and prove
# that the downgraded review remains market/calendar-only with no stale copy.
from stage4_absence import apply_stage4_absence_payload
absence_report_date = "2026-11-20"
absence_trading_date = "2026-11-19"
absence_run_id = "TAC-2026-11-20-ABSENCE-FIXTURE"
absence_context = {
    "run_id": absence_run_id,
    "report_date": absence_report_date,
    "trading_date": absence_trading_date,
}
absence_receipt = {
    "schema_version": "1.0",
    "status": "SKIPPED_DEADLINE",
    "error_code": "DELIVERY_DEADLINE_EXCEEDED_STAGE4_ABSENT",
    "absence_reason": "Stage 4 editorial handoff was not submitted by the 06:45 Asia/Taipei deadline.",
    "deadline": "06:45 Asia/Taipei",
    "declared_at_taipei": "2026-11-20T06:45:00+08:00",
    **absence_context,
}
absence_data = json.loads((ROOT / "production/testdata/report-data-2026-11-20.json").read_text(encoding="utf-8"))
absence_data["run_id"] = absence_run_id
absence_data["report_date"] = absence_report_date
absence_data["trading_date"] = absence_trading_date
apply_stage4_absence_payload(absence_data, absence_receipt, absence_context)
absence_calendar = authoritative_calendar_fixture(absence_report_date)
(OUT / f"calendar-{absence_report_date}.json").write_text(
    json.dumps(absence_calendar, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
# Mirror the Stage 5-only one-line title normalization; never pass the raw
# editorial separator title into the Builder's constrained H1 slot.
absence_data["summary_title"] = "本日分析缺席，僅行情與行事曆"
absence_data["earnings_health"] = {}
absence_data.pop("earnings_health_note", None)
# Synthetic-only sparkline input exercises both 4-child spark rows and 3-child
# no-spark rows in the desktop/mobile visual matrix; it is never production data.
absence_data["sparklines"] = {
    "energy": {
        "WTI 原油期貨": {
            "points": [80.0, 80.4, 80.1, 81.2],
            "prev_close": 79.8,
        }
    },
    "sectors": {
        "XLK": {
            "points": [100.0, 100.5, 101.0, 101.4],
            "prev_close": 99.8,
        }
    }
}
absence_data["review_ready_blockers"] = []
absence_fixture = FIXTURES / "report-data-2026-11-20-absence-candidate.json"
absence_json = json.dumps(absence_data, ensure_ascii=False, indent=2) + "\n"
absence_fixture.write_text(absence_json, encoding="utf-8")
if absence_fixture.is_symlink() or json.loads(absence_fixture.read_text(encoding="utf-8")) != absence_data:
    raise SystemExit("Stage 4 absence candidate fixture was not written as one exact JSON document")
absence_output = OUT / "2026-11-20-candidate.html"
absence_receipt_file = OUT / "2026-11-20-absence-receipt.json"
absence_receipt_file.write_text(json.dumps(absence_receipt, ensure_ascii=False, indent=2), encoding="utf-8")
absence_master_sha = manifest["templates"]["weekdays"]["blob_sha"]
subprocess.run([
    sys.executable,
    str(RUNNER / "build_review_html.py"),
    "--data", str(absence_fixture.resolve()),
    "--output", str(absence_output.relative_to(ROOT)),
    "--expected-master-sha", absence_master_sha,
    "--candidate-test-output",
], cwd=ROOT, env=test_env, check=True)
absence_html = absence_output.read_text(encoding="utf-8")
absence_soup = BeautifulSoup(absence_html, "html.parser")
absence_marker = absence_data["editorial_absence"]["display_text"]
if absence_soup.html.get("data-editorial-absence") != "ABSENT_DEADLINE":
    raise SystemExit("Stage 4 absence fixture: root absence-mode marker missing")
energy_rows = absence_soup.select("#tac-assets-panel-3 .energy-card .row")
energy_spark_rows = [row for row in energy_rows if row.find("span", class_="spark", recursive=False)]
if len(energy_rows) != 2 or len(energy_spark_rows) != 1:
    raise SystemExit("Stage 4 absence fixture: visual matrix must contain one sparkline row and one no-sparkline row")
sector_rows = absence_soup.select("#tac-assets-panel-0 .sector-row")
sector_spark_rows = [row for row in sector_rows if row.find("span", class_="spark", recursive=False)]
if len(sector_rows) != 11 or len(sector_spark_rows) != 1:
    raise SystemExit("Stage 4 absence fixture: sector matrix must contain 11 ETFs with one sparkline row")
banner = absence_soup.select_one(".top-warning .editorial-absence-banner")
if banner is None or absence_marker not in banner.get_text(" ", strip=True):
    raise SystemExit("Stage 4 absence fixture: prominent top warning missing exact marker")
if absence_data["editorial_absence"]["error_code"] not in banner.get_text(" ", strip=True):
    raise SystemExit("Stage 4 absence fixture: top warning missing error_code")
if absence_data["editorial_absence"]["reason"] not in banner.get_text(" ", strip=True):
    raise SystemExit("Stage 4 absence fixture: top warning missing exact absence reason")
summary_points = absence_data.get("summary_points") or []
summary_point_texts = [str(item.get("text") or "").strip() for item in summary_points]
if len(summary_point_texts) != 3 or any(not text or absence_marker not in text for text in summary_point_texts) or len(set(summary_point_texts)) != 3:
    raise SystemExit("Stage 4 absence fixture: summary must contain three distinct, explicit absence paragraphs")
for selector in ("#news-scan", "#sp500-earnings-health"):
    node = absence_soup.select_one(selector)
    if node is None or not node.has_attr("hidden"):
        raise SystemExit(f"Stage 4 absence fixture: non-market/calendar section not hidden: {selector}")
    if selector == "#sp500-earnings-health" and node.get("data-earnings-health-state") != "hidden-no-data":
        raise SystemExit("Stage 4 absence fixture: earnings-health mother slot was removed or hidden without the MUSE state marker")
if any(
    anchor.get("data-earnings-health-state") != "hidden-no-data"
    for anchor in absence_soup.select('a[href="#sp500-earnings-health"]')
):
    raise SystemExit("Stage 4 absence fixture: earnings-health navigation anchor remains visible")
earnings_calendar = absence_soup.select_one("#earnings")
if earnings_calendar is None or earnings_calendar.has_attr("hidden"):
    raise SystemExit("Stage 4 absence fixture: current earnings calendar must remain visible")
for selector in ("#global-markets", "#calendar", "#market-analysis"):
    node = absence_soup.select_one(selector)
    if node is None or node.has_attr("hidden"):
        raise SystemExit(f"Stage 4 absence fixture: market/calendar section missing or hidden: {selector}")
market_focus = absence_soup.select_one("#view .focus-panel.focus-market")
if market_focus is None or absence_marker not in market_focus.get_text(" ", strip=True):
    raise SystemExit("Stage 4 absence fixture: market-focus tab is missing the explicit absence marker")
if "市場反轉" in market_focus.get_text(" ", strip=True):
    raise SystemExit("Stage 4 absence fixture: market-focus tab retained stale analytical copy")
for key in ("political", "policy_industry", "macro", "markets", "strategy"):
    node = absence_soup.select_one(f'#market-analysis [data-analysis-layer="{key}"] [data-analysis-content="{key}"]')
    if node is None or absence_marker not in node.get_text(" ", strip=True):
        raise SystemExit(f"Stage 4 absence fixture: analysis layer {key} is blank or lacks absence marker")
    if node.select("a, .market-analysis-sources, .source"):
        raise SystemExit(f"Stage 4 absence fixture: analysis layer {key} contains stale source copy")
summary_card = absence_soup.select_one("#overview > section.grid.two > article.card.bluf")
if summary_card is None or absence_marker not in summary_card.get_text(" ", strip=True):
    raise SystemExit("Stage 4 absence fixture: summary card missing absence marker")
sentiment = absence_soup.select_one("#sentiment")
if sentiment is None or absence_marker not in sentiment.get_text(" ", strip=True):
    raise SystemExit("Stage 4 absence fixture: sentiment area missing absence marker")
core = absence_soup.select_one(".today-focus .focus-panel.focus-core .callout")
if core is None or absence_marker not in core.get_text(" ", strip=True):
    raise SystemExit("Stage 4 absence fixture: core observation does not retain absence marker")
core_labels = [node.get_text(" ", strip=True) for node in core.find_all("b", recursive=False)]
if core_labels != ["本日分析缺席："] + ["分析缺席："] * 4:
    raise SystemExit(f"Stage 4 absence fixture: weekday core slots were left stale or blank: {core_labels}")
absence_provenance_comment = next(
    (str(x) for x in absence_soup.find_all(string=lambda x: isinstance(x, Comment) and "TAC_BUILD_PROVENANCE" in str(x))),
    None,
)
if not absence_provenance_comment:
    raise SystemExit("Stage 4 absence fixture: Builder provenance missing")
absence_match = re.search(r"TAC_BUILD_PROVENANCE\s+(\{.*\})", absence_provenance_comment, re.S)
if not absence_match or json.loads(absence_match.group(1)).get("review_ready") is not True:
    raise SystemExit("Stage 4 absence fixture: valid downgraded candidate did not pass Builder readiness")
outputs.append(str(absence_output.relative_to(ROOT)))


# Monday counterpart: the previous-week earnings cards must also disappear,
# while the previous-week economic calendar remains visible.
monday_absence_report_date = "2026-11-23"
monday_absence_trading_date = "2026-11-20"
monday_absence_run_id = "TAC-2026-11-23-ABSENCE-FIXTURE"
monday_absence_context = {
    "run_id": monday_absence_run_id,
    "report_date": monday_absence_report_date,
    "trading_date": monday_absence_trading_date,
}
monday_absence_receipt = {
    "schema_version": "1.0",
    "status": "SKIPPED_DEADLINE",
    "error_code": "DELIVERY_DEADLINE_EXCEEDED_STAGE4_ABSENT",
    "absence_reason": "Stage 4 editorial handoff was not submitted by the 06:45 Asia/Taipei deadline.",
    "deadline": "06:45 Asia/Taipei",
    "declared_at_taipei": "2026-11-23T06:45:00+08:00",
    **monday_absence_context,
}
monday_absence_data = json.loads((ROOT / "production/testdata/report-data-2026-11-23.json").read_text(encoding="utf-8"))
# Absence mode must preserve a legitimately unavailable Stage 2 Fear & Greed
# observation as 待確認, with the marker hidden rather than fabricated.
monday_fg = monday_absence_data["risk"]["fear_greed"]
monday_fg["value"] = None
monday_fg["display"] = "待確認"
monday_fg["change_display"] = "待確認"
monday_fg["band"] = "待確認"
monday_fg_source = monday_fg["source"]
monday_fg_source["verification_status"] = "PENDING"
monday_fg_source["note"] = "本次未取得可核實的當日讀值，保留待確認狀態。"
for field in ("verified_at_tw", "source_score_value", "backup_source_score_value", "score_value"):
    monday_fg_source.pop(field, None)
monday_absence_data["run_id"] = monday_absence_run_id
monday_absence_data["report_date"] = monday_absence_report_date
monday_absence_data["trading_date"] = monday_absence_trading_date
# The fixture's review-only impact overrides must carry the matching event
# source URL; otherwise the Builder correctly rejects the projection.
monday_events = {event.get("id"): event for event in monday_absence_data.get("calendar", {}).get("events", [])}
for override in monday_absence_data.get("calendar_impact_overrides", []):
    event = monday_events.get(override.get("event_id"), {})
    override["source"] = event.get("source_url")
apply_stage4_absence_payload(monday_absence_data, monday_absence_receipt, monday_absence_context)
monday_absence_calendar = authoritative_calendar_fixture(monday_absence_report_date)
(OUT / f"calendar-{monday_absence_report_date}.json").write_text(
    json.dumps(monday_absence_calendar, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
monday_absence_data["summary_title"] = "本日分析缺席，僅行情與行事曆"
monday_absence_data["earnings_health"] = {}
monday_absence_data.pop("earnings_health_note", None)
monday_absence_data["sparklines"] = {
    "energy": {
        "WTI 原油期貨": {
            "points": [80.0, 80.4, 80.1, 81.2],
            "prev_close": 79.8,
        }
    },
    "sectors": {
        "XLK": {
            "points": [100.0, 100.5, 101.0, 101.4],
            "prev_close": 99.8,
        }
    }
}
monday_absence_data["review_ready_blockers"] = []
monday_absence_fixture = FIXTURES / "report-data-2026-11-23-absence-candidate.json"
monday_absence_fixture.write_text(json.dumps(monday_absence_data, ensure_ascii=False, indent=2), encoding="utf-8")
monday_absence_output = OUT / "2026-11-23-candidate.html"
monday_absence_receipt_file = OUT / "2026-11-23-absence-receipt.json"
monday_absence_receipt_file.write_text(json.dumps(monday_absence_receipt, ensure_ascii=False, indent=2), encoding="utf-8")
monday_absence_master_sha = manifest["templates"]["monday"]["blob_sha"]
subprocess.run([
    sys.executable,
    str(RUNNER / "build_review_html.py"),
    "--data", str(monday_absence_fixture.relative_to(ROOT)),
    "--output", str(monday_absence_output.relative_to(ROOT)),
    "--expected-master-sha", monday_absence_master_sha,
    "--candidate-test-output",
], cwd=ROOT, env=test_env, check=True)
monday_absence_html = monday_absence_output.read_text(encoding="utf-8")
monday_absence_soup = BeautifulSoup(monday_absence_html, "html.parser")
monday_absence_marker = monday_absence_data["editorial_absence"]["display_text"]
banner = monday_absence_soup.select_one(".top-warning .editorial-absence-banner")
if monday_absence_soup.html.get("data-editorial-absence") != "ABSENT_DEADLINE" or banner is None:
    raise SystemExit("Monday Stage 4 absence fixture: root mode or prominent warning missing")
monday_energy_rows = monday_absence_soup.select("#tac-assets-panel-3 .energy-card .row")
monday_energy_spark_rows = [row for row in monday_energy_rows if row.find("span", class_="spark", recursive=False)]
if len(monday_energy_rows) != 2 or len(monday_energy_spark_rows) != 1:
    raise SystemExit("Monday Stage 4 absence fixture: visual matrix must contain one sparkline row and one no-sparkline row")
monday_sector_rows = monday_absence_soup.select("#tac-assets-panel-0 .sector-row")
monday_sector_spark_rows = [row for row in monday_sector_rows if row.find("span", class_="spark", recursive=False)]
if len(monday_sector_rows) != 11 or len(monday_sector_spark_rows) != 1:
    raise SystemExit("Monday Stage 4 absence fixture: sector matrix must contain 11 ETFs with one sparkline row")
if (monday_absence_marker not in banner.get_text(" ", strip=True)
        or monday_absence_data["editorial_absence"]["error_code"] not in banner.get_text(" ", strip=True)
        or monday_absence_data["editorial_absence"]["reason"] not in banner.get_text(" ", strip=True)):
    raise SystemExit("Monday Stage 4 absence fixture: top warning missing exact marker/error_code")
for selector in ("#news-scan", "#sp500-earnings-health"):
    node = monday_absence_soup.select_one(selector)
    if node is None or not node.has_attr("hidden"):
        raise SystemExit(f"Monday Stage 4 absence fixture: non-market/calendar section not hidden: {selector}")
    if selector == "#sp500-earnings-health" and node.get("data-earnings-health-state") != "hidden-no-data":
        raise SystemExit("Monday Stage 4 absence fixture: earnings-health mother slot was removed or hidden without the MUSE state marker")
if any(
    anchor.get("data-earnings-health-state") != "hidden-no-data"
    for anchor in monday_absence_soup.select('a[href="#sp500-earnings-health"]')
):
    raise SystemExit("Monday Stage 4 absence fixture: earnings-health navigation anchor remains visible")
monday_earnings_calendar = monday_absence_soup.select_one("#earnings")
if monday_earnings_calendar is None or monday_earnings_calendar.has_attr("hidden"):
    raise SystemExit("Monday Stage 4 absence fixture: current earnings calendar must remain visible")
monday_previous_earnings = monday_absence_soup.select_one("#last-week-earnings")
if monday_previous_earnings is None or monday_previous_earnings.has_attr("hidden"):
    raise SystemExit("Monday Stage 4 absence fixture: previous-week earnings calendar must remain visible")
for selector in ("#global-markets", "#calendar", "#last-week-calendar", "#market-analysis"):
    node = monday_absence_soup.select_one(selector)
    if node is None or node.has_attr("hidden"):
        raise SystemExit(f"Monday Stage 4 absence fixture: market/calendar section missing or hidden: {selector}")
for key in ("political", "policy_industry", "macro", "markets", "strategy"):
    node = monday_absence_soup.select_one(f'#market-analysis [data-analysis-layer="{key}"] [data-analysis-content="{key}"]')
    if node is None or monday_absence_marker not in node.get_text(" ", strip=True):
        raise SystemExit(f"Monday Stage 4 absence fixture: analysis layer {key} is blank or lacks absence marker")
monday_summary = monday_absence_soup.select_one("#overview > section.grid.two > article.card.bluf")
if monday_summary is None or monday_absence_marker not in monday_summary.get_text(" ", strip=True):
    raise SystemExit("Monday Stage 4 absence fixture: summary card missing absence marker")
monday_sentiment = monday_absence_soup.select_one("#sentiment")
if monday_sentiment is None or monday_absence_marker not in monday_sentiment.get_text(" ", strip=True):
    raise SystemExit("Monday Stage 4 absence fixture: sentiment area missing absence marker")
monday_core = monday_absence_soup.select_one(".today-focus .focus-panel.focus-core .callout")
if monday_core is None or monday_absence_marker not in monday_core.get_text(" ", strip=True) or "交付說明" not in monday_core.get_text(" ", strip=True):
    raise SystemExit("Monday Stage 4 absence fixture: core disclosure missing the absence marker or delivery-scope marker")
monday_provenance_comment = next(
    (str(x) for x in monday_absence_soup.find_all(string=lambda x: isinstance(x, Comment) and "TAC_BUILD_PROVENANCE" in str(x))),
    None,
)
if not monday_provenance_comment:
    raise SystemExit("Monday Stage 4 absence fixture: Builder provenance missing")
monday_absence_match = re.search(r"TAC_BUILD_PROVENANCE\s+(\{.*\})", monday_provenance_comment, re.S)
if not monday_absence_match or json.loads(monday_absence_match.group(1)).get("review_ready") is not True:
    raise SystemExit("Monday Stage 4 absence fixture: valid downgraded candidate did not pass Builder readiness")
outputs.append(str(monday_absence_output.relative_to(ROOT)))

print(json.dumps({
    "status": "PASS",
    "mode": "candidate-validation-only",
    "production_preview_written": False,
    "review_ready": False,
    "outputs": outputs,
    "fixtures_are_synthetic": True,
}, ensure_ascii=False, indent=2))
