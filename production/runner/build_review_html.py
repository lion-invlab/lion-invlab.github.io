# [build-tac-report:2026-11-23] Rebuild Monday after retrospective prototype and list-slot repair.
#!/usr/bin/env python3
"""Main production candidate DOM builder; writes only to its run-scoped output directory."""
from __future__ import annotations
import argparse, copy, hashlib, json, re, sys, subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
from bs4 import BeautifulSoup, Comment, NavigableString
from calendar_source_guard import load_authoritative_calendar, project_calendar_data
from earnings_judgment import render_status, consensus_evidence_label, apply_judgment

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "production/config/mother-template-manifest.json"
QA_CONTRACT = ROOT / "production/contracts/MOTHER_TEMPLATE_QA.md"
ACTIVE_RULES = ROOT / "production/MASTER_WR.md"
CANDIDATE_RULES = ROOT / "production/reference/SIM-1.4_SOURCE_BASELINE.md"
STAGE2_BOOTSTRAP_NOTE = "Stage 2 must populate this row from current-date evidence; no prior numeric value or screenshot record is carried forward."
# Baseline-date / holiday rule (user, 2027-01-02, superseding the 2026-12-26
# quote-date suffix): the quote baseline date is the previous calendar
# session day (Monday edition: previous Friday; Tue-Fri: previous day),
# NOT the last trading day. An item whose market was closed on the baseline
# date shows only 休市 in the right-hand column: no last-close price, no
# change-% box, no sparkline. Input convention: display="休市",
# change_display="" (sectors: value "休市"; sentiment display="休市").
# The section meta states the baseline date and, when it differs from the
# last trading day, 休市 with the most recent close date, so narrative text
# may still cite that close with its date. Applies to ALL 44 items.
# Deep-analysis card length (user, 2026-12-29): every 事件/推論/應對 card in
# 市場深度解析 carries about three lines on the phone layout (roughly 50-70
# Chinese characters, 2-3 sentences: what happened, why it matters, what would
# confirm or invalidate it), never a single short sentence. The 五句速讀 strip
# stays one sentence per point. Input producers must follow this when composing
# market_analysis_structured items; validate_market_analysis_layout warns on
# cards under 40 characters so a one-line card is caught before delivery.

def sha_blob(text: str) -> str:
    b=text.encode("utf-8")
    return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()

def resolve_allowed_output_path(report_iso: str, output_arg: str, candidate_test_output: bool = False) -> Path:
    """Constrain writes to an isolated candidate file or one run-scoped review.html."""
    requested = Path(output_arg)
    if not requested.is_absolute():
        requested = ROOT / requested
    if requested.is_symlink():
        raise SystemExit("output guard rejected symlink target")
    runs_lexical = ROOT / "production" / "runs"
    if runs_lexical.is_symlink() or runs_lexical.resolve() != runs_lexical.absolute():
        raise SystemExit("output guard rejected production/runs symlink escape")
    if candidate_test_output:
        test_lexical = runs_lexical / "candidate-validation"
        if test_lexical.is_symlink():
            raise SystemExit("candidate output guard rejected candidate-validation symlink")
        test_lexical.mkdir(parents=True, exist_ok=True)
        if test_lexical.resolve() != test_lexical.absolute():
            raise SystemExit("candidate output guard rejected candidate-validation path escape")
        requested_resolved = requested.resolve()
        if requested_resolved.parent != test_lexical or requested_resolved.name != f"{report_iso}-candidate.html":
            raise SystemExit("candidate output must be a direct dated child of production/runs/candidate-validation")
        return requested_resolved
    requested_resolved = requested.resolve()
    if requested_resolved.name != "review.html" or requested_resolved.parent.parent != runs_lexical:
        raise SystemExit("production output must be production/runs/<run_id>/review.html")
    run_dir = requested_resolved.parent
    if run_dir.is_symlink() or run_dir.resolve() != run_dir.absolute():
        raise SystemExit("production output guard rejected run-directory symlink escape")
    if not run_dir.name.startswith(f"TAC-{report_iso}-"):
        raise SystemExit("run directory must be prefixed with TAC-<report_date>-")
    return requested_resolved

def normalize_market_label(value):
    """Normalize insignificant whitespace while preserving the original label for display."""
    return re.sub(r"\s+", "", str(value or "")).casefold()


def populate_key_levels_preserving_dom(levels_box, level_items, disclosure):
    """Fill five existing key-level text slots without rebuilding the mother wrapper."""
    labels = levels_box.find_all("b", recursive=False)
    if len(labels) != 5:
        raise ValueError(f"approved key-level mother must retain five existing label slots; got {len(labels)}")
    if disclosure.parent is not levels_box:
        raise ValueError("key-level disclosure must remain a direct child of the approved .key wrapper")
    if len(level_items) == 5:
        for item, label_node in zip(level_items, labels):
            text_slot = label_node.next_sibling
            while text_slot is not None and getattr(text_slot, "name", None) != "br":
                if isinstance(text_slot, NavigableString) and str(text_slot).strip():
                    break
                text_slot = text_slot.next_sibling
            if not isinstance(text_slot, NavigableString):
                raise ValueError("key-level mother label is missing its original text slot")
            label_node.string = str(item["name"]) + "："
            text_slot.replace_with(
                f"第二支撐：{item['s2']}｜第一支撐：{item['s1']}｜中樞：{item['p']}｜"
                f"第一壓力：{item['r1']}｜第二壓力：{item['r2']}"
            )
    else:
        for label_node in labels:
            text_slot = label_node.next_sibling
            while text_slot is not None and getattr(text_slot, "name", None) != "br":
                if isinstance(text_slot, NavigableString) and str(text_slot).strip():
                    break
                text_slot = text_slot.next_sibling
            if not isinstance(text_slot, NavigableString):
                raise ValueError("key-level mother label is missing its original text slot")
            text_slot.replace_with("數值待核實；本次不提供支撐／中樞／壓力數值")
    return len(labels)


def populate_fedwatch_two_slots(fed, data):
    """Render any validated two-outcome FedWatch distribution in the approved two-card mother."""
    rows = fed.select(".fc-prob")
    bar = fed.select_one(".fc-split-bar")
    legend = fed.select_one(".fc-split-legend")
    segments = bar.select(":scope > span") if bar else []
    entries = legend.select(":scope > span") if legend else []
    if len(rows) != 2 or bar is None or legend is None or len(segments) != 2 or len(entries) != 2:
        raise ValueError("FedWatch mother template must retain exactly two cards, bar segments and legend entries")
    outcomes = data.get("fedwatch", {}).get("probabilities") or []

    def pending(message):
        for row in rows:
            set_text(unique(row, "strong", "probability"), "待核實")
            set_text(unique(row, ".fc-range", "range"), message)
            set_text(unique(row, ".fc-prob-label span:not(.fc-dot)", "label"), "機率待核實")
        bar.attrs["hidden"] = "hidden"
        bar.attrs.pop("aria-label", None)
        for entry in entries:
            if len(entry.contents) >= 3:
                entry.contents[1].replace_with("機率資料待核實 ")
                set_text(entry.contents[-1], "—")
        return message

    if not outcomes:
        return pending("未取得 05:25 前可用快照；完整分布：本次未取得可驗證機率資料，故不列示各利率區間比例。")
    if len(outcomes) != 2:
        detail = "；".join(
            f'{item.get("outcome", "unknown")} {item.get("rate_range", "區間待核實")} {float(item.get("probability", 0)):.1f}%'
            for item in outcomes
        )
        return pending("目前母版僅有兩個機率卡位；完整分布：" + detail)

    total = sum(float(item["probability"]) for item in outcomes)
    if abs(total - 100) > 0.2:
        raise ValueError(f"FedWatch distribution totals {total}")
    current_range = data.get("fedwatch", {}).get("current_target_range")
    if not current_range:
        return pending("現行聯邦基金目標區間缺失")

    label_map = {
        "hold": "維持不變",
        "維持利率": "維持不變",
        "維持利率不變": "維持不變",
        "維持不變": "維持不變",
        "hike": "升息",
        "升息": "升息",
        "cut": "降息",
        "降息": "降息",
        "升息25個基點": "升息25個基點",
        "升息50個基點": "升息50個基點",
        "降息25個基點": "降息25個基點",
        "降息50個基點": "降息50個基點",
    }

    def bounds(value):
        values = re.findall(r"\d+(?:\.\d+)?", str(value or ""))
        return (float(values[0]), float(values[1])) if len(values) >= 2 else None

    current_bounds = bounds(current_range)
    if current_bounds is None:
        return pending("現行目標區間格式無法解析")
    labels = []
    for item in outcomes:
        raw_outcome = str(item.get("outcome", "")).strip()
        label = label_map.get(raw_outcome)
        rate_range = str(item.get("rate_range", "")).strip()
        probability = float(item.get("probability", -1))
        rate_bounds = bounds(rate_range)
        if label is None or not rate_range or rate_bounds is None or not 0 <= probability <= 100:
            return pending("升降息情境、目標區間或機率欄位未完整核實")
        if label == "維持不變" and rate_range != current_range:
            raise ValueError("FedWatch hold outcome does not match the current target range")
        if label.startswith("升息") and rate_bounds[0] < current_bounds[1] - 0.001:
            raise ValueError(f"FedWatch hike range {rate_range} is below the current target range {current_range}")
        if label.startswith("降息") and rate_bounds[1] > current_bounds[0] + 0.001:
            raise ValueError(f"FedWatch cut range {rate_range} is above the current target range {current_range}")
        labels.append(label)

    # Multiple outcomes may share the same direction (for example, a 25 bp
    # hike and a 50 bp hike). The rate ranges are the discriminating identity;
    # only identical ranges are ambiguous and must remain pending.
    if len({str(item.get("rate_range") or "").strip() for item in outcomes}) != 2:
        return pending("兩個機率情境的利率區間重複，無法清楚區分")

    for row, item, label in zip(rows, outcomes, labels):
        probability = float(item["probability"])
        set_text(unique(row, "strong", "probability"), f"{probability:.1f}%")
        set_text(unique(row, ".fc-range", "range"), item["rate_range"])
        set_text(unique(row, ".fc-prob-label span:not(.fc-dot)", "label"), label)
    for segment, entry, label, item in zip(segments, entries, labels, outcomes):
        probability = float(item["probability"])
        segment["style"] = f"width:{probability:.1f}%"
        if len(entry.contents) < 3:
            raise ValueError("FedWatch legend entry lost its approved child structure")
        entry.contents[1].replace_with(label + " ")
        set_text(entry.contents[-1], f"{probability:.1f}%")
    bar.attrs.pop("hidden", None)
    bar["aria-label"] = "；".join(
        f'{label} {float(item["probability"]):.1f}%'
        for label, item in zip(labels, outcomes)
    )
    return None


# Layout fix (2026-12-12, user screenshot): the mother template's 94px date
# rail is narrower than the 「預定｜M/D 週 HH:MM」 label, so the nowrap date
# overlapped the event title (visible once the agenda finally had events).
# Widen the rail; stack date above title on narrow screens. Scoped to the
# Fed weekly agenda only; appended to the last <style> element.
MUSE_FED_AGENDA_LAYOUT_CSS = """
#fed .fc-fomc-weekly-event,
html body .fed-compact-preview .fed-live-panel.fed-live-fomc .fc-fomc .fc-fomc-weekly-event{grid-template-columns:176px minmax(0,1fr)!important}
@media(max-width:640px){
  #fed .fc-fomc-weekly-event,
  html body .fed-compact-preview .fed-live-panel.fed-live-fomc .fc-fomc .fc-fomc-weekly-event{grid-template-columns:minmax(0,1fr)!important;row-gap:3px!important}
  #fed .fc-fomc-weekly-event-date,
  html body .fed-compact-preview .fed-live-panel.fed-live-fomc .fc-fomc .fc-fomc-weekly-event-date{white-space:normal!important}
}
"""


def populate_fed_weekly_agenda(soup, data):
    """Fill only the pre-existing Fed agenda slots; never rebuild its outer DOM."""
    box = soup.select_one("#fed .fc-fomc-weekly-events")
    if box is None:
        raise ValueError("Approved mother template missing #fed .fc-fomc-weekly-events")
    title = box.select_one(".fc-fomc-weekly-events-title")
    listing = box.select_one(".fc-fomc-weekly-events-list")
    prototype = box.select_one(".fc-fomc-weekly-event-template")
    empty = box.select_one(".fc-fomc-weekly-events-empty")
    missing_slots = [name for name, node in (("title", title), ("list", listing), ("prototype", prototype), ("empty", empty)) if node is None]
    if missing_slots:
        raise ValueError("Fed weekly agenda template slots are incomplete: " + ", ".join(missing_slots))
    if title.get_text(" ", strip=True) != "本週聯準會官員行程":
        raise ValueError("Fed weekly agenda title slot changed unexpectedly")
    week_start = str(data.get("calendar", {}).get("week_start", ""))[:10]
    week_end = str(data.get("calendar", {}).get("week_end", ""))[:10]
    # Fed section must include FOMC minutes releases, not only officials'
    # agendas (user screenshot 2026-12-26: minutes in calendar but not rendered
    # because the name matched no speaker). Minutes/policy events render as
    # rows; the "no officials agenda" empty note stays unless an official
    # actually has a session.
    speaker_pattern = re.compile(
        r"Fed|Federal Reserve|FOMC|會議紀要|聯準會|Waller|Bowman|Goolsbee|Barkin|Logan|Schmid|Jefferson|Barr|Daly|Hammack|Williams",
        re.I,
    )
    officer_pattern = re.compile(
        r"Waller|Bowman|Goolsbee|Barkin|Logan|Schmid|Jefferson|Barr|Daly|Hammack|Williams|Powell|Cook|Kugler|Musalem|Collins|Harker|Bostic|Kashkari|Mester|George|Evans|Rosengren|Kaplan|Bullard|Quarles|Clarida|Brainard",
        re.I,
    )
    records = [
        event for event in data.get("calendar", {}).get("events", [])
        if speaker_pattern.search(str(event.get("name", "")))
        and week_start <= str(event.get("date", ""))[:10] <= week_end
        and str(event.get("status", "upcoming")).lower() not in {"cancelled"}
    ]
    records.sort(key=lambda event: str(event.get("date", "")))
    # The list is a dedicated dynamic slot. Keep the list wrapper and fixed
    # prototype intact; remove only previously rendered event instances.
    for old in list(listing.select(":scope > .fc-fomc-weekly-event")):
        old.decompose()
    rendered_names = []
    for event in records:
        event_date = datetime.fromisoformat(str(event["date"]).replace("Z", "+00:00"))
        status = str(event.get("status", "upcoming")).lower()
        status_label = "已發表" if status in {"released", "published", "completed"} else "預定"
        date_label = f"{status_label}｜{event_date.month}/{event_date.day} {['一','二','三','四','五','六','日'][event_date.weekday()]} {event_date:%H:%M}"
        row = copy.deepcopy(prototype)
        row.attrs = {key: list(value) if isinstance(value, list) else value for key, value in prototype.attrs.items()}
        # Preserve all prototype-owned layout styles. The mother's 94px date
        # rail is too narrow for the date label; MUSE_FED_AGENDA_LAYOUT_CSS
        # (appended below) widens it and stacks items on narrow screens.
        row["class"] = [name for name in row.get("class", []) if name != "fc-fomc-weekly-event-template"]
        row["class"].append("fc-fomc-weekly-event")
        row.attrs.pop("hidden", None)
        row.attrs.pop("data-fed-event-template", None)
        date_slot = row.select_one(".fc-fomc-weekly-event-date")
        name_slot = row.select_one(".fc-fomc-weekly-event-name")
        impact_slot = row.select_one(".fc-fomc-weekly-event-impact")
        link_slot = row.select_one(".fc-fomc-weekly-event-source")
        if not all((date_slot, name_slot, impact_slot, link_slot)):
            raise ValueError("Fed weekly agenda event prototype slots are incomplete")
        date_slot.string = date_label
        name_slot.string = str(event.get("name", ""))
        impact_slot.string = str(event.get("impact", ""))
        source_url = str(event.get("source_url", ""))
        if source_url.startswith("https://"):
            link_slot["href"] = source_url
            link_slot.attrs.pop("hidden", None)
        else:
            link_slot.attrs["hidden"] = "hidden"
            link_slot.attrs.pop("href", None)
        listing.append(row)
        rendered_names.append(str(event.get("name", "")))
    if any(officer_pattern.search(str(e.get("name", ""))) for e in records):
        empty.attrs["hidden"] = "hidden"
    else:
        empty.attrs.pop("hidden", None)
    rendered_text = listing.get_text(" ", strip=True)
    missing = [name for name in rendered_names if name and name not in rendered_text]
    if missing:
        raise ValueError("Fed weekly agenda omitted verified events: " + "; ".join(missing))
    # Inject the agenda layout fix (see MUSE_FED_AGENDA_LAYOUT_CSS). Always
    # applied so populated and empty agendas render identically styled.
    styles = soup.find_all("style")
    if not styles:
        raise ValueError("Fed weekly agenda layout fix needs a <style> element to append to")
    if "MUSE_FED_AGENDA_LAYOUT_CSS" not in str(styles[-1]):
        styles[-1].append("\n/* MUSE_FED_AGENDA_LAYOUT_CSS */" + MUSE_FED_AGENDA_LAYOUT_CSS)
    return len(records)


# Intraday sparkline shapes (user-approved 2026-12-16 layout): optional input
# field "sparklines" = {group: {item_key: {"points": [...], "prev_close": n,
# "invert": bool}}}, keyed exactly like the quote groups (global_markets /
# sectors / bonds / fx / energy / metals). Shapes come from Yahoo Finance
# delayed intraday series; closing values remain Investing.com. Sentiment
# items (VIX / MOVE / fear-greed) never get a chart. Without the field no
# charts render; the change-% outline box (below) still always shows.
MUSE_SPARKLINE_CSS = """
.row.spark-row{display:grid!important;grid-template-columns:minmax(130px,42%) 90px 1fr!important;grid-template-areas:"n s p" "n s c"!important;align-items:center;column-gap:18px!important}
.row.spark-row>*:nth-child(1){grid-area:n}
.row.spark-row>*:nth-child(2){grid-area:s;justify-self:start}
.row.spark-row>*:nth-child(3){grid-area:p;text-align:right}
.row.spark-row>*:nth-child(4){grid-area:c;text-align:right}
.sector-row.spark-sector{display:grid!important;grid-template-columns:auto minmax(110px,38%) 90px 1fr!important;align-items:center;column-gap:18px!important}
.sector-row.spark-sector>*:last-child{justify-self:end}
.spark{display:flex;align-items:center}
@media(max-width:700px){
  .row.spark-row{grid-template-columns:minmax(118px,40%) 60px 1fr!important;column-gap:14px!important}
  .sector-row.spark-sector{grid-template-columns:auto minmax(100px,36%) 60px 1fr!important;column-gap:14px!important}
  .spark svg{width:60px;height:24px}
}
@media(min-width:1024px){
  body .row.spark-row{grid-template-columns:minmax(0,270px) minmax(0,320px) minmax(88px,180px)!important;column-gap:26px!important;max-width:980px;margin:0 auto;padding:12px 18px!important;border-radius:12px}
  body .row.spark-row:hover{background:#faf7f5}
  body .row.spark-row .spark{min-width:0;overflow:hidden}
  body .row.spark-row .spark svg{width:320px!important;max-width:100%!important;height:46px!important}
  body .sector-row.spark-sector{grid-template-columns:auto minmax(0,250px) minmax(0,320px) 96px!important;column-gap:26px!important;max-width:980px;margin:0 auto;padding:12px 18px!important;border-radius:12px}
  body .sector-row.spark-sector:hover{background:#faf7f5}
  body .sector-row.spark-sector .spark{min-width:0;overflow:hidden}
  body .sector-row.spark-sector .spark svg{width:320px!important;max-width:100%!important;height:46px!important}
}
"""

# 2026-12-17 owner decision: no sparkline footnote is rendered on the page.


def _sparkline_svg(soup, entry, up):
    points = [float(p) for p in entry.get("points", [])]
    prev = entry.get("prev_close")
    if len(points) < 2 or prev is None:
        return None
    prev = float(prev)
    if entry.get("invert"):
        points = [-p for p in points]
        prev = -prev
    if len(points) > 90:
        step = len(points) // 90 + 1
        points = points[::step]
    width, height = 90, 28
    low = min(min(points), prev)
    high = max(max(points), prev)
    span = (high - low) or 1
    x = lambda i: 2 + i * (width - 4) / (len(points) - 1)
    y = lambda v: 3 + (high - v) / span * (height - 6)
    line = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(points))
    color = "#d32f2f" if up else "#1a8f4a"
    span_node = soup.new_tag("span")
    span_node["class"] = ["spark"]
    svg = soup.new_tag("svg", width=str(width), height=str(height),
                       viewBox=f"0 0 {width} {height}")
    svg["preserveAspectRatio"] = "none"
    svg["aria-hidden"] = "true"
    baseline = soup.new_tag("line", x1="0", x2=str(width),
                            y1=f"{y(prev):.1f}", y2=f"{y(prev):.1f}",
                            stroke="#bbb")
    baseline["stroke-dasharray"] = "3 3"
    polyline = soup.new_tag("polyline", points=line, fill="none",
                            stroke=color)
    polyline["stroke-width"] = "1.6"
    svg.append(baseline)
    svg.append(polyline)
    span_node.append(svg)
    return span_node


def _row_is_up(row):
    change = row.select("span.r")
    node = change[-1] if change else None
    classes = node.get("class", []) if node else []
    if "up" in classes:
        return True
    if "down" in classes:
        return False
    text = node.get_text(strip=True) if node else ""
    return not text.startswith(("-", "−", "－"))


# Change-% outline box (user-approved 2026-12-16, decoupled from sparklines
# the same day): the 41 quote rows always show the box, whether or not an
# intraday shape was fetched. Sentiment items never get a box. This CSS is
# injected before MUSE_SPARKLINE_CSS so sparkline rows override the column
# layout while keeping the box on the change span itself.
MUSE_PCT_BOX_CSS = """
.row.pct-box-row{display:grid!important;grid-template-columns:minmax(130px,42%) 1fr!important;grid-template-areas:"n p" "n c"!important;align-items:center;column-gap:18px!important}
.row.pct-box-row>*:nth-child(1){grid-area:n}
.row.pct-box-row>*:nth-child(2){grid-area:p;text-align:right}
.row.pct-box-row>*:nth-child(3){grid-area:c;text-align:right}
.sector-row.pct-box-sector{display:grid!important;grid-template-columns:auto minmax(110px,38%) 1fr!important;align-items:center;column-gap:18px!important}
.sector-row.pct-box-sector>*:last-child{justify-self:end}
.row>span.r.pct-box,.sector-row>span.r.pct-box{justify-self:end;width:fit-content;max-width:fit-content;margin-left:auto;border:1.5px solid currentColor;border-radius:8px;padding:2px 8px;margin-top:3px;font-weight:600}
.row>span.r.pct-box{font-size:0.82em}
.sector-row>span.r.pct-box{font-size:1em}
@media(max-width:700px){
  .row.pct-box-row{grid-template-columns:minmax(118px,40%) 1fr!important;column-gap:14px!important}
  .sector-row.pct-box-sector{grid-template-columns:auto minmax(100px,36%) 1fr!important;column-gap:14px!important}
}
"""

PCT_BOX_CONTAINERS = ("#global-markets", "#bonds", "#fx",
                      "#tac-assets-panel-3", "#tac-assets-panel-4",
                      "#asia", "#tac-region-panel-2")  # Monday legacy region panels (duplicate rows)


def apply_pct_boxes(soup):
    """Always outline the change-% on the 41 quote rows (not sentiment)."""
    boxed = 0
    closed_skipped = 0
    for selector in PCT_BOX_CONTAINERS:
        container = soup.select_one(selector)
        if container is None:
            if selector in ("#asia", "#tac-region-panel-2"):
                continue  # weekday mother has no legacy region panels
            raise ValueError(f"pct-box container missing: {selector}")
        for row in container.select(".row"):
            changes = row.select("span.r")
            if len(changes) < 2:
                continue
            if changes[0].get_text(strip=True) == "休市":
                closed_skipped += 1
                continue  # baseline-date closure: no price, no pct box
            row["class"] = list(row.get("class", [])) + ["pct-box-row"]
            changes[-1]["class"] = list(changes[-1].get("class", [])) + ["pct-box"]
            boxed += 1
    panel = soup.select_one("#tac-assets-panel-0")
    if panel is None:
        raise ValueError("pct-box sector panel missing")
    for row in panel.select(".sector-row"):
        changes = row.select("span.r")
        if not changes:
            continue
        if changes[-1].get_text(strip=True) == "休市":
            closed_skipped += 1
            continue  # baseline-date closure: no pct box
        row["class"] = list(row.get("class", [])) + ["pct-box-sector"]
        changes[-1]["class"] = list(changes[-1].get("class", [])) + ["pct-box"]
        boxed += 1
    if boxed == 0 and closed_skipped == 0:
        raise ValueError("pct-box found no quote rows")
    styles = soup.find_all("style")
    if not styles:
        raise ValueError("pct-box layout needs a <style> element to append to")
    if "MUSE_PCT_BOX_CSS" not in str(styles[-1]):
        styles[-1].append("\n/* MUSE_PCT_BOX_CSS */" + MUSE_PCT_BOX_CSS)
    return boxed


def apply_sparklines(soup, data):
    """Inject optional intraday sparkline shapes next to quote rows.

    Runs after every value/link gate, so it cannot disturb verified quotes.
    Returns the number of charts rendered; 0 when no sparklines supplied.
    """
    sparklines = data.get("sparklines")
    if not sparklines:
        return 0
    if not isinstance(sparklines, dict):
        raise ValueError("sparklines must be an object keyed by quote group")
    containers = {
        "global_markets": "#global-markets",
        "bonds": "#bonds",
        "fx": "#fx",
        "energy": "#tac-assets-panel-3",
        "metals": "#tac-assets-panel-4",
    }
    rendered = 0
    for group, entries in sparklines.items():
        if group.startswith("_"):
            continue
        if group == "sectors":
            panel = soup.select_one("#tac-assets-panel-0")
            if panel is None:
                raise ValueError("sparkline sector panel missing")
            for ticker, entry in entries.items():
                if str(data.get("sectors", {}).get(ticker, "")).strip() == "休市":
                    continue  # baseline-date closure: no sparkline
                rows = [r for r in panel.select(".sector-row")
                        if re.search(rf"\b{re.escape(ticker)}\b",
                                     r.get_text(" ", strip=True))]
                if len(rows) != 1:
                    raise ValueError(f"sparkline sector row {ticker!r} count={len(rows)}")
                node = _sparkline_svg(soup, entry, _row_is_up(rows[0]))
                if node is None:
                    continue
                rows[0]["class"] = list(rows[0].get("class", [])) + ["spark-sector"]
                rows[0].select_one("span.r").insert_before(node)
                rendered += 1
            continue
        if group not in containers:
            raise ValueError(f"unknown sparkline group {group!r}")
        container = soup.select_one(containers[group])
        if container is None:
            raise ValueError(f"sparkline container missing: {group}")
        for label, entry in entries.items():
            if str((data.get(group, {}).get(label, {}) or {}).get("display", "")).strip() == "休市":
                continue  # baseline-date closure: no sparkline
            # Visible label may be the display_name (contract code moved to
            # the source disclosure), e.g. 黃金期貨 GC renders as 黃金期貨.
            record = data.get(group, {}).get(label, {})
            candidates = [label, record.get("display_name")]
            rows = []
            for candidate in candidates:
                if not candidate:
                    continue
                normalized = "".join(str(candidate).split())
                rows = [r for r in container.select(".row")
                        if normalized in "".join(r.get_text(" ", strip=True).split())]
                if rows:
                    break
            if len(rows) != 1:
                raise ValueError(f"sparkline row {group}/{label!r} count={len(rows)}")
            node = _sparkline_svg(soup, entry, _row_is_up(rows[0]))
            if node is None:
                continue
            rows[0]["class"] = list(rows[0].get("class", [])) + ["spark-row"]
            rows[0].select_one("span.r").insert_before(node)
            rendered += 1
            if group == "global_markets":
                # Monday mother duplicates 9 Asia/Europe rows in legacy
                # #asia / #tac-region-panel-2 panels; give them the same
                # shape so no visible quote row lacks a sparkline.
                for legacy_sel in ("#asia", "#tac-region-panel-2"):
                    legacy = soup.select_one(legacy_sel)
                    if legacy is None:
                        continue
                    for cand in candidates:
                        if not cand:
                            continue
                        normalized = "".join(str(cand).split())
                        dup = [r for r in legacy.select(".row")
                               if normalized in "".join(r.get_text(" ", strip=True).split())]
                        if dup:
                            dnode = _sparkline_svg(soup, entry, _row_is_up(dup[0]))
                            if dnode is not None:
                                dup[0]["class"] = list(dup[0].get("class", [])) + ["spark-row"]
                                dup[0].select_one("span.r").insert_before(dnode)
                            break
    if rendered == 0 and not all(
        str((data.get(g, {}).get(k, {}) or {}).get("display", "")).strip() == "休市"
        if g != "sectors" else str(data.get("sectors", {}).get(k, "")).strip() == "休市"
        for g, ents in sparklines.items() if not g.startswith("_") for k in ents):
        raise ValueError("sparklines supplied but no chart rendered; check item keys")
    styles = soup.find_all("style")
    if not styles:
        raise ValueError("sparkline layout needs a <style> element to append to")
    if "MUSE_SPARKLINE_CSS" not in str(styles[-1]):
        styles[-1].append("\n/* MUSE_SPARKLINE_CSS */" + MUSE_SPARKLINE_CSS)
    return rendered


MUSE_DATED_TITLE_CSS = """
<style id="tac-dated-title-fix">
/* 帶日期區塊標題修正（2026-12-17）：日期縮小且不換行，
   避免「今日觀察重點｜2026/12/17（四）」星期掉到下一行。 */
.title .tac-title-date{font-size:.76em;white-space:nowrap}
.today-focus-title{white-space:nowrap}
</style>
"""


def apply_dated_title_fix(soup):
    """Shrink dates inside section titles so the title stays on one line.

    Owner decision 2026-12-17: in 今日觀察重點｜2026/12/17（四） the weekday
    wrapped to a second line on phones because the date rendered at full
    title size. Wrap any full date (with optional weekday) that sits
    directly in a .title heading in .tac-title-date (0.76em, nowrap).
    Dates already inside <small> (calendar / earnings-health titles) are
    already small and nowrap, so they are left untouched.
    """
    if soup.find(id="tac-dated-title-fix") is not None:
        return 0
    date_pattern = re.compile(
        r"20\d{2}[/-]\d{2}[/-]\d{2}(?:（[一二三四五六日]）)?"
    )
    wrapped = 0
    for title in soup.select(".title"):
        text_nodes = [
            node for node in title.find_all(string=True)
            if not any(parent.name == "small" for parent in node.parents
                       if parent is not title)
            and date_pattern.search(str(node))
        ]
        for node in text_nodes:
            parts = date_pattern.split(str(node))
            dates = date_pattern.findall(str(node))
            replacement = []
            for index, part in enumerate(parts):
                if part:
                    replacement.append(NavigableString(part))
                if index < len(dates):
                    span = soup.new_tag("span")
                    span["class"] = ["tac-title-date"]
                    span.string = dates[index]
                    replacement.append(span)
                    wrapped += 1
            node.replace_with(*replacement)
    if wrapped:
        body = soup.body
        if body is None:
            raise ValueError("dated title fix needs a <body> element")
        fragment = BeautifulSoup(MUSE_DATED_TITLE_CSS, "html.parser")
        for node in list(fragment.contents):
            body.append(node.extract())
    return wrapped


MUSE_NAV_POSITION_FIX = """
<style id="tac-nav-position-fix">
/* 置頂導覽定位修正（2026-12-17）：偏移依 .top 實際高度動態量測，
   取代母版 tac-anchor-offset-fix 的寫死值（桌機 0／手機 48px，
   漏算標題列，且未涵蓋 #overview 與 #sentiment）。 */
:root{--tac-header-h:92px}
/* 桌機置頂強化（2026-12-17）：.top 明確 sticky 覆寫，html/body 只用
   overflow-x:clip（hidden 會建立捲動容器使 sticky 失效）。 */
html,body{overflow-x:clip!important}
.top{position:sticky!important;top:0!important;z-index:1000!important}
main[id],main [id]{scroll-margin-top:calc(var(--tac-header-h) + 12px)!important}
</style>
<script id="tac-nav-position-fix-js">
(function(){
  var top=document.querySelector('.top');
  var links=Array.prototype.slice.call(document.querySelectorAll('.nav a[href^="#"]'));
  if(!top||!links.length)return;
  var targets=links.map(function(a){return document.getElementById(a.getAttribute('href').slice(1));}).filter(Boolean);
  var observer=null;
  function setActive(id){
    links.forEach(function(a){a.classList.toggle('active',a.getAttribute('href')==='#'+id);});
  }
  function measure(){
    var h=top.offsetHeight;
    document.documentElement.style.setProperty('--tac-header-h',h+'px');
    if(observer)observer.disconnect();
    if('IntersectionObserver' in window){
      observer=new IntersectionObserver(function(entries){
        if(window.scrollY<50){if(targets.length)setActive(targets[0].id);return;}
        entries.forEach(function(e){if(e.isIntersecting)setActive(e.target.id);});
      },{rootMargin:'-'+(h+12)+'px 0px -60% 0px',threshold:0});
      targets.forEach(function(t){observer.observe(t);});
    }
  }
  links.forEach(function(a){
    a.addEventListener('click',function(){setActive(a.getAttribute('href').slice(1));});
  });
  measure();
  var timer=null;
  window.addEventListener('resize',function(){clearTimeout(timer);timer=setTimeout(measure,120);});
  function jumpToHash(){
    if(!location.hash)return;
    var el=document.getElementById(location.hash.slice(1));
    if(el){measure();el.scrollIntoView();}
  }
  window.addEventListener('load',function(){measure();jumpToHash();});
  window.addEventListener('hashchange',jumpToHash);
})();
</script>
"""


# Consistency unification (owner-approved 2026-12-17): desktop top nav
# (incl. theme toggle) stays pinned, fund-countdown notice becomes a
# bottom-right corner card instead of a centre modal covering the
# dashboard, and the sidebar history date picker is prefilled with
# today like every other page. Desktop-only (>=1024px); mobile layout
# untouched. Static toolbar pages carry the matching navy sidebar.
MUSE_UNIFY_FIX = """
<style id="tac-unify-fix">
@media (min-width:1024px){
header.top{position:fixed!important;left:208px!important;right:0!important;top:0!important;z-index:1000!important}
body{padding-top:var(--tac-fixed-header-h,0px)!important}
#tac-side-tools .tac-side-link.active{background:#b8202f!important;border-color:#b8202f!important;color:#fff!important}
#tac-fund-notice{inset:auto!important;right:18px!important;bottom:18px!important;left:auto!important;top:auto!important;background:transparent!important;backdrop-filter:none!important;padding:0!important;display:block!important;z-index:100500}
#tac-fund-notice[hidden]{display:none!important}
#tac-fund-notice{right:14px!important;bottom:14px!important}
#tac-fund-notice .tfn-dialog{width:min(300px,calc(100vw - 28px))!important;max-height:44dvh!important;border-radius:12px!important;box-shadow:0 10px 32px rgba(11,31,58,.28)!important;overflow:auto!important}
/* Residual fix 2026-12-17: compact corner card, must not cover news text */
#tac-fund-notice .tfn-head{padding:9px 12px!important}
#tac-fund-notice .tfn-head h2{font-size:15px!important}
#tac-fund-notice .tfn-x{padding:2px 9px!important;font-size:16px!important}
#tac-fund-notice .tfn-body{padding:9px!important}
#tac-fund-notice .tfn-card{padding:9px 10px!important;border-radius:10px!important}
#tac-fund-notice .tfn-title{font-size:14px!important;margin-bottom:8px!important}
#tac-fund-notice .tfn-subtitle{font-size:12px!important;margin-bottom:6px!important}
#tac-fund-notice .tfn-list{gap:6px!important}
#tac-fund-notice .tfn-item{grid-template-columns:10px 52px minmax(0,1fr) auto!important;gap:6px!important;padding:6px 8px!important;border-radius:8px!important}
#tac-fund-notice .tfn-date{font-size:13px!important}
#tac-fund-notice .tfn-name{font-size:12px!important}
#tac-fund-notice .tfn-days{font-size:11px!important}
#tac-fund-notice .tfn-foot{padding:8px 12px!important}
#tac-fund-notice .tfn-ack{font-size:13px!important}
#tac-fund-notice .tfn-ack input{width:17px!important;height:17px!important}
}
@media print{header.top{position:static!important}body{padding-top:0!important}}
/* Toolbar buttons/scroll fix (owner report 2026-12-17 12:04): the navy
   sidebar unification changed text colour but not the original white
   .tac-side-link background (white buttons, unreadable), and the
   permanent sidebar had no vertical scroll so the history picker was
   clipped on short screens. Static toolbar pages carry the same rules. */
@media (min-width:1100px){
#tac-side-tools{height:100vh!important;height:100dvh!important;overflow-y:auto!important;overflow-x:hidden!important;scrollbar-width:thin}
#tac-side-tools>*{flex-shrink:0!important}
#tac-side-tools a.tac-side-link{background:transparent!important;color:#d7e0ec!important}
#tac-side-tools a.tac-side-link:hover{background:rgba(255,255,255,.08)!important;color:#fff!important}
#tac-side-tools a.tac-side-link.active{background:#b8202f!important;border-color:#b8202f!important;color:#fff!important}
#tac-side-tools .tac-history-mini{background:rgba(255,255,255,.06)!important}
#tac-side-tools .tac-history-mini button{background:rgba(255,255,255,.14)!important;color:#fff!important}
#tac-side-tools .tac-history-mini button.primary{background:#b8202f!important;color:#fff!important}
}
</style>
<script id="tac-unify-fix-js">
(function(){
  var mq=window.matchMedia('(min-width:1024px)');
  var header=document.querySelector('header.top');
  function measure(){
    if(!header||!mq.matches)return;
    if(window.scrollY>140&&document.documentElement.style.getPropertyValue('--tac-fixed-header-h'))return;
    var h=header.offsetHeight;
    document.documentElement.style.setProperty('--tac-fixed-header-h',h+'px');
    document.documentElement.style.setProperty('--tac-header-h',h+'px');
  }
  measure();
  window.addEventListener('load',measure);
  var t=null;
  window.addEventListener('resize',function(){clearTimeout(t);t=setTimeout(measure,120);});
  var dateInput=document.getElementById('tacHistoryDate');
  if(dateInput&&!dateInput.value){
    var n=new Date();
    dateInput.value=n.getFullYear()+'-'+String(n.getMonth()+1).padStart(2,'0')+'-'+String(n.getDate()).padStart(2,'0');
  }
  var notice=document.getElementById('tac-fund-notice');
  if(notice&&mq.matches){
    var key='tac-fund-notice-dismissed';
    var today=new Date().toDateString();
    var dismissed=false;
    try{dismissed=window.localStorage.getItem(key)===today;}catch(e){}
    document.addEventListener('DOMContentLoaded',function(){
      document.body.style.overflow='';
      if(dismissed)notice.hidden=true;
    });
    var remember=function(){try{window.localStorage.setItem(key,today);}catch(e){}};
    var closeBtn=document.getElementById('tfn-close');
    var ack=document.getElementById('tfn-ack');
    if(closeBtn)closeBtn.addEventListener('click',remember);
    if(ack)ack.addEventListener('change',function(){if(this.checked)remember();});
  }
})();
</script>
"""



# 2027 Q1 精選基金彈窗（使用者 2027-01-01 指示提前切換，原定 1/4）：
# 母版彈窗仍帶 Q4 資料，Builder 建置時換成 Q1 基準日（2026-12-29 查證，
# 官方 9 檔／其餘 4 檔依規則日期；正式呈現不標「推估」，使用者
# 2026-12-28 裁決）。彈窗 JS 自動取最近三個未到期基準日並倒數，日期
# 過了自動往後滾；「本宮知道了」勾選與 × 當日不再彈行為不變。
FUND_POPUP_Q1_DATA = [['2027-01-14', '安聯AI收益成長基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-01-14', '安聯AI人工智慧基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-01-27', 'PIMCO 多元收益債券基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-01-27', 'PIMCO 收益增長基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-01-27', '施羅德環球收息債券基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-01-28', '貝萊德全球智慧數據股票入息基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-01-28', '貝萊德世界金融基金 B10', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-01-28', '聯博國際醫療基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-01-28', '聯博美國成長股票基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-01-28', '摩根亞洲股票高息基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-01-29', '富達全球動能多元基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-01-29', '滙豐超核心多重資產基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-01-29', '滙豐全球基礎建設收益基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-02-12', '安聯AI收益成長基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-02-12', '安聯AI人工智慧基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-02-24', 'PIMCO 多元收益債券基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-02-24', 'PIMCO 收益增長基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-02-24', '施羅德環球收息債券基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-02-25', '貝萊德全球智慧數據股票入息基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-02-25', '貝萊德世界金融基金 B10', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-02-25', '聯博國際醫療基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-02-25', '聯博美國成長股票基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-02-25', '摩根亞洲股票高息基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-02-26', '富達全球動能多元基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-02-26', '滙豐超核心多重資產基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-02-26', '滙豐全球基礎建設收益基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-03-12', '安聯AI收益成長基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-03-12', '安聯AI人工智慧基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-03-24', 'PIMCO 多元收益債券基金（含 E 級季配）', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-03-24', 'PIMCO 收益增長基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-03-24', '施羅德環球收息債券基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-03-30', '貝萊德全球智慧數據股票入息基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-03-30', '貝萊德世界金融基金 B10', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-03-30', '聯博國際醫療基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-03-30', '聯博美國成長股票基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-03-30', '摩根亞洲股票高息基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-03-31', '富達全球動能多元基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-03-31', '滙豐超核心多重資產基金', '配息級別', '月配', '2027 Q1 精選基金'], ['2027-03-31', '滙豐全球基礎建設收益基金', '配息級別', '月配', '2027 Q1 精選基金']]

def apply_fund_popup_q1(soup):
    # Toolbar fund item Q4 -> Q1 (owner 2027-01-01 「工具欄要一起換」)
    aside = soup.select_one("#tac-side-tools")
    if aside is not None:
        for link in aside.select("a[href]"):
            if "精選基金" in link.get_text() and "fund-dividend.html" in link["href"]:
                link["href"] = link["href"].replace(
                    "fund-dividend.html", "fund-dividend-2027q1.html")
                for span in link.select("span"):
                    if "Q4 精選基金" in span.get_text():
                        span.string = span.get_text().replace(
                            "Q4 精選基金", "Q1 精選基金")
    notice = soup.find(id="tac-fund-notice")
    if notice is None:
        return False
    head = notice.select_one("#tfn-title")
    if head is not None:
        head.string = "2027 Q1 精選基金｜基準日倒數提醒"
    title = notice.select_one(".tfn-title")
    if title is not None:
        title.string = "2027 Q1 精選基金｜基準日即將來「息」"
    script = soup.find("script", id="tac-fund-popup-v7-js")
    if script is None or not script.string:
        raise ValueError("fund popup script missing for Q1 switch")
    new_js, n = re.subn(
        r"const data=\[.*?\];",
        "const data=" + json.dumps(FUND_POPUP_Q1_DATA, ensure_ascii=False,
                                    separators=(",", ":")) + ";",
        script.string, count=1, flags=re.S)
    if n != 1:
        raise ValueError("fund popup data array not found for Q1 switch")
    script.string = new_js
    return True

def apply_unify_consistency(soup):
    """Pin desktop top nav, corner-card fund notice, prefill history date."""
    # Toolbar links open in the same window (owner 2026-12-17): the
    # mother template opens 專題報導 in a new window; strip target from
    # every toolbar link so navigation stays in place.
    aside = soup.select_one("#tac-side-tools")
    if aside is not None:
        for link in aside.select("a[target]"):
            del link["target"]
            if link.has_attr("rel"):
                del link["rel"]
    if soup.find(id="tac-unify-fix") is not None:
        return False
    body = soup.body
    if body is None:
        raise ValueError("unify consistency fix needs a <body> element")
    fragment = BeautifulSoup(MUSE_UNIFY_FIX, "html.parser")
    for node in list(fragment.contents):
        body.append(node.extract())
    return True


def apply_toolbar_home_link(soup):
    """Add 早報首頁 as the first toolbar item (owner decision 2026-12-17).

    The mother template toolbar lists the tool pages but no way back to
    the report homepage; copies of the toolbar on other pages inherit
    the gap. Insert the home link right after the QUICK ACCESS caption
    (relative href: the review lives under preview/main/, the homepage
    and history copies are adjusted at publish time). Idempotent.
    """
    aside = soup.select_one("#tac-side-tools")
    if aside is None:
        return 0
    # Toolbar unification (owner 2026-12-17): current-page highlight uses
    # the canonical red active style shared by every page's toolbar, and
    # the history date picker must not ship the mother template's stale
    # hardcoded date (the page script defaults it to today when empty).
    if soup.find(id="tac-toolbar-unify") is None and soup.body is not None:
        style = soup.new_tag("style", id="tac-toolbar-unify")
        style.string = (".tac-side-link.active{background:#b8202f!important;"
                        "border-color:#b8202f!important;color:#fff!important}"
                        ".tac-side-link.active .tac-side-icon{"
                        "background:rgba(255,255,255,.22)!important}")
        soup.body.append(style)
    date_input = aside.select_one("#tacHistoryDate")
    if date_input is not None and date_input.has_attr("value"):
        del date_input["value"]
    for link in aside.select("a.tac-side-link"):
        if "早報首頁" in link.get_text():
            classes = link.get("class") or []
            if "active" not in classes:
                link["class"] = classes + ["active"]
                link["aria-current"] = "page"
            return 0
    caption = aside.select_one(".tac-side-caption")
    if caption is None:
        return 0
    anchor = soup.new_tag("a")
    anchor["class"] = ["tac-side-link", "active"]
    anchor["aria-current"] = "page"
    anchor["href"] = "../../index.html"
    icon = soup.new_tag("span")
    icon["class"] = ["tac-side-icon"]
    icon.string = "📰"
    label = soup.new_tag("span")
    label.string = "早報首頁"
    anchor.append(icon)
    anchor.append(label)
    caption.insert_after(anchor)
    return 1


def apply_nav_position_fix(soup):
    """Sticky-nav anchor offset + scrollspy (owner decision 2026-12-17).

    The mother template's tac-anchor-offset-fix hardcodes scroll-margin
    0 (desktop) / 48px (mobile), which misses the title row of the sticky
    .top header (real height ~92px desktop / ~110px mobile) and does not
    cover #overview (the <main> itself) or #sentiment (an <article>), so
    anchor jumps land with the section title hidden under the header.
    There is also no scrollspy: the nav highlight is hardcoded to 總結.
    This injects a dynamic measurement of .top into --tac-header-h, a
    scroll-margin covering main[id]/section/article anchors, and an
    IntersectionObserver scrollspy. Review and release pages differ in
    header height (review badge), so the height must be measured, never
    hardcoded.
    """
    if soup.find(id="tac-nav-position-fix") is not None:
        return False
    # #fed-watch alias (2026-12-17): the Fed section id is #fed, so external
    # #fed-watch links landed nowhere. Insert an alias anchor at its top.
    fed = soup.find(id="fed")
    if fed is not None and soup.find(id="fed-watch") is None:
        alias = soup.new_tag("span", id="fed-watch")
        fed.insert(0, alias)
    body = soup.body
    if body is None:
        raise ValueError("nav position fix needs a <body> element")
    fragment = BeautifulSoup(MUSE_NAV_POSITION_FIX, "html.parser")
    for node in list(fragment.contents):
        body.append(node.extract())
    return True



# Desktop professional layout + light/dark themes (owner-approved
# 2026-12-17: "兩版都做，加深淺切換鈕"). At >=1024px the page is
# restructured in the browser into a decision dashboard (summary +
# five-sentence read + watchlist | sentiment / FedWatch bar;
# key-level ladder card removed 2026-12-17 by owner decision), two-column market tables with breadth lines, an 11-sector
# heatmap, two-column news, deep-analysis TOC and three-column earnings
# cards, in Microsoft JhengHei-first typography. Two colour themes
# (light morning-report default, dark terminal) share the one layout;
# the toggle persists the reader choice in localStorage. Below 1024px
# nothing changes: the restructure is fully reversible on resize and
# the dark stylesheet is media-scoped to desktop widths. Every added
# component is derived from the rendered page data; missing data
# (FedWatch pending, no key levels, holiday closes) skips that
# component instead of inventing values.
MUSE_DESKTOP_CSS = r"""/* TAC desktop professional layout (owner-approved 2026-12-17) — >=1024px only, mobile untouched. Light theme variables; dark theme overrides in tac-desktop-dark-css. */
@media (min-width:1024px){
:root{--p-navy:#0b1f3a;--p-navy2:#132e52;--p-gold:#c9a227;--p-gold-d:#9a7b14;
--p-ink:#17202b;--p-mut:#5b6b7c;--p-line:#dde3ea;--p-bg:#edf0f4;
--p-up:#b03a2e;--p-down:#1a7f4b;--p-up-bg:#fbeeec;--p-down-bg:#e8f5ee;
--p-sans:"Microsoft JhengHei","微軟正黑體","PingFang TC","Noto Sans TC",sans-serif}
html{scroll-behavior:smooth}
body{background:var(--p-bg)!important;color:var(--p-ink)!important;font-family:var(--p-sans)!important}
body *{font-family:var(--p-sans)!important}
h1,h2{font-weight:800!important}
h3,h4{font-weight:700!important}
*{font-variant-numeric:tabular-nums}

/* sidebar integrated into navy system */
#tac-side-tools{background:var(--p-navy)!important;border-right:3px solid var(--p-gold)!important;color:#d7e0ec!important}
#tac-side-tools *{color:#d7e0ec!important;border-color:rgba(255,255,255,.14)!important}
#tac-side-tools a:hover,#tac-side-tools button:hover{background:rgba(255,255,255,.08)!important}

/* masthead */
header.top{background:linear-gradient(180deg,#0d2444,var(--p-navy))!important;color:#fff!important;
border-bottom:3px solid var(--p-gold)!important;box-shadow:0 2px 14px rgba(11,31,58,.25)!important;z-index:50!important}
.topin{max-width:1440px!important;margin:auto!important;padding:16px 32px 4px!important;
display:flex!important;align-items:flex-end!important;justify-content:space-between!important;gap:24px!important;
transition:all .25s ease;overflow:hidden}
.logo{font-family:var(--p-sans)!important;font-size:27px!important;font-weight:800!important;letter-spacing:.01em;color:#fff!important;white-space:nowrap}
.logo i{color:var(--p-gold)!important;font-style:normal!important}
.logo .report-date{font-size:16px!important;color:#b9c6d8!important;font-weight:400}
.status{font-size:12px!important;color:#9fb0c6!important;text-align:right!important;line-height:1.6!important}
.tacd-meta{display:flex;gap:8px;flex-wrap:wrap;padding:8px 32px 10px;max-width:1440px;margin:auto;transition:all .25s ease;overflow:hidden}
.tacd-meta span{font-size:11.5px;letter-spacing:.06em;color:#d7e0ec;border:1px solid rgba(255,255,255,.28);
border-radius:999px;padding:3px 11px;white-space:nowrap}
.tacd-meta span b{color:var(--p-gold);font-weight:600}
body.tacd-scrolled .topin,body.tacd-scrolled .tacd-meta{max-height:0!important;padding-top:0!important;padding-bottom:0!important;opacity:0}
nav.nav{max-width:1440px!important;margin:auto!important;padding:0 32px!important;gap:2px!important;
border-top:1px solid rgba(255,255,255,.14)!important;align-items:center!important;overflow:visible!important}
nav.nav a{color:#c8d4e4!important;font-size:13px!important;padding:10px 9px!important;border-bottom:2px solid transparent!important;
background:transparent!important;border-radius:0!important;text-decoration:none!important;white-space:nowrap}
nav.nav a:hover{color:#fff!important}
nav.nav a.active{color:#fff!important;border-bottom-color:var(--p-gold)!important;font-weight:700!important}
.tacd-ticker{margin-left:auto;font-size:12px;color:#9fb0c6;white-space:nowrap;padding-left:18px}
.tacd-ticker b{color:#e8eef6;font-weight:600}
.tacd-ticker .u{color:#ff9a8a}.tacd-ticker .d{color:#6fd598}
.tacd-ticker i{font-style:normal;color:rgba(255,255,255,.25);margin:0 8px}

/* layout */
main.wrap{max-width:1440px!important;margin:auto!important;padding:24px 32px 52px!important}
main.wrap>section,main.wrap>article{margin-bottom:22px!important}
.card{background:#fff!important;border:1px solid var(--p-line)!important;border-radius:6px!important;
box-shadow:0 1px 3px rgba(11,31,58,.05)!important;padding:22px 26px!important}
section[id],article[id]{scroll-margin-top:64px}
.tacd-eyebrow{font-size:11px!important;font-weight:700!important;letter-spacing:.22em!important;color:#a8841a!important;margin:0 0 4px;text-transform:uppercase}
h2,.tac-section-heading h2{font-family:var(--p-sans)!important;font-size:23px!important;font-weight:800!important;color:var(--p-navy)!important;
letter-spacing:.01em;margin:0 0 14px!important}
.title{font-size:12px!important;font-weight:700!important;letter-spacing:.18em!important;color:var(--p-gold-d)!important;margin-bottom:10px!important}

/* dashboard */
.tacd-dash{display:grid;grid-template-columns:minmax(0,2fr) minmax(350px,1fr);gap:20px;align-items:start;margin-bottom:22px}
.tacd-dash-l,.tacd-dash-r{display:flex;flex-direction:column;gap:20px;min-width:0}
.tacd-dash .card{margin:0!important}
article.bluf{border-top:4px solid var(--p-navy)!important}
article.bluf h1{font-family:var(--p-sans)!important;font-size:34px!important;font-weight:800!important;line-height:1.35!important;
color:var(--p-navy)!important;margin:2px 0 14px!important;letter-spacing:0}
article.bluf p{font-size:16px!important;line-height:1.9!important;color:#26313f!important;margin:0!important}
article.bluf p b{display:inline-block;background:#eef2f8;color:var(--p-navy);font-size:13px;
padding:1px 9px;border-radius:3px;margin-right:4px;letter-spacing:.08em}
.muse-speed{background:#fff!important;border:1px solid var(--p-line)!important;border-radius:6px;padding:20px 26px;
box-shadow:0 1px 3px rgba(11,31,58,.05)}
.muse-speed h3{font-family:var(--p-sans)!important;font-size:18px!important;font-weight:700!important;letter-spacing:.01em;color:var(--p-navy)!important;margin:0 0 8px!important}
.muse-speed ol{list-style:none!important;counter-reset:sp;margin:0!important;padding:0!important}
.muse-speed li{counter-increment:sp;position:relative;padding:9px 0 9px 40px!important;
border-bottom:1px solid #edf0f4;font-size:15px!important;line-height:1.65!important}
.muse-speed li:last-child{border-bottom:0}
.muse-speed li::before{content:counter(sp);position:absolute;left:0;top:9px;width:26px;height:26px;
border-radius:50%;background:var(--p-navy);color:var(--p-gold);font-size:13px;font-weight:700;
display:flex;align-items:center;justify-content:center}
.muse-speed li b{color:var(--p-navy)}
.muse-speed-note{font-size:12.5px!important;color:var(--p-mut)!important;margin:10px 0 0!important}
.tacd-watch p{font-size:14.5px;line-height:1.85;color:#26313f;margin:0}
.tacd-watch a{font-size:13px;color:var(--p-navy2);font-weight:600;text-decoration:none}
.tacd-watch a:hover{text-decoration:underline}

/* sentiment rail */
#sentiment{padding:20px 22px!important}
#sentiment .title{color:var(--p-gold-d)!important}
#sentiment .sent{display:grid!important;grid-template-columns:1fr 1fr!important;gap:14px 18px!important}
#sentiment .sbox{background:#f7f9fc!important;border:1px solid var(--p-line)!important;border-radius:6px!important;
padding:14px 16px!important;box-shadow:none!important}
#sentiment .sbox .label,#sentiment .fg6-title{font-size:13px!important;color:var(--p-mut)!important;letter-spacing:.05em}
#sentiment .sbox strong{font-size:30px!important;color:var(--p-navy)!important;line-height:1.2!important}
#sentiment .sbox .down{color:var(--p-down)!important;font-weight:700}
#sentiment .sbox .up{color:var(--p-up)!important;font-weight:700}
#sentiment .cnn-fg-preview{grid-column:1/-1}
#sentiment .sbox:last-child{grid-column:1/-1}
#sentiment a{color:var(--p-navy2)!important;text-decoration:none!important}
#sentiment a:hover{text-decoration:underline!important}

html body main.wrap #sentiment.card{background:#fff!important;background-image:none!important;color:var(--p-ink)!important;border:1px solid var(--p-line)!important}
html body main.wrap #sentiment.card .sent>.sbox,html body main.wrap #sentiment.card .sent>section.sbox{background:#f7f9fc!important;background-image:none!important;border:1px solid var(--p-line)!important;color:var(--p-ink)!important;box-shadow:none!important}
body #sentiment .sbox .label,body #sentiment .fg6-title,body #sentiment .fg6-labels{color:var(--p-mut)!important}
body #sentiment .sbox strong,body #sentiment .fg6-score-main{color:var(--p-navy)!important}
body #sentiment .fg6-outof{color:var(--p-mut)!important}
html body #sentiment .sent>.sbox:last-child{display:block!important;flex-direction:column!important}
body #sentiment .sbox:last-child>div{width:auto!important;max-width:none!important}
#tac-side-tools input{background:rgba(255,255,255,.12)!important;color:#fff!important;border:1px solid rgba(255,255,255,.25)!important}
/* fedwatch card */
.tacd-fed .tacd-fed-bar{display:flex;height:26px;border-radius:4px;overflow:hidden;margin:12px 0 8px}
.tacd-fed .tacd-fed-bar div{display:flex;align-items:center;justify-content:center;color:#fff;
font-size:13px;font-weight:700;white-space:nowrap;min-width:0;overflow:hidden;
padding:0 4px;box-sizing:border-box}
.tacd-fed .hike{background:var(--p-up)}.tacd-fed .hold{background:#7d8ea3}
.tacd-fed .tacd-fed-legend{display:flex;justify-content:space-between;flex-wrap:wrap;gap:2px 14px;font-size:12.5px;color:var(--p-mut)}
.tacd-fed .tacd-fed-note{font-size:12px;color:var(--p-mut);margin:10px 0 0;line-height:1.6}

/* market tables */
#global-markets,#industry-bonds-fx-commodities{background:transparent!important;border:0!important;box-shadow:none!important;padding:0!important}
#global-markets .tac-tab-nav,#industry-bonds-fx-commodities .tac-tab-nav{display:none!important}
#global-markets .tac-tab-panel,#industry-bonds-fx-commodities .tac-tab-panel{display:block!important}
.tacd-mkt-grid{display:grid;grid-template-columns:1fr 1fr;gap:20px;align-items:start}
.tacd-mkt-grid>.tac-tab-panel{min-width:0}
.tacd-mkt-grid article.card{padding:18px 22px 12px!important;margin:0!important}
.tacd-panel-title{font-family:var(--p-sans);font-size:18px;font-weight:700;letter-spacing:.01em;color:var(--p-navy);
display:flex;justify-content:space-between;align-items:baseline;margin-bottom:2px}
.tacd-panel-title small{font-family:var(--p-sans);font-size:11.5px;color:var(--p-mut);font-weight:400;letter-spacing:.04em}
.tacd-breadth{font-size:12.5px;color:var(--p-mut);padding:6px 0 2px}
.tacd-breadth .u{color:var(--p-up);font-weight:700}.tacd-breadth .d{color:var(--p-down);font-weight:700}
.tab-panel-meta{font-size:11.5px!important;color:#8a97a8!important;padding:0 0 8px!important;text-align:left!important}
.tacd-thead{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,118px) minmax(0,104px) 80px;padding-left:10px;padding-right:10px;gap:10px;
font-size:11px;letter-spacing:.14em;color:#8a97a8;padding:8px 10px 7px;
border-bottom:2px solid var(--p-navy);text-transform:uppercase}
.tacd-thead span:nth-child(3),.tacd-thead span:nth-child(4){text-align:right}
html body .tacd-mkt-grid .row,html body .tacd-mkt-grid .sector-row{display:grid!important;
grid-template-columns:minmax(0,1.25fr) minmax(0,118px) minmax(0,104px) 80px!important;grid-template-areas:none!important;grid-template-rows:auto!important;
gap:10px!important;align-items:center!important;padding:7px 10px!important;
border-bottom:1px solid #edf0f4!important;background:transparent!important;border-radius:0!important}
.row:hover,.sector-row:hover{background:#f4f7fb!important}
html body .tacd-mkt-grid .row>*,html body .tacd-mkt-grid .sector-row>*{grid-area:auto!important}
.row b,.sector-label b{font-size:14px!important;font-weight:600!important}
.row a,.sector-row a{color:var(--p-navy2)!important;text-decoration:none!important}
.row a:hover,.sector-row a:hover{text-decoration:underline!important}
html body .tacd-mkt-grid .row .spark,html body .tacd-mkt-grid .sector-row .spark{display:block!important;width:118px!important;max-width:118px!important;overflow:hidden!important}
html body .tacd-mkt-grid .row .spark svg,html body .tacd-mkt-grid .sector-row .spark svg{width:118px!important;max-width:118px!important;height:30px!important;display:block!important}
.row .r{font-size:15px!important;font-weight:600!important;color:var(--p-ink)!important;text-align:right!important}
.pct-box{display:inline-block!important;justify-self:end;text-align:center!important;min-width:72px;
padding:3px 0!important;border-radius:999px!important;border:0!important;font-size:13.5px!important;font-weight:700!important}
.pct-box.up{background:var(--p-up-bg)!important;color:var(--p-up)!important}
.pct-box.down{background:var(--p-down-bg)!important;color:var(--p-down)!important}
.sector-row .rank{display:none!important}
.sector-label small{display:block;font-size:11px;color:#8a97a8}
.sector-row{grid-template-columns:minmax(0,1.25fr) minmax(0,118px) minmax(0,104px) 80px!important}
.sector-row .r,.sector-row .pct-box-sector{grid-column:4}
details.sector-collapse>summary{display:none!important}
.sector-list{display:grid!important;grid-template-columns:minmax(0,1fr) minmax(0,1fr);column-gap:28px}

/* heatmap */
.tacd-heat{display:grid;grid-template-columns:repeat(6,1fr);gap:6px;margin:12px 0 16px}
.tacd-heat a{display:flex;flex-direction:column;justify-content:center;gap:1px;height:76px;
padding:10px 12px;border-radius:5px;text-decoration:none!important}
.tacd-heat .hn{font-size:13.5px;font-weight:700}
.tacd-heat .ht{font-size:10.5px;letter-spacing:.12em;opacity:.75}
.tacd-heat .hp{font-size:19px;font-weight:800;line-height:1.15}
.tacd-heat-note{font-size:11.5px;color:#8a97a8;margin:-8px 0 12px}

/* news */
#news-scan{background:transparent!important;border:0!important;box-shadow:none!important;padding:0!important}
#news-scan .tac-tab-nav{display:flex!important;gap:8px;margin-bottom:14px;overflow:visible!important}
#news-scan .tac-tab-nav label{font-size:13.5px;padding:7px 16px;border:1px solid var(--p-line);
border-radius:999px;background:#fff;color:var(--p-mut);cursor:pointer;transform:none!important}
#news-scan article.card{display:grid!important;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:0 36px;padding:8px 30px 18px!important}
#news-scan .newsitem{min-width:0;overflow-wrap:break-word}
#news-scan .tab-panel-meta{grid-column:1/-1;padding-top:14px!important}
.newsitem{padding:18px 0 14px!important;border-bottom:1px solid #edf0f4!important;background:transparent!important}
.newsitem.tacd-news-first{grid-column:1/-1}
.newsitem h3{font-family:var(--p-sans)!important;font-size:16.5px!important;font-weight:700!important;line-height:1.5!important;letter-spacing:.01em;
color:var(--p-navy)!important;margin:0 0 8px!important}
.newsitem.tacd-news-first h3{font-size:23px!important;font-weight:800!important}
.newsitem p{font-size:14px!important;line-height:1.8!important;color:#3a4656!important;margin:0 0 10px!important}
.newsitem.tacd-news-first p{font-size:15px!important;max-width:920px}
.newsmeta,.newsmeta a{font-size:12px!important;color:#8a97a8!important;text-decoration:none!important}
.newsmeta a:hover{text-decoration:underline!important}

/* deep analysis */
#market-analysis{padding:24px 30px!important}
.tacd-analysis-grid{display:grid;grid-template-columns:230px minmax(0,1fr);gap:38px;align-items:start}
.tacd-toc{position:sticky;top:70px;border-left:2px solid var(--p-line);padding-left:0}
.tacd-toc button{display:block;width:100%;text-align:left;background:none;border:0;cursor:pointer;
font-family:var(--p-sans);font-size:13.5px;line-height:1.55;color:var(--p-mut);
padding:9px 0 9px 16px;margin-left:-2px;border-left:2px solid transparent}
.tacd-toc button:hover{color:var(--p-navy)}
.tacd-toc button.on{color:var(--p-navy);font-weight:700;border-left-color:var(--p-gold)}
.tacd-analysis-body{max-width:820px}
details.muse-layer{border:0!important;border-bottom:1px solid var(--p-line)!important;border-radius:0!important;
background:transparent!important;padding:4px 0!important}
details.muse-layer summary{cursor:pointer;padding:14px 2px!important;list-style:none}
details.muse-layer summary::-webkit-details-marker{display:none}
.muse-t{font-family:var(--p-sans)!important;font-size:18.5px!important;font-weight:700!important;color:var(--p-navy)!important}
.muse-take{display:block;font-size:13.5px!important;color:var(--p-mut)!important;margin-top:3px}
.muse-body{max-width:720px;padding:2px 2px 18px!important}
.muse-body h4{font-size:12px!important;letter-spacing:.18em!important;color:var(--p-gold-d)!important;margin:16px 0 8px!important}
.muse-event{border-left:3px solid var(--p-gold)!important;background:#f7f9fc!important;
border-radius:0 5px 5px 0;padding:11px 16px!important;margin-bottom:9px!important}
.muse-event b{font-size:14.5px;color:var(--p-navy)}
.muse-event p{font-size:14px!important;line-height:1.8!important;color:#3a4656!important;margin:4px 0 0!important}

/* calendar / earnings / fed / view */
#calendar,#earnings,#fed,#view{padding:24px 30px!important}
#calendar .tac-tab-nav,#earnings .tac-tab-nav{display:flex!important;gap:8px;margin-bottom:14px}
#calendar .tac-tab-nav label,#earnings .tac-tab-nav label{font-size:13.5px;padding:7px 16px;
border:1px solid var(--p-line);border-radius:999px;background:#fff;color:var(--p-mut);cursor:pointer}
.econ-event{border-bottom:1px solid #edf0f4!important;padding:10px 8px!important;background:transparent!important}
.econ-event:hover{background:#f4f7fb!important}
.econ-name{font-size:14.5px!important;font-weight:600!important;color:var(--p-navy)!important}
.econ-date,.econ-time,.econ-country{font-size:12.5px!important;color:var(--p-mut)!important}
.earnings-results-grid{display:grid!important;grid-template-columns:repeat(3,1fr)!important;gap:16px!important}
.earnings-actual-card{background:#f7f9fc!important;border:1px solid var(--p-line)!important;border-radius:6px!important;padding:16px 18px!important}
.tacd-acc-grid{display:grid;grid-template-columns:1fr 1fr;gap:14px 20px}
.earnings-accordion{background:#fff!important;border:1px solid var(--p-line)!important;border-radius:6px!important}
.earnings-company-name{font-family:var(--p-sans)!important;font-weight:700!important;letter-spacing:.01em;color:var(--p-navy)!important}
#fed .fed-live-panel{background:#f7f9fc!important;border:1px solid var(--p-line)!important;border-radius:6px!important}
#view .focus-panel{font-size:15px;line-height:1.85}
footer.footer{background:var(--p-navy)!important;color:#9fb0c6!important;font-size:12px!important;
padding:20px 32px!important}
}
@media print{
header.top nav,#tac-side-tools,#tac-fund-notice,.tacd-toc{display:none!important}
body{background:#fff!important}
.card{box-shadow:none!important;border:0!important}
main.wrap{max-width:none!important}
}

@media (min-width:1024px){
html body .tacd-mkt-grid .sector-row{border:0!important;border-bottom:1px solid #edf0f4!important;margin:0!important;box-shadow:none!important;background:transparent!important;border-radius:0!important}
html body .tacd-mkt-grid .sector-list{gap:0 36px!important}
.tacd-ticker{font-size:11.5px}
}
@media (min-width:1024px){
html body main.wrap #sentiment.card .sent .sbox .label,
html body main.wrap #sentiment.card .sent .sbox .label-en,
html body main.wrap #sentiment.card .sent .sbox .label-zh,
html body main.wrap #sentiment.card .sent .fg6-title,
html body main.wrap #sentiment.card .sent .fg6-title a{color:var(--p-mut)!important}
html body main.wrap #sentiment.card .sent .fg6-score-main{color:var(--p-navy)!important}
html body main.wrap #sentiment.card .sent .sbox:last-child div{color:#26313f!important}
html body main.wrap #sentiment.card .sent .sbox .source,
html body main.wrap #sentiment.card .sent .sbox summary{color:var(--p-mut)!important}
#tac-side-tools .tac-history-mini{background:rgba(255,255,255,.06)!important;border:1px solid rgba(255,255,255,.16)!important}
#tac-side-tools .tac-history-mini input{background:#fff!important;color:#17202b!important}
}
@media (min-width:1024px) and (max-width:1649px){.tacd-ticker .tk3{display:none}}
@media (min-width:1024px){
}
@media (min-width:1024px){
html body main.wrap #calendar h2,html body main.wrap #earnings h2{color:var(--p-navy)!important}
.tacd-econ-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px 18px}
body .tacd-econ-grid .econ-event{margin:0!important;border:1px solid var(--p-line)!important;border-radius:6px!important;padding:14px 18px!important;background:#fbfcfe!important}
}
@media (min-width:1024px){
html body main.wrap #calendar .econ-event-list{display:grid!important;grid-template-columns:1fr 1fr;gap:12px 18px}
html body main.wrap #calendar .econ-event{margin:0!important}
html body main.wrap #calendar .card>.title,html body main.wrap #earnings .card>.title{
font-family:var(--p-sans)!important;font-size:23px!important;font-weight:800!important;letter-spacing:.01em!important;color:var(--p-navy)!important}
html body main.wrap #calendar .card>.title small,html body main.wrap #earnings .card>.title small{
font-family:var(--p-sans)!important;font-size:12px!important;color:var(--p-mut)!important;letter-spacing:.05em!important}
}
@media (min-width:1024px){
html body .tacd-mkt-grid .row .pct-box,html body .tacd-mkt-grid .sector-row .pct-box{grid-column:4!important;grid-row:1!important}
html body .tacd-mkt-grid .row .spark,html body .tacd-mkt-grid .sector-row .spark{grid-column:2!important;grid-row:1!important}
}
/* Sector rows carry no price column: three shrinkable tracks so the % box
   never overflows the right column (owner screenshot 2026-12-21). */
@media (min-width:1024px){
html body .tacd-mkt-grid .sector-list .sector-row{grid-template-columns:minmax(0,1.25fr) minmax(0,118px) 80px!important;min-width:0!important;max-width:none!important}
html body .tacd-mkt-grid .sector-list .sector-row>*{min-width:0!important}
html body .tacd-mkt-grid .sector-list .sector-row .sector-label{grid-column:1!important;grid-row:1!important;overflow:hidden}
html body .tacd-mkt-grid .sector-list .sector-row .spark{grid-column:2!important;width:auto!important;max-width:118px!important}
html body .tacd-mkt-grid .sector-list .sector-row .spark svg{width:100%!important;max-width:118px!important}
html body .tacd-mkt-grid .sector-list .sector-row .pct-box{grid-column:3!important;grid-row:1!important}
html body .tacd-mkt-grid .row,html body .tacd-mkt-grid .sector-row{min-width:0!important}
html body .tacd-mkt-grid .row>*{min-width:0!important}
}

@media (min-width:1024px){
/* theme toggle (desktop only) */
#tac-theme-toggle{display:inline-flex;align-items:center;gap:6px;margin-left:14px;padding:5px 13px;
border:1px solid rgba(255,255,255,.35);border-radius:999px;background:transparent;color:#d7e0ec;
font-family:var(--p-sans);font-size:12.5px;font-weight:700;letter-spacing:.05em;cursor:pointer;white-space:nowrap}
#tac-theme-toggle:hover{border-color:var(--p-gold);color:#fff}
article.bluf .title{color:var(--p-up)!important}
#news-scan .tac-tab-nav label.tacd-tab-on,#calendar .tac-tab-nav label.tacd-tab-on,
#earnings .tac-tab-nav label.tacd-tab-on{background:var(--p-navy)!important;color:#fff!important;border-color:var(--p-navy)!important}
.tacd-fed .seg-cut{background:#2b6f9e}
.tacd-fed .seg-hold{background:#7d8ea3}
.tacd-fed .seg-hike{background:var(--p-up)}
}
@media (max-width:1023px){#tac-theme-toggle{display:none!important}}
@media (min-width:1024px) and (max-width:1649px){.tacd-ticker .tk2{display:none}}
@media (min-width:1024px) and (max-width:1319px){.tacd-ticker{display:none}}
@media (min-width:1024px) and (max-width:1499px){nav.nav a{padding:10px 7px!important}}
@media print{#tac-theme-toggle{display:none!important}}
@media (min-width:1024px){
.tacd-fed-meet{font-size:18px;font-weight:700;color:var(--p-navy)}
}
@media (min-width:1024px){
nav.nav{display:flex!important}
nav.nav a{flex:none}
.tacd-ticker{min-width:0;overflow:hidden;text-overflow:ellipsis}
#tac-theme-toggle{flex:none;margin-left:auto}
.tacd-ticker+#tac-theme-toggle{margin-left:14px}
}
/* Desktop two-column overflow sweep (owner screenshots 2026-12-21 #2):
   general market rows squeezed the name track (fr remainder after maxed
   spark/price caps), breadth line clipped, earnings EPS/revenue boxes
   trapped in half of a two-column details grid. All tracks shrinkable,
   name guaranteed a floor, spark absorbs the squeeze, numbers nowrap. */
@media (min-width:1024px){
html body .tacd-mkt-grid{grid-template-columns:minmax(0,1fr) minmax(0,1fr)!important}
html body .tacd-mkt-grid article.card{min-width:0!important}
html body .tacd-mkt-grid .tacd-thead,
html body .tacd-mkt-grid .row{grid-template-columns:minmax(152px,1.5fr) minmax(36px,.7fr) minmax(64px,.7fr) 76px!important;gap:8px!important}
html body .tacd-mkt-grid .row>*{min-width:0!important}
html body .tacd-mkt-grid .row b{min-width:0!important;overflow-wrap:anywhere!important;line-height:1.35!important}
html body .tacd-mkt-grid .row b,html body .tacd-mkt-grid .row b a,html body .tacd-mkt-grid #bonds .row b{white-space:normal!important}
html body .tacd-mkt-grid .row .spark{grid-column:2!important;grid-row:1!important;width:auto!important;max-width:118px!important;min-width:0!important;overflow:hidden!important}
html body .tacd-mkt-grid .row .spark svg{width:100%!important;max-width:118px!important;height:30px!important;display:block!important}
html body .tacd-mkt-grid .row .r{white-space:nowrap!important;overflow:hidden!important}
html body .tacd-mkt-grid .row .pct-box{grid-column:4!important;grid-row:1!important;white-space:nowrap!important;min-width:0!important;width:100%!important;max-width:76px!important;box-sizing:border-box!important}
html body .tacd-mkt-grid .sector-list .sector-row{grid-template-columns:minmax(152px,1.5fr) minmax(40px,.8fr) 76px!important;gap:8px!important}
html body .tacd-mkt-grid .sector-list .sector-row .pct-box{white-space:nowrap!important;min-width:0!important;width:100%!important;max-width:76px!important;box-sizing:border-box!important}
html body .tacd-breadth{white-space:normal!important;overflow-wrap:anywhere!important;line-height:1.6!important;max-width:100%!important}
html body .tacd-panel-title{flex-wrap:wrap!important;gap:2px 12px!important}
html body .tacd-mkt-grid .tab-panel-meta{overflow-wrap:anywhere!important}
html body .tacd-heat{grid-template-columns:repeat(6,minmax(0,1fr))!important}
html body .tacd-heat a{min-width:0!important;overflow-wrap:anywhere!important}
/* earnings: details single column, EPS/revenue span full card width */
html body .tacd-acc-grid{grid-template-columns:minmax(0,1fr) minmax(0,1fr)!important}
html body .tacd-acc-grid>*{min-width:0!important}
html body .earnings-accordion-details{grid-template-columns:minmax(0,1fr)!important}
html body .earnings-accordion-details>*{min-width:0!important}
html body .earnings-results-grid{grid-column:1/-1!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:12px!important}
html body .earnings-actual-card{min-width:0!important;overflow-wrap:normal!important}
html body .earnings-actual-line strong{white-space:nowrap!important;overflow-wrap:normal!important}
html body .earnings-actual-note,html body .earnings-detail-value{overflow-wrap:anywhere!important}
/* calendar two-column grids: shrinkable tracks, long values wrap.
   Econ event fields (desktop): prev/forecast side by side, actual full
   width below. A desktop econ card is only ~390-520px wide, so three
   equal columns leave ~110-150px per field and shred long values;
   two columns give ~170-235px and the actual (usually longest) the
   full card width. Grid areas MUST be reset here: the base template
   areas "prev actual"/"forecast actual" otherwise keep mapping the
   fields into the first two tracks and leave the last track empty
   (owner screenshot 2026-12-22). */
html body .tacd-econ-grid,html body main.wrap #calendar .econ-event-list{grid-template-columns:minmax(0,1fr) minmax(0,1fr)!important}
html body .tacd-econ-grid>*,html body main.wrap #calendar .econ-event-list>*{min-width:0!important}
html body .econ-value{overflow-wrap:break-word!important}
html body .econ-name{overflow-wrap:anywhere!important}
html body .econ-primary-grid{grid-template-columns:repeat(2,minmax(0,1fr))!important;grid-template-rows:auto auto!important;grid-template-areas:"prev forecast" "actual actual"!important}
html body .econ-primary-grid>*{min-width:0!important}
}

/* narrow desktop 1024-1199px (owner screenshot 2026-12-21: viewport fell
   between sidebar >=1100px and desktop >=1200px and dropped to mobile
   layout; desktop breakpoint lowered to 1024px). Tighter padding/nav so
   two-column market rows and earnings boxes keep the overflow fixes. */
@media (min-width:1024px) and (max-width:1199px){
html body main.wrap{padding:20px 18px 44px!important}
html body nav.nav{padding:0 14px!important;flex-wrap:wrap!important;row-gap:0!important}
html body nav.nav a{padding:8px 5px!important;font-size:12.5px!important}
html body .tacd-dash{grid-template-columns:minmax(0,2fr) minmax(320px,1fr)!important;gap:16px!important}
html body .tacd-mkt-grid{gap:14px!important}
}
@media (min-width:1024px) and (max-width:1099px){
/* sidebar is still a drawer here; fixed header spans full width */
html body header.top{left:0!important}
}

/* Uniform sparkline width across all desktop market groups (owner
   2026-12-21: charts looked wide in some cards, narrow in others because
   the spark track was an fr share). Fixed spark track per width tier,
   identical for global/sectors/bonds/fx/energy/metals; name absorbs the
   remainder and wraps instead of overlapping. */
@media (min-width:1024px){
html body .tacd-mkt-grid .tacd-thead,
html body .tacd-mkt-grid .row{grid-template-columns:minmax(0,1fr) 64px 72px 72px!important;gap:6px!important}
html body .tacd-mkt-grid .sector-list .sector-row{grid-template-columns:minmax(0,1fr) 64px 72px!important;gap:6px!important}
html body .tacd-mkt-grid .row .spark,
html body .tacd-mkt-grid .sector-list .sector-row .spark{width:64px!important;max-width:64px!important;min-width:64px!important}
html body .tacd-mkt-grid .row .spark svg,
html body .tacd-mkt-grid .sector-list .sector-row .spark svg{width:64px!important;max-width:64px!important;height:30px!important}
html body .tacd-mkt-grid .row .pct-box,
html body .tacd-mkt-grid .sector-list .sector-row .pct-box{max-width:72px!important}
}
@media (min-width:1200px){
html body .tacd-mkt-grid .tacd-thead,
html body .tacd-mkt-grid .row{grid-template-columns:minmax(0,1fr) 84px 80px 76px!important;gap:8px!important}
html body .tacd-mkt-grid .sector-list .sector-row{grid-template-columns:minmax(0,1fr) 84px 76px!important;gap:8px!important}
html body .tacd-mkt-grid .row .spark,
html body .tacd-mkt-grid .sector-list .sector-row .spark{width:84px!important;max-width:84px!important;min-width:84px!important}
html body .tacd-mkt-grid .row .spark svg,
html body .tacd-mkt-grid .sector-list .sector-row .spark svg{width:84px!important;max-width:84px!important}
html body .tacd-mkt-grid .row .pct-box,
html body .tacd-mkt-grid .sector-list .sector-row .pct-box{max-width:76px!important}
}
@media (min-width:1440px){
html body .tacd-mkt-grid .tacd-thead,
html body .tacd-mkt-grid .row{grid-template-columns:minmax(0,1fr) 118px 88px 76px!important}
html body .tacd-mkt-grid .sector-list .sector-row{grid-template-columns:minmax(0,1fr) 118px 76px!important}
html body .tacd-mkt-grid .row .spark,
html body .tacd-mkt-grid .sector-list .sector-row .spark{width:118px!important;max-width:118px!important;min-width:118px!important}
html body .tacd-mkt-grid .row .spark svg,
html body .tacd-mkt-grid .sector-list .sector-row .spark svg{width:118px!important;max-width:118px!important}
}

/* Compact desktop masthead (owner screenshot 2026-12-21: large empty navy
   band between nav and garland wasted first-screen space). Compress
   title/meta/nav rows, keep garland tight under nav, nav single line at
   narrow desktop widths where possible. Desktop only, mobile untouched. */
@media (min-width:1024px){
html body header.top{padding:0!important}
html body .topin{padding:10px 32px 2px!important}
html body .logo{font-size:24px!important;line-height:1.25!important}
html body .status{line-height:1.45!important}
html body .tacd-meta{padding:4px 32px 6px!important;gap:6px!important}
html body .tacd-meta span{padding:2px 10px!important;font-size:11px!important}
html body nav.nav{padding:0 32px 2px!important}
html body nav.nav a{padding:7px 8px!important;line-height:1.3!important}
html body #tac-theme-toggle{padding:4px 11px!important}
html body main.wrap{padding-top:14px!important}
}
@media (min-width:1024px) and (max-width:1199px){
html body .topin{padding:8px 18px 2px!important}
html body .tacd-meta{padding:3px 18px 5px!important}
html body nav.nav{padding:0 12px 2px!important;flex-wrap:wrap!important;row-gap:0!important}
html body nav.nav a{padding:6px 4px!important;font-size:11.5px!important}
html body #tac-theme-toggle{padding:3px 9px!important;font-size:11.5px!important;margin-left:8px!important}
html body main.wrap{padding-top:12px!important}
}
"""

MUSE_DESKTOP_DARK_CSS = r"""/* TAC desktop dark terminal theme (owner-approved 2026-12-17). Loaded after the light layout CSS and toggled via the style element disabled flag; same layout/content/font, dark variable set + surface overrides. >=1024px only. */
@media (min-width:1024px){
:root{
--p-panel:#121b2a;--p-panel2:#0e1624;--p-panel3:#18263c;
--p-navy:#e6edf7;            /* headings / strong text on dark */
--p-navy2:#a9c6ea;           /* links */
--p-gold:#d9b84a;--p-gold-d:#d9b84a;
--p-ink:#dbe5f2;--p-mut:#93a7c2;--p-line:#22314a;--p-bg:#0a0f1a;
--p-up:#ff7a6b;--p-down:#35c98a;
--p-up-bg:rgba(255,96,80,.15);--p-down-bg:rgba(53,201,138,.14);
}
html{background:#0a0f1a}
body{background:radial-gradient(1200px 600px at 70% -10%,#101c30 0%,var(--p-bg) 55%)!important;color:var(--p-ink)!important}
::selection{background:rgba(217,184,74,.35);color:#fff}

/* sidebar + masthead merge into terminal chrome */
#tac-side-tools{background:#0c1322!important;border-right:2px solid var(--p-gold)!important}
header.top{background:linear-gradient(180deg,#0f1c31,#0a1220)!important;
border-bottom:2px solid var(--p-gold)!important;box-shadow:0 4px 22px rgba(0,0,0,.55)!important}
.tacd-ticker .u{color:#ff8f80}.tacd-ticker .d{color:#4ade9e}
#tac-side-tools input,#tac-side-tools .tac-history-mini input{background:#16233a!important;color:#e6edf7!important;
border:1px solid #2b3d5c!important;color-scheme:dark}
#tac-side-tools .tac-history-mini{background:rgba(255,255,255,.04)!important;border:1px solid #22314a!important}

/* panels */
.card{background:var(--p-panel)!important;border:1px solid var(--p-line)!important;
box-shadow:0 6px 24px rgba(0,0,0,.35)!important;color:var(--p-ink)!important}
.tacd-eyebrow{color:var(--p-gold)!important}
.title{color:var(--p-gold)!important}

/* dashboard */
article.bluf{border-top:3px solid var(--p-gold)!important}
article.bluf p{color:#c9d6e8!important}
article.bluf p b{background:#1b2a42!important;color:#f0d98c!important}
.muse-speed{background:var(--p-panel)!important;border:1px solid var(--p-line)!important;
box-shadow:0 6px 24px rgba(0,0,0,.35)!important;color:var(--p-ink)}
.muse-speed li{border-bottom:1px solid #1c2940!important;color:#c9d6e8}
.muse-speed li::before{background:#1b2a42!important;color:var(--p-gold)!important;border:1px solid #2b3d5c}
.muse-speed li b{color:#fff}
.tacd-watch p{color:#c9d6e8}
.tacd-watch a{color:var(--p-navy2)}

/* sentiment rail */
html body main#overview.wrap #sentiment.card{background:var(--p-panel)!important;border:1px solid var(--p-line)!important;color:var(--p-ink)!important}
html body main#overview.wrap #sentiment.card .sent>.sbox,
html body main#overview.wrap #sentiment.card .sent>section.sbox{background:var(--p-panel2)!important;
border:1px solid var(--p-line)!important;color:var(--p-ink)!important}
body #sentiment .sbox strong,body #sentiment .fg6-score-main,
html body main#overview.wrap #sentiment.card .sent .fg6-score-main{color:#fff!important}
html body main#overview.wrap #sentiment.card .sent .sbox:last-child div{color:#c9d6e8!important}
#sentiment a{color:var(--p-navy2)!important}

/* fedwatch */
.tacd-fed .hike{background:#c93b31}.tacd-fed .hold{background:#46586e}

/* market tables */
.tacd-thead{color:#7e93b1;border-bottom:2px solid #3a4f6e}
body .tacd-mkt-grid .row,body .tacd-mkt-grid .sector-row{border-bottom:1px solid #1a2740!important}
body .tacd-mkt-grid .sector-row{border-bottom:1px solid #1a2740!important}
.row:hover,.sector-row:hover{background:#16233a!important}
.row b,.sector-label b{color:#e6edf7}
.row a,.sector-row a{color:#dce7f5!important}
.row a:hover,.sector-row a:hover{color:var(--p-gold)!important;text-decoration:none!important}
.row .r{color:#e6edf7!important}
.sector-label small{color:#7e93b1}
.tab-panel-meta{color:#7e93b1!important}
.tacd-heat-note{color:#7e93b1}
.tacd-heat a{border:1px solid rgba(255,255,255,.08)}
/* sparklines on dark */
.spark svg [stroke="#d32f2f"]{stroke:#ff7a6b}
.spark svg [stroke="#1a8f4a"]{stroke:#35c98a}
.spark svg [stroke="#bbb"]{stroke:#54677f}

/* tab pills (news / calendar / earnings) */
#news-scan .tac-tab-nav label,#calendar .tac-tab-nav label,#earnings .tac-tab-nav label{
background:var(--p-panel)!important;border:1px solid var(--p-line)!important;color:var(--p-mut)!important}
#news-scan .tac-tab-nav input:checked+label,#calendar .tac-tab-nav input:checked+label,
#earnings .tac-tab-nav input:checked+label{background:#1b2a42!important;color:#f0d98c!important;border-color:#3a4f6e!important}

/* news */
.newsitem{border-bottom:1px solid #1c2940!important}
.newsitem p{color:#b9c9de!important}
.newsmeta,.newsmeta a{color:#7e93b1!important}

/* deep analysis */
.tacd-toc{border-left:2px solid var(--p-line)}
.tacd-toc button{color:var(--p-mut)}
.tacd-toc button:hover{color:#fff}
.tacd-toc button.on{color:#fff;border-left-color:var(--p-gold)}
details.muse-layer{border-bottom:1px solid var(--p-line)!important}
.muse-take{color:var(--p-mut)!important}
.muse-body h4{color:var(--p-gold)!important}
.muse-event{background:var(--p-panel2)!important;border-left:3px solid var(--p-gold)!important}
.muse-event b{color:#fff}
.muse-event p{color:#b9c9de!important}
.muse-body p,.muse-body li{color:#b9c9de}

/* calendar / earnings / fed / view */
.econ-event{border-bottom:1px solid #1c2940!important}
.econ-event:hover{background:#16233a!important}
body .tacd-econ-grid .econ-event{background:var(--p-panel2)!important;border:1px solid var(--p-line)!important}
html body main#overview.wrap #calendar .econ-event{background:var(--p-panel2)!important;border:1px solid var(--p-line)!important}
.earnings-actual-card{background:var(--p-panel2)!important;border:1px solid var(--p-line)!important}
.earnings-accordion{background:var(--p-panel2)!important;border:1px solid var(--p-line)!important}
#fed .fed-live-panel{background:var(--p-panel2)!important;border:1px solid var(--p-line)!important}
footer.footer{background:#0c1322!important;color:#7e93b1!important;border-top:1px solid var(--p-line)}
}

/* ---- source-page inner surfaces (high specificity, dark terminal) ---- */
@media (min-width:1024px){
html body main#overview.wrap a{color:var(--p-navy2)}
html body main#overview.wrap a:hover{color:var(--p-gold)}
html body main#overview.wrap .tacd-heat a{color:#fff}
html body main#overview.wrap p{color:#b9c9de}
html body main#overview.wrap .tacd-eyebrow{color:var(--p-gold)!important}
html body main#overview.wrap .title{color:var(--p-gold)!important}
html body main#overview.wrap .title small{color:var(--p-mut)!important}
html body main#overview.wrap article.bluf h1{color:#fff!important}
html body main#overview.wrap article.bluf p{color:#c9d6e8!important}
html body main#overview.wrap article.bluf p b{background:#1b2a42!important;color:#f0d98c!important}
html body main#overview.wrap h2,html body main#overview.wrap h3,html body main#overview.wrap h4{color:#e6edf7!important}
html body main#overview.wrap strong{color:#e6edf7}
html body main#overview.wrap .tacd-fed-note,html body main#overview.wrap .tacd-heat-note,html body main#overview.wrap .muse-speed-note{color:var(--p-mut)!important}
html body main#overview.wrap .earnings-company-name{color:#fff!important}
html body main#overview.wrap .econ-name{color:#e6edf7!important}
html body main#overview.wrap .econ-value{color:#dbe5f2!important}
html body main#overview.wrap .earnings-detail-field,
html body main#overview.wrap #earnings .calendar-status-group:nth-child(3) .earnings-detail-field.wide{
background:var(--p-panel3)!important;border:1px solid var(--p-line)!important;color:#dbe5f2!important}
html body main#overview.wrap .earnings-detail-field label{color:var(--p-mut)!important}
html body main#overview.wrap .earnings-detail-value{color:#dbe5f2!important}
html body main#overview.wrap .econ-event .econ-field{background:var(--p-panel3)!important;border:1px solid var(--p-line)}
html body main#overview.wrap .econ-event .econ-field label{color:var(--p-mut)!important}
html body main#overview.wrap .market-reason{background:var(--p-panel2)!important;color:#b9c9de!important;border-left-color:#c93b31!important}
html body main#overview.wrap .market-reason b{color:#ff8f80!important}
html body main#overview.wrap .earnings-results-grid{background:transparent!important}
html body main#overview.wrap .earnings-actual-status.beat{background:rgba(53,201,138,.16)!important;color:#4ade9e!important}
html body main#overview.wrap .earnings-actual-status.miss{background:rgba(217,184,74,.16)!important;color:#f0d98c!important}
html body main#overview.wrap .earnings-actual-status.pending{background:#1b2a42!important;color:#a9c6ea!important}
html body main#overview.wrap summary{background:transparent!important;color:#e6edf7}
html body main#overview.wrap .earnings-accordion>summary{background:var(--p-panel2)!important}
html body main#overview.wrap .tac-tab-nav,html body main#overview.wrap .week-econ-tab-labels,
html body main#overview.wrap .week-earnings-tab-labels,html body main#overview.wrap .fed-live-tab-labels,
html body main#overview.wrap .focus-tab-labels{background:var(--p-panel2)!important;border:1px solid var(--p-line)!important}
html body main#overview.wrap .tac-tab-nav label,html body main#overview.wrap .week-econ-tab-labels label,
html body main#overview.wrap .week-earnings-tab-labels label,html body main#overview.wrap .fed-live-tab-labels label,
html body main#overview.wrap .focus-tab-labels label{background:transparent!important;color:var(--p-mut)!important;border-color:var(--p-line)!important}
html body main#overview.wrap .calendar-status-heading{background:#1b2a42!important;color:#dbe5f2!important;border:1px solid var(--p-line)!important}
html body main#overview.wrap details.audit-details{background:transparent!important}
html body main#overview.wrap .fc-split-wrap{background:transparent!important}
html body main#overview.wrap .fc-prob.fc-hold{background:rgba(47,111,158,.18)!important;border:1px solid #2b4a68!important;border-top:4px solid #4a90c4!important}
html body main#overview.wrap .fc-prob.fc-hike{background:rgba(201,59,49,.16)!important;border:1px solid #5c2e2a!important;border-top:4px solid #d64541!important}
html body main#overview.wrap .fc-prob .fc-prob-label,html body main#overview.wrap .fc-prob .fc-range{color:var(--p-mut)!important}
html body main#overview.wrap .fc-prob.fc-hold strong{color:#8fc3ec!important}
html body main#overview.wrap .fc-prob.fc-hike strong{color:#ff9a8a!important}
html body main#overview.wrap .key,html body main#overview.wrap .callout{background:var(--p-panel2)!important;color:#c9d6e8!important;border:1px solid var(--p-line)}
html body main#overview.wrap .key b,html body main#overview.wrap .callout b{color:#fff!important}
html body main#overview.wrap .muse-tag.bad{background:rgba(255,96,80,.16)!important;color:#ff9a8a!important}
html body main#overview.wrap .muse-tag.watch{background:rgba(217,184,74,.16)!important;color:#f0d98c!important}
html body main#overview.wrap table{background:transparent!important;color:#dbe5f2}
html body main#overview.wrap th{background:var(--p-panel3)!important;color:#a9c6ea!important;border-color:var(--p-line)!important}
html body main#overview.wrap td{background:transparent!important;color:#dbe5f2!important;border-color:var(--p-line)!important}
html body main#overview.wrap li{color:#b9c9de}
html body main#overview.wrap .muse-speed li{color:#c9d6e8}
}

/* checked tab labels (class added by tacd-dark.js) */
@media (min-width:1024px){
html body main#overview.wrap label.tacd-tab-on{background:#1b2a42!important;color:#f0d98c!important;border-color:#3a4f6e!important}
}

@media (min-width:1024px){
html body main#overview.wrap p{color:#b9c9de!important}
html body main#overview.wrap article.bluf .title{color:var(--p-gold)!important}
html body main#overview.wrap :is(#news-scan,#calendar,#earnings,#fed,#view) label.tacd-tab-on,
html body main#overview.wrap section label.tacd-tab-on{background:#1b2a42!important;color:#f0d98c!important;border-color:#3a4f6e!important}
html body main#overview.wrap #fed .fc-split-head span,
html body main#overview.wrap #fed .fc-split-legend,
html body main#overview.wrap #fed .fc-fomc-weekly-events-title{color:var(--p-mut)!important}
html body main#overview.wrap #fed .fc-split-legend b,
html body main#overview.wrap #fed .fc-fomc b,
html body main#overview.wrap #fed .fc-fomc-weekly-event-name{color:#e6edf7!important}
html body main#overview.wrap #fed .fc-fomc-weekly-event-date{color:#ff9a8a!important}
html body main#overview.wrap #fed .fc-fomc-weekly-event{border-color:var(--p-line)!important;background:transparent!important}
}

@media (min-width:1024px){
#tac-theme-toggle{border-color:#3a4f6e;color:#dbe5f2}
#tac-theme-toggle:hover{border-color:var(--p-gold);color:#fff}
html body main#overview.wrap article.bluf .title{color:var(--p-gold)!important}
.tacd-fed .seg-cut{background:#2f6f9e}
.tacd-fed .seg-hold{background:#46586e}
.tacd-fed .seg-hike{background:#c93b31}
}
@media (min-width:1024px){
.tacd-fed-meet{color:#fff}
}
/* ---- dark surface completion (owner screenshot 2026-12-17 16:18):
   Fed FOMC/statement/press cards and every remaining light surface go
   dark panel + light text; light theme untouched (this sheet only
   applies when the dark theme toggle enables it). ---- */
@media (min-width:1024px){
html body main#overview.wrap #fed .fc-fomc>div,
html body main#overview.wrap #fed .fc-fomc-meeting,
html body main#overview.wrap #fed .fc-fomc-press,
html body main#overview.wrap #fed .fc-fomc-observation{
background:var(--p-panel3)!important;border:1px solid var(--p-line)!important;color:#dbe5f2!important}
html body main#overview.wrap #fed .fc-fomc>div span{color:var(--p-mut)!important}
html body main#overview.wrap #fed .fc-fomc>div b{color:#fff!important}
html body main#overview.wrap #fed .fc-fomc-weekly-events{
background:var(--p-panel2)!important;border-color:var(--p-line)!important;color:#dbe5f2!important}
html body main#overview.wrap #fed .fc-pill,
html body main#overview.wrap #fed .fc-current-rate{
background:var(--p-panel3)!important;border-color:var(--p-line)!important;color:#dbe5f2!important}
html body main#overview.wrap .calendar-status-empty,
html body main#overview.wrap .earnings-note,
html body main#overview.wrap .earnings-reaction,
html body main#overview.wrap .tac-tabset,
html body main#overview.wrap .vol-dashboard-link,
html body main#overview.wrap .fund-date-row,
html body main#overview.wrap #overview .chip,
html body main#overview.wrap .chip{
background:var(--p-panel2)!important;border-color:var(--p-line)!important;color:#dbe5f2!important}
html body main#overview.wrap .earnings-reaction.up,
html body main#overview.wrap .earnings-double,
html body main#overview.wrap .earnings-badge.published{
background:rgba(53,201,138,.14)!important;border-color:#1f4d38!important;color:#4ade9e!important}
html body main#overview.wrap .earnings-reaction.down,
html body main#overview.wrap .earnings-weak,
html body main#overview.wrap .earnings-badge.today{
background:rgba(255,96,80,.14)!important;border-color:#5c2e2a!important;color:#ff9a8a!important}
html body main#overview.wrap .earnings-mixed{
background:rgba(217,184,74,.14)!important;border-color:#54471c!important;color:#f0d98c!important}
html body main#overview.wrap .earnings-reaction.wait,
html body main#overview.wrap .earnings-wait,
html body main#overview.wrap .earnings-badge.upcoming{
background:#1b2a42!important;border-color:#2b3d5c!important;color:#a9c6ea!important}
html body main#overview.wrap .event-table th{
background:var(--p-panel3)!important;color:#a9c6ea!important;border-color:var(--p-line)!important}
html body main#overview.wrap .event-table tbody tr,
html body main#overview.wrap .event-table td{
background:transparent!important;color:#dbe5f2!important;border-color:var(--p-line)!important}
html body main#overview.wrap details.calendar-collapse,
html body main#overview.wrap details.last-week-calendar-collapse,
html body main#overview.wrap details.last-week-earnings-collapse,
html body main#overview.wrap .sector-collapse{
background:var(--p-panel2)!important;border-color:var(--p-line)!important}
html body main#overview.wrap details.calendar-collapse>summary,
html body main#overview.wrap details.last-week-calendar-collapse>summary,
html body main#overview.wrap details.last-week-earnings-collapse>summary,
html body main#overview.wrap .sector-collapse>summary,
html body main#overview.wrap #industry-bonds-fx-commodities .sector-collapse>summary{
background:var(--p-panel3)!important;color:#e6edf7!important;border-color:var(--p-line)!important}
html body main#overview.wrap .earnings-accordion-details{
background:transparent!important;color:#dbe5f2!important}
html body main#overview.wrap #sp500-earnings-health div[style]{
background:var(--p-panel2)!important;border-color:var(--p-line)!important;color:#dbe5f2!important}
.history-panel,.history-nav{background:#0e1624!important;color:#dbe5f2!important;border-color:#22314a!important}
.history-field input,.history-btn.secondary,.history-btn.latest{
background:#16233a!important;color:#e6edf7!important;border-color:#2b3d5c!important;color-scheme:dark}
#tac-fund-notice .tfn-dialog,#tac-fund-notice .tfn-head,#tac-fund-notice .tfn-card,
#tac-fund-notice .tfn-item,#tac-fund-notice .tfn-foot,#tac-fund-notice .tfn-x{
background:#121b2a!important;color:#dbe5f2!important;border-color:#22314a!important}
#tac-fund-notice .tfn-dialog *{color:#dbe5f2!important}
#tac-fund-notice .tfn-dialog a{color:#a9c6ea!important}
.tac-tools-hint,body #tac-tools-hint.tac-tools-hint{
background:#1b2a42!important;color:#f0d98c!important;border-color:#3a4f6e!important}
.tac-toolbar-bubble-preview{background:#16233a!important;color:#e6edf7!important}
.tac-toolbar-bubble-preview:after,.tac-toolbar-bubble-preview:before{background:#16233a!important}
#tac-side-tools .tac-side-link,#tac-side-tools .tac-side-icon,#tac-side-tools .tac-side-close,
#tac-side-tools .tac-side-open{background:transparent!important;color:#d7e0ec!important}
}

/* ---- dark earnings EPS/revenue cells + residual low-contrast sweep
   (owner screenshot 2026-12-22): published-tab rules
   (#earnings .calendar-status-group:nth-child(3) ..., #last-week-earnings ...)
   set a white card background with higher specificity than the generic
   dark .earnings-actual-card override, so EPS/revenue cells stayed white
   while dark text rules turned the values pale (contrast ~1.2:1).
   Out-specify them here; also cover the inline (in-line) status badge,
   which had no dark rule, the detail-field label, Fed weekly-event
   inline-styled impact/source text, and small muted labels measured
   below 4.5:1 on dark panels in the 2026-12-22 contrast audit. ---- */
@media (min-width:1024px){
html body main#overview.wrap .earnings-actual-card,
html body main#overview.wrap :is(#earnings .calendar-status-group:nth-child(3),#last-week-earnings) .earnings-actual-card{
background:var(--p-panel3)!important;border:1px solid var(--p-line)!important;
box-shadow:none!important;color:#dbe5f2!important}
html body main#overview.wrap :is(#earnings .calendar-status-group:nth-child(3),#last-week-earnings) .earnings-actual-card.beat{border-top:3px solid #35c98a!important}
html body main#overview.wrap :is(#earnings .calendar-status-group:nth-child(3),#last-week-earnings) .earnings-actual-card.miss{border-top:3px solid #d9b84a!important}
html body main#overview.wrap .earnings-actual-card-title,
html body main#overview.wrap :is(#earnings .calendar-status-group:nth-child(3),#last-week-earnings) .earnings-actual-card-title{color:#fff!important}
html body main#overview.wrap .earnings-actual-line,
html body main#overview.wrap :is(#earnings .calendar-status-group:nth-child(3),#last-week-earnings) .earnings-actual-line{border-bottom-color:#2b3d5c!important}
html body main#overview.wrap .earnings-actual-line span,
html body main#overview.wrap :is(#earnings .calendar-status-group:nth-child(3),#last-week-earnings) .earnings-actual-line span{color:var(--p-mut)!important}
html body main#overview.wrap .earnings-actual-line strong,
html body main#overview.wrap :is(#earnings .calendar-status-group:nth-child(3),#last-week-earnings) .earnings-actual-line strong{color:#e6edf7!important}
html body main#overview.wrap .earnings-actual-note,
html body main#overview.wrap :is(#earnings .calendar-status-group:nth-child(3),#last-week-earnings) .earnings-actual-note{color:var(--p-mut)!important}
html body main#overview.wrap .earnings-actual-status.beat,
html body main#overview.wrap :is(#earnings .calendar-status-group:nth-child(3),#last-week-earnings) .earnings-actual-status.beat{background:rgba(53,201,138,.16)!important;color:#4ade9e!important}
html body main#overview.wrap .earnings-actual-status.miss,
html body main#overview.wrap :is(#earnings .calendar-status-group:nth-child(3),#last-week-earnings) .earnings-actual-status.miss{background:rgba(217,184,74,.16)!important;color:#f0d98c!important}
html body main#overview.wrap .earnings-actual-status.pending,
html body main#overview.wrap .earnings-actual-status.inline,
html body main#overview.wrap :is(#earnings .calendar-status-group:nth-child(3),#last-week-earnings) .earnings-actual-status.pending,
html body main#overview.wrap :is(#earnings .calendar-status-group:nth-child(3),#last-week-earnings) .earnings-actual-status.inline{background:#1b2a42!important;color:#a9c6ea!important}
html body main#overview.wrap :is(#earnings .calendar-status-group:nth-child(3),#last-week-earnings) .earnings-detail-field.wide label{color:var(--p-mut)!important}
html body main#overview.wrap #fed .fc-fomc-weekly-event-impact,
html body main#overview.wrap #fed .fc-fomc-weekly-events-empty{color:#a9bcd4!important}
html body main#overview.wrap #fed .fc-fomc-weekly-event-source{color:#8fc3ec!important}
html body main#overview.wrap .instrument-en,
html body main#overview.wrap .earnings-company-sub,
html body main#overview.wrap .earnings-us-date,
html body main#overview.wrap .earnings-tw-date,
html body main#overview.wrap .source,
html body main#overview.wrap .source-details>summary{color:var(--p-mut)!important}
html body main#overview.wrap #fed .fc-source{color:var(--p-mut)!important}
html body main#overview.wrap #fed .fc-source a{color:#8fc3ec!important}
html body main#overview.wrap .earnings-detail-line{border-bottom-color:#2b3d5c!important;color:#dbe5f2!important}
html body main#overview.wrap .earnings-detail-line strong{color:#a9bcd4!important}
html body main#overview.wrap .earnings-detail-line span{color:#dbe5f2!important}
}
"""

MUSE_DESKTOP_JS = r"""/* TAC desktop professional layout (owner-approved 2026-12-17).
   Restructures the report DOM only at >=1024px; fully reversible when the
   viewport crosses back below 1024px (matchMedia listener, no reload).
   Every added element is derived from the page's own rendered data;
   missing data simply skips that component. Mobile DOM is untouched. */
(function(){
'use strict';
var MQ=window.matchMedia('(min-width:1024px)');
var $=function(s,r){return (r||document).querySelector(s)};
var $$=function(s,r){return Array.prototype.slice.call((r||document).querySelectorAll(s))};
var state=null;

function newState(){return{moves:[],created:[],classes:[],styles:[],listeners:[],opens:[],heatTiles:[]};}
function el(tag,cls,html){var e=document.createElement(tag);if(cls)e.className=cls;
  if(html!=null)e.innerHTML=html;state.created.push(e);return e;}
function move(node,parent,before){
  state.moves.push({node:node,parent:node.parentNode,next:node.nextSibling});
  if(before)parent.insertBefore(node,before);else parent.appendChild(node);}
function addClass(node,cls){if(node&&!node.classList.contains(cls)){
  node.classList.add(cls);state.classes.push({node:node,cls:cls});}}
function setStyle(node,prop,val){if(!node)return;
  state.styles.push({node:node,prop:prop,old:node.style.getPropertyValue(prop),
    prio:node.style.getPropertyPriority(prop)});
  node.style.setProperty(prop,val);}
function listen(target,type,fn,opts){target.addEventListener(type,fn,opts);
  state.listeners.push({target:target,type:type,fn:fn,opts:opts});}
function pctOf(node){var p=$('.pct-box',node);if(!p)return null;
  var v=parseFloat(p.textContent);return isNaN(v)?null:v;}
function nameOf(node){var a=$('a',node);return a?a.textContent.trim():'';}
function findRow(name){return $$('.row').filter(function(r){
  return nameOf(r).indexOf(name)>=0})[0];}
function priceOf(row){var ps=$$('.r',row).filter(function(x){
  return !x.classList.contains('pct-box')});return ps[0]||null;}
function isDark(){return document.documentElement.getAttribute('data-tac-theme')==='dark';}
function paintHeat(){
  var tiles=state?state.heatTiles:[];
  var vals=tiles.map(function(t){return t.p});
  var max=Math.max.apply(null,vals.map(function(v){return Math.abs(v)}).concat([0.01]));
  tiles.forEach(function(t){
    var k=Math.min(1,Math.abs(t.p)/max),alpha,bg,fg;
    if(isDark()){
      alpha=(0.30+0.58*k).toFixed(2);
      bg=t.p>=0?'rgba(201,59,49,'+alpha+')':'rgba(24,140,88,'+alpha+')';
      fg='#ffffff';
    }else{
      alpha=(0.14+0.72*k).toFixed(2);
      bg=t.p>=0?'rgba(176,58,46,'+alpha+')':'rgba(26,127,75,'+alpha+')';
      fg=k>0.38?'#fff':(t.p>=0?'#7c241a':'#0f5132');
    }
    t.a.style.background=bg;t.a.style.color=fg;});
}
window.__tacdPaintHeat=paintHeat;
function paintTitles(){
  var dark=isDark();
  var st=$('#sentiment .title');
  if(st)st.style.setProperty('color',dark?'#d9b84a':'#9a7b14','important');
  var bt=$('article.bluf .title');
  if(bt)bt.style.setProperty('color',dark?'#d9b84a':'#b42332','important');
}
window.__tacdPaintTitles=paintTitles;

function build(){
  if(state)return;
  state=newState();
  try{buildInner();}catch(err){
    /* Never break the report for a desktop-layout fault: roll back. */
    if(window.console)console.warn('tac desktop layout skipped:',err);
    teardown();
  }
}
function buildInner(){
  /* ---- masthead meta pills + ticker (derived from page status/rows) ---- */
  var header=$('header.top'),nav=$('nav.nav');
  var statusEl=$('.status');
  var statusText=statusEl?statusEl.textContent.replace(/\s+/g,' '):'';
  var baseline=(statusText.match(/行情資料基準\s*(\d{4}-\d{2}-\d{2})/)||[])[1];
  var monday=statusText.indexOf('週一')>=0;
  if(header&&nav){
    var pills=[];
    if(baseline)pills.push('<span>行情基準 <b>'+baseline+'</b></span>');
    pills.push(monday?'<span>週一版 <b>上週收盤</b></span>'
                     :'<span>資料截點 <b>05:25</b> 台北時間</span>');
    var spxRow=findRow('標普500指數');
    if(spxRow){
      var closed=spxRow.textContent.indexOf('休市')>=0;
      pills.push('<span>美股 <b>'+(closed?'休市':'已收盤')+'</b></span>');
    }
    pills.push('<span>電腦版 <b>DESKTOP</b></span>');
    var meta=el('div','tacd-meta',pills.join(''));
    header.insertBefore(meta,nav);
    var picks=[['SPX','標普500指數'],['SOX','費城半導體'],['DXY','美元指數']];
    var parts=['<b>收盤</b>'];
    picks.forEach(function(p){var r=findRow(p[1]);if(!r)return;
      var price=priceOf(r),pc=$('.pct-box',r);
      if(!price||!pc||isNaN(parseFloat(price.textContent.replace(/,/g,''))))return;
      var cls=pc.classList.contains('up')?'u':'d';
      parts.push('<span class="tk'+parts.length+'">'+p[0]+' <b>'+
        price.textContent.trim()+'</b> <span class="'+cls+'">'+
        pc.textContent.trim()+'</span></span>');});
    if(parts.length>1){
      var tick=el('span','tacd-ticker',parts.join('<i>|</i>'));
      var toggle=document.getElementById('tac-theme-toggle');
      if(toggle)nav.insertBefore(tick,toggle);else nav.appendChild(tick);
    }
    var onScroll=function(){
      document.body.classList.toggle('tacd-scrolled',window.scrollY>140);};
    listen(window,'scroll',onScroll,{passive:true});onScroll();
  }

  /* ---- section eyebrows ---- */
  var eyebrows={'market-analysis':'DEEP DIVE','news-scan':'NEWS SCAN',
    'global-markets':'GLOBAL MARKETS',
    'industry-bonds-fx-commodities':'SECTORS · BONDS · FX · COMMODITIES',
    'calendar':'ECONOMIC CALENDAR','earnings':'EARNINGS',
    'fed':'FEDERAL RESERVE','view':"TODAY'S WATCHLIST"};
  Object.keys(eyebrows).forEach(function(id){
    var s=document.getElementById(id);if(!s)return;
    var eb=el('p','tacd-eyebrow',eyebrows[id]);
    var head=$('.tac-section-heading',s)||$('h2',s);
    if(head&&head.parentNode===s)s.insertBefore(eb,head);
    else if(head)head.parentNode.insertBefore(eb,head);
    else s.insertBefore(eb,s.firstChild);});

  /* ---- decision dashboard ---- */
  var main=$('main.wrap');
  var bluf=$('article.bluf'),speed=$('.muse-speed'),sentiment=$('#sentiment');
  var view=document.getElementById('view');
  if(main&&bluf&&sentiment){
    var dash=el('section','tacd-dash');
    dash.setAttribute('aria-label','今日決策儀表板');
    var L=el('div','tacd-dash-l'),R=el('div','tacd-dash-r');
    L.appendChild(el('p','tacd-eyebrow','MORNING BRIEF · 今日決策儀表板'));
    move(bluf,L);
    if(speed)move(speed,L);
    if(view){
      var cand=$$('p,div,li',view).filter(function(n){
        return n.textContent.indexOf('可驗證訊號')>=0&&n.textContent.length<600;})
        .sort(function(a,b){return a.textContent.length-b.textContent.length})[0];
      if(cand){
        var txt=cand.textContent.replace(/\s+/g,' ').trim()
          .replace(/^盤面觀察重點\s*｜\s*/,'');
        var watch=el('article','card tacd-watch',
          '<div class="title">今日觀察重點 · WATCHLIST</div><p></p>'+
          '<p style="margin-top:10px"><a href="#view">完整關鍵價位與核心觀察 ↓</a></p>');
        $('p',watch).textContent=txt;L.appendChild(watch);
      }
    }
    move(sentiment,R);
    /* FedWatch card parsed from the rendered #fed probability cards;
       pending （待核實） or unparsable data skips the card entirely. */
    var fed=document.getElementById('fed');
    if(fed){
      var entries=$$('.fc-prob',fed).map(function(card){
        var labelEl=$('.fc-prob-label span:not(.fc-dot)',card)||$('.fc-prob-label',card);
        var strong=$('strong',card),range=$('.fc-range',card);
        return{label:labelEl?labelEl.textContent.trim():'',
          prob:strong?parseFloat(strong.textContent):NaN,
          range:range?range.textContent.trim():''};})
        .filter(function(e){return e.label&&!isNaN(e.prob)});
      var total=entries.reduce(function(s,e){return s+e.prob},0);
      if(entries.length>=2&&Math.abs(total-100)<=1){
        var ft=fed.textContent.replace(/\s+/g,' ');
        var meet=(ft.match(/目標會議\s*([\d-]+)/)||[])[1]||'';
        var segClass=function(label){
          return label.indexOf('升息')>=0?'seg-hike':
                 label.indexOf('降息')>=0?'seg-cut':'seg-hold';};
        /* Small segments cannot fit label+percent (16.5% segment
           clipped 2026-12-17): >=25% full label, 10-25% percent
           only, <10% empty; legend carries label, range and %. */
        var bar=entries.map(function(e){
          var txt=e.prob>=25?e.label+' '+e.prob.toFixed(1)+'%':
                  e.prob>=10?e.prob.toFixed(1)+'%':'';
          return '<div class="'+segClass(e.label)+'" style="width:'+e.prob+'%">'+
            txt+'</div>';}).join('');
        var legend=entries.map(function(e){
          return '<span>'+e.label+(e.range?' · '+e.range:'')+
            ' · '+e.prob.toFixed(1)+'%</span>';}).join('');
        var barLabel=entries.map(function(e){
          return e.label+' '+e.prob.toFixed(1)+'%';}).join('；');
        var fc=el('article','card tacd-fed',
          '<div class="title">FEDWATCH · 下一次會議機率</div>'+
          '<div class="tacd-fed-meet">'+(meet?meet+' FOMC':'FOMC')+'</div>'+
          '<div class="tacd-fed-bar" role="img" aria-label="'+barLabel+'">'+bar+'</div>'+
          '<div class="tacd-fed-legend">'+legend+'</div>'+
          '<p class="tacd-fed-note">機率與區間取自下方 Fed 限時動態區的核實資料。</p>');
        R.appendChild(fc);
      }
    }
    /* Key-level ladder card removed 2026-12-17 (user decision). */
dash.appendChild(L);dash.appendChild(R);
    main.insertBefore(dash,main.firstChild);
    $$('main.wrap > section.grid').forEach(function(s){
      if(!s.textContent.trim())setStyle(s,'display','none');});
  }

  /* ---- market panels: titles, breadth, table heads, grids ---- */
  var panelTitles={'tac-global-panel-0':'美國','tac-global-panel-1':'亞洲',
    'tac-global-panel-2':'歐洲','tac-assets-panel-0':'標普 11 大產業 ETF',
    'tac-assets-panel-1':'美國公債殖利率','tac-assets-panel-2':'匯率',
    'tac-assets-panel-3':'能源','tac-assets-panel-4':'貴金屬'};
  $$('#global-markets .tac-tab-panel, #industry-bonds-fx-commodities .tac-tab-panel')
  .forEach(function(panel){
    var card=$('article.card',panel);if(!card)return;
    var rows=$$('.row, .sector-row',card);
    var title=panelTitles[panel.id];
    if(title){
      var metaEl=$('.tab-panel-meta',card);
      var date=metaEl?(metaEl.textContent.match(/\d{4}-\d{2}-\d{2}/)||[])[0]:null;
      var pt=el('div','tacd-panel-title','<span>'+title+'</span>'+
        (date?'<small>'+date+' 收盤</small>':''));
      card.insertBefore(pt,card.firstChild);
    }
    var scored=rows.map(function(r){return{n:nameOf(r),p:pctOf(r)}})
      .filter(function(x){return x.p!==null});
    if(scored.length>=2){
      var up=scored.filter(function(x){return x.p>0}).length;
      var dn=scored.filter(function(x){return x.p<0}).length;
      var flat=scored.length-up-dn;
      var best=scored.slice().sort(function(a,b){return b.p-a.p})[0];
      var worst=scored.slice().sort(function(a,b){return a.p-b.p})[0];
      var fmt=function(v){return (v>0?'+':'')+v.toFixed(2)+'%'};
      var br=el('div','tacd-breadth',
        '廣度：<span class="u">漲 '+up+'</span> · <span class="d">跌 '+dn+'</span>'+
        (flat?' · 平 '+flat:'')+
        '　最強 '+best.n+' <span class="'+(best.p>=0?'u':'d')+'">'+fmt(best.p)+'</span>'+
        '　最弱 '+worst.n+' <span class="'+(worst.p>=0?'u':'d')+'">'+fmt(worst.p)+'</span>');
      var meta=$('.tab-panel-meta',card);
      if(meta)meta.parentNode.insertBefore(br,meta.nextSibling);
      else card.appendChild(br);
    }
    if(panel.id==='tac-assets-panel-0')return;
    if(rows.length){
      var thead=el('div','tacd-thead',
        '<span>商品</span><span>走勢</span><span>收盤</span><span>漲跌</span>');
      var host=rows[0].parentNode;
      if(host.classList.contains('sector-list'))host.parentNode.insertBefore(thead,host);
      else host.insertBefore(thead,rows[0]);
    }
  });
  ['global-markets','industry-bonds-fx-commodities'].forEach(function(id){
    var sec=document.getElementById(id);if(!sec)return;
    var panels=$$('.tac-tab-panel',sec);if(!panels.length)return;
    var grid=el('div','tacd-mkt-grid');
    sec.insertBefore(grid,panels[0]);
    panels.forEach(function(p){move(p,grid)});
    if(id==='industry-bonds-fx-commodities'&&panels[0])
      setStyle(panels[0],'grid-column','1 / -1');
    if(id==='global-markets'&&panels[0])
      setStyle(panels[0],'grid-row','span 2');
  });
  $$('details.sector-collapse').forEach(function(d){
    state.opens.push({node:d,open:d.open});d.open=true;});

  /* ---- sector heatmap (skipped when too few verified sectors) ---- */
  var sectorRows=$$('.sector-row');
  if(sectorRows.length){
    var data=sectorRows.map(function(r){
      var a=$('.sector-label a',r),small=$('.sector-label small',r);
      var tick=small?(small.textContent.match(/[A-Z]{3,4}/)||[''])[0]:'';
      return{n:a?a.textContent.trim():'',t:tick,p:pctOf(r),href:a?a.href:'#'};})
      .filter(function(x){return x.p!==null&&x.n});
    if(data.length>=3){
      var heat=el('div','tacd-heat');
      data.forEach(function(x){
        var a=el('a','','<span class="hn">'+x.n+'</span><span class="ht">'+x.t+
          '</span><span class="hp">'+(x.p>0?'+':'')+x.p.toFixed(2)+'%</span>');
        a.href=x.href;a.target='_blank';a.rel='noopener';
        heat.appendChild(a);
        state.heatTiles.push({a:a,p:x.p});});
      var card=sectorRows[0].closest('article.card');
      var brEl=$('.tacd-breadth',card);
      if(brEl)brEl.parentNode.insertBefore(heat,brEl.nextSibling);
      else card.appendChild(heat);
      var note=el('p','tacd-heat-note',
        '類股熱力圖：色塊深淺＝單日漲跌幅（紅漲綠跌），點按開啟 Investing.com 報價頁；下方為完整明細。');
      heat.parentNode.insertBefore(note,heat.nextSibling);
      paintHeat();
    }
  }

  /* ---- deep analysis TOC ---- */
  var analysis=document.getElementById('market-analysis');
  if(analysis){
    var layers=$$('details.muse-layer',analysis);
    if(layers.length){
      var grid2=el('div','tacd-analysis-grid');
      var toc=el('aside','tacd-toc');
      var body=el('div','tacd-analysis-body');
      layers[0].parentNode.insertBefore(grid2,layers[0]);
      layers.forEach(function(d,i){
        var t=$('.muse-t',d);
        var btn=el('button','',t?t.textContent.trim():'第 '+(i+1)+' 點');
        btn.type='button';
        btn.addEventListener('click',function(){
          d.open=true;
          $$('button',toc).forEach(function(b){b.classList.remove('on')});
          btn.classList.add('on');
          d.scrollIntoView({behavior:'smooth',block:'start'});});
        toc.appendChild(btn);move(d,body);});
      grid2.appendChild(toc);grid2.appendChild(body);
    }
  }

  /* ---- news first item / calendar grid / earnings accordion grid ---- */
  $$('#news-scan article.card').forEach(function(a){
    var f=$('.newsitem',a);if(f)addClass(f,'tacd-news-first');});
  $$('#calendar .tac-tab-panel').forEach(function(panel){
    var evs=$$('.econ-event',panel);if(evs.length<2)return;
    var wrap=el('div','tacd-econ-grid');
    evs[0].parentNode.insertBefore(wrap,evs[0]);
    evs.forEach(function(e){move(e,wrap)});});
  var accs=$$('.earnings-accordion');
  if(accs.length){
    var groups=[];
    accs.forEach(function(a){
      var g=groups.filter(function(x){return x.p===a.parentNode})[0];
      if(!g){g={p:a.parentNode,items:[]};groups.push(g);}
      g.items.push(a);});
    groups.forEach(function(g){
      if(g.items.length<2)return;
      var wrap=el('div','tacd-acc-grid');
      g.p.insertBefore(wrap,g.items[0]);
      g.items.forEach(function(a){move(a,wrap)});});
  }

  state.titleStyles=$$('#sentiment .title, article.bluf .title').map(function(n){
    return{node:n,style:n.getAttribute('style')};});
  paintTitles();

  /* ---- active tab label marking (both themes) ---- */
  var markTabs=function(){
    $$('label.tacd-tab-on').forEach(function(l){l.classList.remove('tacd-tab-on')});
    $$('input[type="radio"]:checked').forEach(function(i){
      if(!i.id)return;
      var l=document.querySelector('label[for="'+i.id+'"]');
      if(l)l.classList.add('tacd-tab-on');});};
  markTabs();
  listen(document,'change',markTabs);

  /* Restructure changed section positions: let the sticky-nav script
     re-measure, and keep the page-top highlight on 總結. */
  window.dispatchEvent(new Event('resize'));
  if(window.scrollY<50){
    $$('nav.nav a[href^="#"]').forEach(function(a){
      a.classList.toggle('active',a.getAttribute('href')==='#overview');});
  }
}

function teardown(){
  if(!state)return;
  var s=state;state=null;
  s.listeners.forEach(function(l){
    l.target.removeEventListener(l.type,l.fn,l.opts);});
  s.opens.forEach(function(o){o.node.open=o.open;});
  (s.titleStyles||[]).forEach(function(t){
    if(t.style)t.node.setAttribute('style',t.style);
    else t.node.removeAttribute('style');});
  s.styles.slice().reverse().forEach(function(st){
    if(st.old)st.node.style.setProperty(st.prop,st.old,st.prio);
    else st.node.style.removeProperty(st.prop);});
  s.classes.forEach(function(c){c.node.classList.remove(c.cls);});
  $$('label.tacd-tab-on').forEach(function(l){l.classList.remove('tacd-tab-on')});
  s.moves.slice().reverse().forEach(function(m){
    if(!m.parent)return;
    if(m.next&&m.next.parentNode===m.parent)m.parent.insertBefore(m.node,m.next);
    else m.parent.appendChild(m.node);});
  s.created.slice().reverse().forEach(function(e){
    if(e.parentNode)e.parentNode.removeChild(e);});
  document.body.classList.remove('tacd-scrolled');
  window.dispatchEvent(new Event('resize'));
}

function sync(){if(MQ.matches)build();else teardown();}
if(MQ.addEventListener)MQ.addEventListener('change',sync);
else if(MQ.addListener)MQ.addListener(sync);
sync();
})();

/* ---- light/dark theme toggle (desktop only via CSS; choice persisted) ---- */
(function(){
'use strict';
var KEY='tac-desktop-theme';
var btn=document.getElementById('tac-theme-toggle');
var darkCss=document.getElementById('tac-desktop-dark-css');
function current(){
  return document.documentElement.getAttribute('data-tac-theme')==='dark'
    ?'dark':'light';}
function apply(theme,save){
  document.documentElement.setAttribute('data-tac-theme',theme);
  if(darkCss)darkCss.disabled=(theme!=='dark');
  if(btn){
    btn.textContent=theme==='dark'?'☀ 淺色':'◐ 深色';
    btn.setAttribute('aria-pressed',theme==='dark'?'true':'false');
    btn.setAttribute('aria-label',
      theme==='dark'?'切換為淺色主題':'切換為深色主題');
  }
  if(save){try{localStorage.setItem(KEY,theme);}catch(e){}}
  if(window.__tacdPaintHeat)window.__tacdPaintHeat();
  if(window.__tacdPaintTitles&&document.querySelector('.tacd-dash'))window.__tacdPaintTitles();
}
apply(current(),false);
if(btn)btn.addEventListener('click',function(){
  apply(current()==='dark'?'light':'dark',true);});
window.addEventListener('beforeprint',function(){
  if(darkCss)darkCss.disabled=true;});
window.addEventListener('afterprint',function(){
  if(darkCss)darkCss.disabled=(current()!=='dark');});
})();
"""

MUSE_DESKTOP_THEME_INIT = """<script id="tac-desktop-theme-init">
(function(){try{
  if(localStorage.getItem('tac-desktop-theme')==='dark'){
    document.documentElement.setAttribute('data-tac-theme','dark');
    var s=document.getElementById('tac-desktop-dark-css');
    if(s)s.disabled=false;
  }
}catch(e){}})();
</script>
"""


def apply_desktop_layout(soup):
    """Inject the >=1024px desktop layout, themes and toggle.

    The dark stylesheet ships disabled; the head init script enables it
    before first paint when the reader previously chose dark, so there
    is no light flash. The toggle button lives in the nav but is
    display:none below 1024px, keeping the phone layout untouched.
    """
    if soup.find(id="tac-desktop-css") is not None:
        return False
    head = soup.head
    body = soup.body
    if head is None or body is None:
        raise ValueError("desktop layout needs <head> and <body> elements")
    if soup.html is not None and not soup.html.get("data-tac-theme"):
        soup.html["data-tac-theme"] = "light"
    light_style = soup.new_tag("style", id="tac-desktop-css")
    light_style.string = MUSE_DESKTOP_CSS
    head.append(light_style)
    dark_style = soup.new_tag("style", id="tac-desktop-dark-css")
    dark_style["disabled"] = ""
    dark_style.string = MUSE_DESKTOP_DARK_CSS
    head.append(dark_style)
    fragment = BeautifulSoup(MUSE_DESKTOP_THEME_INIT, "html.parser")
    for node in list(fragment.contents):
        head.append(node.extract())
    nav = soup.select_one("nav.nav")
    if nav is not None and soup.find(id="tac-theme-toggle") is None:
        button = soup.new_tag("button", id="tac-theme-toggle", type="button")
        button["aria-label"] = "切換為深色主題"
        button["aria-pressed"] = "false"
        button.string = "◐ 深色"
        nav.append(button)
    script = soup.new_tag("script", id="tac-desktop-js")
    script.string = MUSE_DESKTOP_JS
    body.append(script)
    return True


# Seasonal accent themes (owner-approved 2026-12-17: Christmas v3
# refined prototype). A theme is a pure accent layer keyed to the
# REPORT date (not the build date, so a Monday edition produced on
# Saturday follows its report date): inside the window the masthead
# bokeh, glass-bauble garland, line-SVG icons, season pill, sidebar
# tree, eyebrow snowflakes and summary-card foil line are injected;
# outside the window nothing is injected and the output is identical
# to the non-seasonal build. Body text, tables, heatmap and the
# red-up/green-down semantics are never touched.
#
# Window forms (either or both may be used):
#   "annual_windows": [((start_month, start_day), (end_month, end_day))]
#       repeats every year; a window whose start is after its end
#       wraps across New Year, e.g. ((12, 28), (1, 3)).
#   "date_ranges": [("YYYY-MM-DD", "YYYY-MM-DD")]
#       explicit inclusive ranges, for lunar festivals whose dates
#       move each year; enter verified future years only.
#
# Future festivals (Lunar New Year red/gold lanterns, Mid-Autumn
# deep-blue/gold moon) reuse this mechanism with their own CSS/JS
# accent strings, but stay DISABLED until a prototype is approved:
# do not enable a theme whose visuals the owner has not seen, and do
# not guess lunar dates. Example shape (commented, not active):
#   {"key": "lunar-new-year", "label": "春節",
#    "date_ranges": [("<verified-start>", "<verified-end>")],
#    "css": MUSE_SEASONAL_LUNAR_NEW_YEAR_CSS,
#    "js": MUSE_SEASONAL_LUNAR_NEW_YEAR_JS},
MUSE_SEASONAL_CHRISTMAS_CSS = r"""/* TAC seasonal accent layer v3 — Christmas, refined (2026-12-17)
   Boutique-finance Christmas: hand-drawn inline SVG line icons (no emoji),
   glass-bauble garland, bokeh masthead, deep pine / burgundy / champagne gold.
   Palette: pine #1E4634 · burgundy #7A1F2B · champagne #C9A44C · cream #F3E9CF
   Body text, tables, heatmap, up/down colors untouched. Static, no animation. */

/* --- masthead: soft bokeh orbs + sparse pinpoints (header only) --- */
header.top{position:sticky;overflow:visible}
header.top::before{content:"";position:absolute;inset:0;pointer-events:none;z-index:0;
  background-image:
    radial-gradient(circle,rgba(234,217,164,.16) 0,rgba(234,217,164,.05) 42%,transparent 68%),
    radial-gradient(circle,rgba(201,164,76,.13) 0,rgba(201,164,76,.04) 45%,transparent 70%),
    radial-gradient(circle,rgba(243,233,207,.10) 0,transparent 65%),
    radial-gradient(circle,rgba(122,31,43,.20) 0,transparent 68%),
    radial-gradient(circle,rgba(46,107,79,.22) 0,transparent 68%),
    radial-gradient(circle,rgba(255,255,255,.85) 1px,transparent 1.8px),
    radial-gradient(circle,rgba(234,217,164,.8) .9px,transparent 1.7px),
    radial-gradient(circle,rgba(255,255,255,.5) .8px,transparent 1.5px);
  background-size:150px 150px,110px 110px,190px 190px,130px 130px,170px 170px,
                  311px 173px,419px 211px,263px 149px;
  background-position:6% -70px,38% -46px,64% -92px,84% -58px,22% -80px,
                      40px 18px,150px 44px,90px 66px;
  background-repeat:no-repeat,no-repeat,no-repeat,no-repeat,no-repeat,
                    repeat,repeat,repeat}
html[data-tac-theme="dark"] header.top::before{opacity:1}
header.top>*{position:relative;z-index:1}

/* fine-line snowflake SVGs scattered on the masthead (injected by JS) */
.season-flake{position:absolute;z-index:0;pointer-events:none;line-height:0;user-select:none;
  color:rgba(243,233,207,.75)}
.season-flake.gold{color:rgba(201,164,76,.85)}
.season-flake svg{display:block}

/* --- garland: pine-needle band + glass baubles with brass sockets --- */
header.top::after{content:"";position:absolute;left:0;right:0;bottom:-13px;height:26px;z-index:6;pointer-events:none;
  background-image:
    /* specular highlights on each bauble */
    radial-gradient(circle at 20px 15px,rgba(255,255,255,.95) 0 1.2px,transparent 2.2px),
    radial-gradient(circle at 64px 15px,rgba(255,252,240,.95) 0 1.2px,transparent 2.2px),
    radial-gradient(circle at 108px 15px,rgba(255,255,255,.9) 0 1.2px,transparent 2.2px),
    /* brass sockets */
    linear-gradient(180deg,#e3c87e,#8a6d2f),
    linear-gradient(180deg,#e3c87e,#8a6d2f),
    linear-gradient(180deg,#e3c87e,#8a6d2f),
    /* glass bauble bodies: burgundy / champagne / pine */
    radial-gradient(circle at 22px 18px,#b04a58 0,#7A1F2B 3.6px,#47101a 5.2px,transparent 5.9px),
    radial-gradient(circle at 66px 18px,#eed9a0 0,#C9A44C 3.6px,#7d5f24 5.2px,transparent 5.9px),
    radial-gradient(circle at 110px 18px,#4d8a68 0,#1E4634 3.6px,#0e271c 5.2px,transparent 5.9px),
    /* soft halos */
    radial-gradient(circle at 22px 18px,rgba(122,31,43,.30) 0,transparent 10px),
    radial-gradient(circle at 66px 18px,rgba(201,164,76,.30) 0,transparent 10px),
    radial-gradient(circle at 110px 18px,rgba(30,70,52,.34) 0,transparent 10px),
    /* pine-needle texture band */
    repeating-linear-gradient(102deg,rgba(30,70,52,.95) 0 2px,rgba(62,116,86,.9) 2px 3px,transparent 3px 6px),
    repeating-linear-gradient(78deg,rgba(20,48,36,.9) 0 2px,transparent 2px 6px),
    /* branch stem + gold hairline */
    linear-gradient(180deg,transparent 5px,#143024 5px,#143024 7px,transparent 7px),
    linear-gradient(90deg,#7A1F2B,#C9A44C 50%,#1E4634);
  background-size:132px 26px,132px 26px,132px 26px,
                  4px 5px,4px 5px,4px 5px,
                  132px 26px,132px 26px,132px 26px,
                  132px 26px,132px 26px,132px 26px,
                  100% 8px,100% 8px,100% 26px,100% 2px;
  background-position:0 0,0 0,0 0,
                      20px 8px,64px 8px,108px 8px,
                      0 0,0 0,0 0,0 0,0 0,0 0,
                      0 2px,0 2px,0 0,0 0;
  background-repeat:repeat-x,repeat-x,repeat-x,
                    repeat-x,repeat-x,repeat-x,
                    repeat-x,repeat-x,repeat-x,
                    repeat-x,repeat-x,repeat-x,
                    no-repeat,no-repeat,no-repeat,no-repeat}
html[data-tac-theme="dark"] header.top::after{
  filter:drop-shadow(0 3px 6px rgba(201,164,76,.28))}

/* --- logo marks: gold star + line tree (inline SVG) --- */
.season-logo-ico{display:inline-flex;align-items:center;gap:2px;margin-left:.18em;
  vertical-align:-.08em;line-height:0}
.season-logo-ico .ico-star{color:#E3C87E}
.season-logo-ico .ico-tree{color:#7FB894}

/* --- season pill: boutique label, deep pine + gold hairline --- */
.tacd-meta span.season-pill{display:inline-flex;align-items:center;gap:7px;
  border:1px solid rgba(201,164,76,.8)!important;border-radius:999px;
  background:linear-gradient(180deg,#26543f,#1E4634);color:#F3E9CF!important;
  font-weight:600;letter-spacing:.1em;padding:3px 13px 3px 10px;
  box-shadow:inset 0 1px 0 rgba(243,233,207,.18),0 1px 6px rgba(20,48,36,.35)}
.tacd-meta span.season-pill b{color:#E3C87E!important;font-weight:700;letter-spacing:.14em;
  text-transform:uppercase;font-size:.92em}
.tacd-meta span.season-pill .ico-tree{color:#E3C87E;line-height:0;display:inline-flex}

/* --- desktop: eyebrows, summary card, sidebar tree --- */
@media (min-width:1024px){
  header.top{border-bottom-color:transparent!important}
  html[data-tac-theme] body main#overview.wrap p.tacd-eyebrow,html[data-tac-theme] body p.tacd-eyebrow{color:#7A1F2B!important;display:flex;align-items:center;gap:8px}
  .season-eyebrow-ico{display:inline-flex;line-height:0;color:#C9A44C;flex:none}
  html[data-tac-theme="dark"] body main#overview.wrap p.tacd-eyebrow,html[data-tac-theme="dark"] body p.tacd-eyebrow{color:#D9A05B!important}
  article.bluf{position:relative;border-top-color:transparent!important;overflow:hidden}
  article.bluf::before{content:"";position:absolute;top:-1px;left:-1px;right:-1px;height:3px;
    border-radius:6px 6px 0 0;pointer-events:none;z-index:2;
    background:linear-gradient(90deg,#7A1F2B,#C9A44C 34%,#EAD9A4 50%,#C9A44C 66%,#1E4634)}
  .season-bluf-mark{position:absolute;top:16px;right:22px;line-height:0;pointer-events:none;
    color:rgba(122,31,43,.13);z-index:0}
  html[data-tac-theme="dark"] .season-bluf-mark{color:rgba(201,164,76,.16)}
  .season-pill-mobile{display:none!important}
  .season-side-tree{margin-top:auto;text-align:center;padding:16px 10px 6px;pointer-events:none}
  .season-side-tree .rule{height:1px;margin:0 18px 12px;
    background:linear-gradient(90deg,transparent,rgba(201,164,76,.65),transparent)}
  .season-side-tree .tree{line-height:0;color:#C9A44C;display:flex;justify-content:center}
  .season-side-tree .greet{font-size:10px;font-weight:700;letter-spacing:.34em;text-indent:.34em;
    color:#C9A44C;margin-top:9px;text-transform:uppercase}
  .season-side-tree .sub{font-size:10px;letter-spacing:.22em;text-indent:.22em;
    color:rgba(243,233,207,.55);margin-top:4px}
}

/* --- mobile: same components, smaller; layout untouched --- */
@media (max-width:1023.98px){
  .season-flake{display:none}
  .season-pill-mobile{display:inline-flex;align-items:center;gap:5px;margin-left:8px;vertical-align:2px;
    font-size:11px;font-weight:700;letter-spacing:.12em;color:#F3E9CF;
    border:1px solid rgba(201,164,76,.8);border-radius:999px;padding:2px 10px 2px 8px;
    background:linear-gradient(180deg,#26543f,#1E4634);
    box-shadow:inset 0 1px 0 rgba(243,233,207,.18);white-space:nowrap}
  .season-pill-mobile .ico-tree{color:#E3C87E;line-height:0;display:inline-flex}
  .season-side-tree{display:none!important}
  .season-bluf-mark{display:none!important}
}

/* print: decorations off, label stays */
@media print{
  header.top::before,header.top::after,.season-flake,.season-side-tree,
  .season-bluf-mark{display:none!important}
}"""

MUSE_SEASONAL_CHRISTMAS_JS = r"""/* TAC seasonal accent v3 — Christmas, refined: hand-drawn SVG line icons, no emoji. */
(function () {
  var NS = 'http://www.w3.org/2000/svg';
  function svg(w, h, viewBox, inner) {
    return '<svg width="' + w + '" height="' + h + '" viewBox="' + viewBox +
      '" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" ' +
      'stroke-linejoin="round" aria-hidden="true" focusable="false">' + inner + '</svg>';
  }
  /* geometric tiered tree with star top + ornament dots */
  function treeIcon(size, ornaments) {
    var h = Math.round(size * 1.22);
    var inner =
      '<path d="M12 1.6l.9 1.9 2.1.3-1.5 1.5.35 2.1L12 6.4l-1.85 1 .35-2.1L9 3.8l2.1-.3z" ' +
        'fill="currentColor" stroke="none"/>' +
      '<path d="M12 7.5L16.5 13H7.5z"/>' +
      '<path d="M12 11L18.5 17.5h-13z"/>' +
      '<path d="M12 14.8L20.5 22.5h-17z"/>' +
      '<path d="M12 22.5v3"/>' +
      '<path d="M8.8 26.5h6.4"/>';
    if (ornaments) {
      inner += '<circle cx="12" cy="11.6" r=".85" fill="#B04A58" stroke="none"/>' +
        '<circle cx="9.6" cy="15.8" r=".85" fill="#E3C87E" stroke="none"/>' +
        '<circle cx="14.6" cy="15.8" r=".85" fill="#B04A58" stroke="none"/>' +
        '<circle cx="8.2" cy="20.4" r=".85" fill="#E3C87E" stroke="none"/>' +
        '<circle cx="12" cy="19.6" r=".85" fill="#B04A58" stroke="none"/>' +
        '<circle cx="15.9" cy="20.4" r=".85" fill="#E3C87E" stroke="none"/>';
    }
    return svg(size, h, '0 0 24 28', inner);
  }
  /* four-point star sparkle */
  function starIcon(size) {
    return svg(size, size, '0 0 24 24',
      '<path d="M12 2c.7 5.2 2 8.4 4 10-2 1.6-3.3 4.8-4 10-.7-5.2-2-8.4-4-10 2-1.6 3.3-4.8 4-10z" ' +
      'fill="currentColor" stroke="none"/>');
  }
  /* fine-line six-arm snowflake */
  function snowIcon(size) {
    var arm = '<path d="M12 2.5v19M12 5.5L9.6 3.4M12 5.5l2.4-2.1M12 18.5l-2.4 2.1M12 18.5l2.4 2.1"/>';
    return svg(size, size, '0 0 24 24',
      '<g>' + arm + '</g>' +
      '<g transform="rotate(60 12 12)">' + arm + '</g>' +
      '<g transform="rotate(120 12 12)">' + arm + '</g>' +
      '<circle cx="12" cy="12" r="1.1"/>');
  }

  function addLogo() {
    var logo = document.querySelector('.logo');
    if (!logo || logo.querySelector('.season-logo-ico')) return;
    var wrap = document.createElement('span');
    wrap.className = 'season-logo-ico';
    wrap.setAttribute('aria-hidden', 'true');
    wrap.innerHTML = '<span class="ico-star">' + starIcon(15) + '</span>' +
      '<span class="ico-tree">' + treeIcon(17, false) + '</span>';
    var i = logo.querySelector('i');
    var anchor = i && i.nextSibling ? i.nextSibling : null;
    logo.insertBefore(wrap, anchor);
    var pill = document.createElement('span');
    pill.className = 'season-pill-mobile';
    pill.innerHTML = '<span class="ico-tree">' + treeIcon(11, false) + '</span>聖誕週';
    logo.appendChild(pill);
  }
  function addFlakes() {
    var header = document.querySelector('header.top');
    if (!header || header.querySelector('.season-flake')) return;
    var spots = [
      { l: '33%', t: '12px', s: 17, g: false, o: .8, r: 12 },
      { l: '52%', t: '40px', s: 12, g: true, o: .75, r: -8 },
      { l: '66%', t: '9px', s: 20, g: false, o: .65, r: 24 },
      { l: '81%', t: '38px', s: 13, g: true, o: .8, r: 6 },
      { l: '93%', t: '12px', s: 16, g: false, o: .7, r: -16 }
    ];
    spots.forEach(function (p) {
      var f = document.createElement('span');
      f.className = 'season-flake' + (p.g ? ' gold' : '');
      f.setAttribute('aria-hidden', 'true');
      f.innerHTML = snowIcon(p.s);
      f.style.left = p.l; f.style.top = p.t;
      f.style.opacity = p.o;
      f.style.transform = 'rotate(' + p.r + 'deg)';
      header.appendChild(f);
    });
  }
  function addPill() {
    var meta = document.querySelector('.tacd-meta');
    if (!meta) return false;
    if (!meta.querySelector('.season-pill')) {
      var s = document.createElement('span');
      s.className = 'season-pill';
      s.innerHTML = '<span class="ico-tree">' + treeIcon(12, false) + '</span>' +
        '聖誕週 <b>Merry Christmas</b> · 美股聖誕休市';
      meta.appendChild(s);
    }
    return true;
  }
  function addSideTree() {
    var side = document.querySelector('.tac-side-tools');
    if (!side) return false;
    if (!side.querySelector('.season-side-tree')) {
      var d = document.createElement('div');
      d.className = 'season-side-tree';
      d.setAttribute('aria-hidden', 'true');
      d.innerHTML = '<div class="rule"></div>' +
        '<div class="tree">' + treeIcon(46, true) + '</div>' +
        '<div class="greet">Merry Christmas</div>' +
        '<div class="sub">聖 誕 快 樂</div>';
      var foot = side.querySelector('.tac-side-foot');
      if (foot) side.insertBefore(d, foot); else side.appendChild(d);
    }
    return true;
  }
  function addEyebrows() {
    var ok = true;
    document.querySelectorAll('p.tacd-eyebrow').forEach(function (e) {
      if (!e.querySelector('.season-eyebrow-ico')) {
        var s = document.createElement('span');
        s.className = 'season-eyebrow-ico';
        s.setAttribute('aria-hidden', 'true');
        s.innerHTML = snowIcon(12);
        e.insertBefore(s, e.firstChild);
      }
    });
    return ok;
  }
  function addBlufMark() {
    var bluf = document.querySelector('article.bluf');
    if (!bluf) return false;
    if (!bluf.querySelector('.season-bluf-mark')) {
      var m = document.createElement('span');
      m.className = 'season-bluf-mark';
      m.setAttribute('aria-hidden', 'true');
      m.innerHTML = snowIcon(56);
      bluf.appendChild(m);
    }
    return true;
  }
  function refresh() {
    addLogo(); addFlakes();
    addPill(); addSideTree(); addEyebrows(); addBlufMark();
  }
  function init() {
    refresh();
    var n = 0;
    var t = setInterval(function () {
      var ok = addPill() & addSideTree() & addEyebrows() & addBlufMark();
      if ((ok && n > 4) || ++n > 40) clearInterval(t);
    }, 150);
    /* The desktop layout rebuilds its meta row when the viewport
       crosses 1024px, which drops the season pill; re-add the accent
       components after a resize settles. All adders are idempotent. */
    var rt = null;
    window.addEventListener('resize', function () {
      clearTimeout(rt);
      rt = setTimeout(refresh, 450);
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();"""

SEASONAL_THEMES = (
    {
        "key": "christmas",
        "label": "聖誕週",
        # Report dates 12/18-12/25 inclusive, every year; the 12/26
        # edition (or the next published edition) is back to normal
        # automatically, no manual removal.
        "annual_windows": [((12, 18), (12, 25))],
        "date_ranges": [],
        "css": MUSE_SEASONAL_CHRISTMAS_CSS,
        "js": MUSE_SEASONAL_CHRISTMAS_JS,
    },
)


def _seasonal_theme_for(report_date):
    """Return the seasonal theme active on report_date (a date), or None."""
    md = (report_date.month, report_date.day)
    for theme in SEASONAL_THEMES:
        for start, end in theme.get("annual_windows", []):
            if start <= end:
                if start <= md <= end:
                    return theme
            elif md >= start or md <= end:  # window wraps across New Year
                return theme
        for start_iso, end_iso in theme.get("date_ranges", []):
            if start_iso <= report_date.isoformat() <= end_iso:
                return theme
    return None


def apply_seasonal_theme(soup, report_date):
    """Inject the seasonal accent layer when report_date is in a window.

    Outside every window this is a no-op and the rendered page carries
    no seasonal class, element or attribute. The publish conversion
    (to_release_html) intentionally keeps these components: the formal
    edition of a seasonal report keeps its decorations.
    """
    theme = _seasonal_theme_for(report_date)
    if theme is None:
        return None
    if soup.find(id="tac-seasonal-css") is not None:
        return theme["key"]
    head = soup.head
    body = soup.body
    if head is None or body is None:
        raise ValueError("seasonal theme needs <head> and <body> elements")
    if soup.html is not None:
        soup.html["data-tac-season"] = theme["key"]
    style = soup.new_tag("style", id="tac-seasonal-css")
    style.string = theme["css"]
    head.append(style)
    script = soup.new_tag("script", id="tac-seasonal-js")
    script.string = theme["js"]
    body.append(script)
    return theme["key"]


def to_release_html(html):
    """Convert an approved review page to the formal homepage version.

    Publication transformation (owner decision 2026-12-17): changing only the
    status label is not enough. The review badge (.top-warning), the internal
    data-sync warning, the sidebar review line, the footer review wording and
    any sparkline footnote must all be removed/converted, so the formal page
    contains no 審核版 / 正式首頁尚未更新 residue. The review preview itself
    keeps its badge so it stays identifiable as a review version.
    """
    html = re.sub(r'<span class="top-warning">.*?</span>', '', html, count=1, flags=re.S)
    html = re.sub(r'<div class="data-sync-warning"[^>]*>.*?</div>\n?', '', html, count=1, flags=re.S)
    html = re.sub(r'<div class="spark-note">.*?</div>', '', html, flags=re.S)
    html = html.replace('Main 審核版｜正式首頁尚未更新', '正式版')
    html = html.replace('週一審核版', '週一正式版').replace('週二至週五審核版', '週二至週五正式版')
    html = html.replace('；本頁為 Main 專用審核版，正式首頁尚未更新；正式發布須經使用者明確核准。', '。')
    html = html.replace('審核版｜行情資料基準', '正式版｜行情資料基準')
    html = html.replace('審核版', '正式版')  # comments/metadata residue
    # Toolbar home link: review sits in preview/main/, homepage at root.
    html = html.replace('href="../../index.html"><span class="tac-side-icon">📰</span>',
                        'href="index.html"><span class="tac-side-icon">📰</span>')
    return html

def reject_cfd_cash_index_quotes(data):
    """Prevent an explicitly identified CFD index series from rendering as a cash-index close."""
    rejected = []
    for name, record in data.get("global_markets", {}).items():
        if not isinstance(record, dict):
            continue
        source = record.get("source") if isinstance(record.get("source"), dict) else {}
        quote_type = str(source.get("quote_type") or "").strip().lower()
        if quote_type in {"cfd_index_reference_series", "cfd_cash_index_proxy"}:
            prior = {
                key: record.get(key)
                for key in ("display", "change_display", "source_name", "source_url")
                if record.get(key) not in (None, "")
            }
            if prior:
                record["rejected_reference"] = {
                    **(record.get("rejected_reference") or {}),
                    **prior,
                    "reason": "CFD reference series is not an eligible cash-index close",
                }
            record["display"] = "待核實"
            record["change_display"] = "待核實"
            record["qa_status"] = "cfd_index_reference_rejected"
            rejected.append(name)
    return rejected

def set_text(node, value):
    """Replace a plain leaf-text slot only; fail closed rather than erase nested mother DOM."""
    if node is None:
        raise ValueError("set_text target node is missing")
    if any(getattr(child, "name", None) for child in node.contents):
        raise ValueError(
            f"set_text refused to erase child elements in <{node.name}>; update an approved leaf text slot"
        )
    node.clear()
    node.append(str(value))

def set_text_preserving_child_elements(node, value):
    """Update an existing text slot; never add or remove source-link DOM."""
    if node is None:
        raise ValueError("text container is missing")
    text_nodes = [
        child for child in node.contents
        if isinstance(child, NavigableString) and str(child).strip()
    ]
    if text_nodes:
        text_nodes[0].replace_with(str(value))
        return True
    # Some source disclosures contain only anchors. Do not invent a new text
    # node or overwrite link labels; leave those mother-owned links untouched.
    for candidate in node.descendants:
        if not isinstance(candidate, NavigableString) or not str(candidate).strip():
            continue
        parent = candidate.parent
        inside_link = False
        while parent is not None and parent is not node:
            if getattr(parent, "name", None) == "a":
                inside_link = True
                break
            parent = parent.parent
        if not inside_link:
            candidate.replace_with(str(value))
            return True
    return False


def update_earnings_calendar_source_note(earnings_section, data, monday):
    """Refresh the Monday-only mother source note; weekday mother has no such slot."""
    earnings_card = earnings_section.select_one(":scope > article.calendar-card")
    source_notes = earnings_card.find_all("div", class_="source", recursive=False) if earnings_card else []
    if not monday:
        if source_notes:
            raise ValueError("weekday earnings mother unexpectedly contains a Monday-only direct source note")
        return
    if len(source_notes) < 2:
        raise ValueError("Monday earnings calendar mother source note missing")
    source_note = source_notes[-1]
    stale_source_link = source_note.find("a")
    if stale_source_link is not None:
        stale_source_link["hidden"] = "hidden"
        stale_source_link.attrs.pop("href", None)
    set_text_preserving_child_elements(
        source_note,
        f"本週財報期間：{data['earnings']['week_start']}～{data['earnings']['week_end']}（{data['earnings']['week_id']}）。各公司發布時間、預估與來源以個別財報卡所列資料為準；無可驗證共識者不填入數值。",
    )


def set_calendar_status_heading(heading, text, status_key):
    """Update the existing badge text slot while preserving its mother-owned wrapper."""
    if heading is None:
        raise ValueError("calendar status heading missing")
    badge = heading.select_one(".earnings-badge")
    if badge is not None:
        set_text(badge, text)
        badge["class"] = ["earnings-badge", status_key]
    else:
        set_text(heading, text)
    heading["class"] = ["calendar-status-heading", status_key]

def update_contract_link_label(label_link, contract_label, source_meta, instrument_url=None, instrument_key=None, display_name=None):
    """Keep the visible product name short; full contract/month belongs in source details only."""
    if label_link is None:
        return False
    base_label = str(display_name or label_link.get_text(" ", strip=True).split("（", 1)[0]).strip()
    set_text(label_link, base_label)
    target_url = instrument_url or source_meta.get("url", "")
    if not str(target_url).startswith("https://hk.investing.com/"):
        raise ValueError("commodity instrument link must target the corresponding Investing.com HK page")
    expected_paths = {
        "WTI原油期貨": "crude-oil-historical-data",
        "Brent原油期貨": "brent-oil-historical-data",
        "黃金期貨GC": "gold-historical-data",
        "白銀期貨SI": "silver-historical-data",
    }
    normalized_key = "".join(str(instrument_key or base_label).split())
    expected_path = expected_paths.get(normalized_key)
    if expected_path and expected_path not in str(target_url):
        raise ValueError(f"{base_label}: Investing.com link does not match the instrument history page")
    label_link["href"] = target_url
    label_link["target"] = "_blank"
    label_link["rel"] = "noopener"
    return True


def parse_taipei_local_datetime(value, field_name):
    """Parse a date/time as Asia/Taipei; naive values are defined as Taipei-local."""
    raw = str(value or "").strip()
    if not raw:
        raise ValueError(f"{field_name} is required for calendar classification")
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} is not a valid ISO date/time: {raw}") from exc
    taipei = timezone(timedelta(hours=8))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=taipei)
    else:
        parsed = parsed.astimezone(taipei)
    return parsed.replace(tzinfo=None)


def has_release_status_evidence(item):
    """Only dedicated publication-status/actual sources count; schedule URLs do not."""
    for key in ("report_layer_status_source", "status_source", "actual_source"):
        source = item.get(key)
        if isinstance(source, dict) and str(source.get("url") or "").startswith("https://"):
            return True
    for key in ("report_layer_status_source_url", "status_source_url", "actual_source_url"):
        if str(item.get(key) or "").startswith("https://"):
            return True
    return False


def calendar_actual_display(item, report_cutoff):
    """Render publication uncertainty honestly without inventing an actual value."""
    state = item.get("_calendar_publication_state", "scheduled")
    if state == "released":
        return item.get("actual") or "已公布；實際值待核實"
    if state == "cancelled":
        return "已取消"
    if state == "postponed":
        return "已延期；改期資訊待核實"
    if state == "pending_verification":
        return (
            "公告已發布；實際值待核實"
            if has_release_status_evidence(item)
            else "公布狀態待核實"
        )
    if item.get("status") == "pending_verification":
        return "公布狀態待核實"
    return f"尚未公布（資料截點 {report_cutoff}）"


def classify_calendar_group(item, report_iso, report_cutoff):
    """Classify by Taiwan-local date/cutoff while keeping unverified status unpromoted."""
    status = str(item.get("status") or item.get("status_in_db") or "").lower()
    event_text = str(item.get("event_date") or item.get("date") or "")
    event_dt = parse_taipei_local_datetime(event_text, "calendar event_date")
    cutoff_dt = parse_taipei_local_datetime(report_cutoff, "report_cutoff_taipei")
    report_day = datetime.strptime(str(report_iso)[:10], "%Y-%m-%d").date()
    event_day = event_dt.date()
    # A date-only event_date (e.g. US earnings dated 2026-12-17 with only a
    # before/after-market session) has no real clock time: parsing yields
    # Taipei midnight, which must never be treated as the release time.
    # US same-day earnings release Taipei evening/next morning, so they are
    # "today", not "published", unless a real timestamp proves otherwise.
    has_clock_time = bool(re.search(r"[T ]\d{1,2}:\d{2}", event_text))
    time_known = item.get("time_known") is True and has_clock_time

    if status in ("released", "published", "completed"):
        state = "released"
    elif status == "postponed":
        state = "postponed"
    elif status in ("cancelled", "canceled"):
        state = "cancelled"
    elif status == "pending_verification":
        state = (
            "pending_verification"
            if event_day < report_day or (event_day == report_day and time_known and event_dt <= cutoff_dt)
            else "scheduled"
        )
    elif event_day < report_day or (event_day == report_day and time_known and event_dt <= cutoff_dt):
        # A scheduled time has elapsed, but no verified publication status exists.
        state = "pending_verification"
    else:
        state = "scheduled"
    item["_calendar_publication_state"] = state

    if state == "released":
        return "published"
    if state in ("postponed", "cancelled"):
        return "upcoming"
    if event_day < report_day:
        return "published"
    if event_day == report_day:
        if time_known and event_dt <= cutoff_dt:
            return "published"
        return "today"
    return "upcoming"


def validate_calendar_group_order(panel, label):
    groups = panel.select(":scope > .calendar-status-group")
    if len(groups) != 3:
        raise ValueError(f"{label}: expected exactly three mother status groups, got {len(groups)}")
    actual = []
    for group in groups:
        heading = group.select_one(".calendar-status-heading")
        classes = set(heading.get("class", [])) if heading else set()
        key = next((name for name in ("today", "upcoming", "published") if name in classes), None)
        actual.append(key)
    if actual != ["today", "upcoming", "published"]:
        raise ValueError(f"{label}: mother tab order changed or duplicated: {actual}")
    return True


def reset_calendar_listing(listing, card_class, empty_text, has_items):
    """Remove stale prototype cards and stale empty-state copy while preserving the mother list wrapper."""
    if listing is None:
        raise ValueError("calendar list wrapper missing")
    for child in list(listing.contents):
        if isinstance(child, NavigableString):
            child.extract()
        elif getattr(child, "name", None) == "details" and card_class in child.get("class", []):
            child.decompose()
        else:
            raise ValueError(f"unexpected child in mother calendar list: <{getattr(child, 'name', None)}>")
    if not has_items:
        listing.append(empty_text)


def apply_earnings_star_style(card, item):
    """Match the cloned card's star-level classes to its actual TAC star rating."""
    stars = int(item.get("stars") or 0)
    company = card.select_one(".earnings-company-name")
    if company is None:
        raise ValueError("earnings company name slot missing")
    card_classes = [c for c in card.get("class", []) if c != "five-star-earnings"]
    company_classes = [c for c in company.get("class", []) if c != "five-star-company"]
    if stars >= 5:
        card_classes.append("five-star-earnings")
        company_classes.append("five-star-company")
    card["class"] = card_classes
    company["class"] = company_classes


SUMMARY_HEADING_LABELS = {"總結", "摘要", "市場情緒", "Summary", "Market Summary"}

def apply_consensus_projection(data, projection, calendar_source):
    """Attach SHA-pinned TAC-observed consensus references to upcoming cards only."""
    if projection.get("calendar_blob_sha") != calendar_source["current"]["blob_sha"]:
        raise ValueError("W47 consensus projection does not match the authoritative main calendar blob SHA")
    if projection.get("branch_scope") != "main":
        raise ValueError("consensus projection is not from main")
    if data.get("earnings", {}).get("week_id") != projection.get("week_id", "2026-W47"):
        raise ValueError("consensus projection week does not match report earnings week")
    by_id = {x.get("id"): x for x in data.get("earnings", {}).get("events", [])}
    applied = 0
    for row in projection.get("records", []):
        target = by_id.get(row.get("event_id"))
        if target is None or target.get("event_date") != row.get("event_date"):
            raise ValueError(f"consensus projection event identity mismatch: {row.get('ticker')}")
        released = target.get("status") in ("released", "published", "completed")
        if released and any(target.get(key) not in (None, "") for key in ("eps_estimate", "revenue_estimate")):
            raise ValueError(f"refusing to overwrite existing post-release consensus fields: {row.get('ticker')}")
        actual_before = {
            key: target.get(key)
            for key in ("eps_actual", "revenue_actual", "actual", "financial_judgment")
        }
        target.update({
            "eps_estimate": row.get("eps_estimate"),
            "eps_estimate_display": row.get("eps_estimate_display"),
            "eps_estimate_currency": row.get("eps_currency"),
            "eps_estimate_period": row.get("reporting_period"),
            "eps_estimate_basis_code": None,
            "eps_analyst_count": row.get("eps_analyst_count"),
            "eps_evidence_label": row.get("eps_evidence_label"),
            "eps_basis_display": row.get("eps_basis_display"),
            "eps_methodology": row.get("eps_methodology"),
            "revenue_estimate": row.get("revenue_estimate"),
            "revenue_estimate_display": row.get("revenue_estimate_display"),
            "revenue_estimate_currency": row.get("revenue_currency"),
            "revenue_estimate_unit": row.get("revenue_unit"),
            "revenue_estimate_period": row.get("reporting_period"),
            "revenue_estimate_basis_code": None,
            "revenue_analyst_count": row.get("revenue_analyst_count"),
            "revenue_evidence_label": row.get("revenue_evidence_label"),
            "revenue_basis_display": row.get("revenue_basis_display"),
            "consensus_source_url": row.get("eps_source_url") or row.get("source_url"),
            "consensus_source_name": row.get("eps_source_name") or row.get("source_name"),
            "eps_consensus_source_url": row.get("eps_source_url") or row.get("source_url"),
            "eps_consensus_source_name": row.get("eps_source_name") or row.get("source_name"),
            "revenue_consensus_source_url": row.get("revenue_source_url") or row.get("source_url"),
            "revenue_consensus_source_name": row.get("revenue_source_name") or row.get("source_name"),
            "consensus_observed_at": row.get("eps_snapshot", {}).get("observed_at"),
            "eps_consensus_observed_at": row.get("eps_snapshot", {}).get("observed_at"),
            "revenue_consensus_observed_at": row.get("revenue_snapshot", {}).get("observed_at"),
        })
        if target.get("eps_estimate") != row.get("eps_estimate") or target.get("revenue_estimate") != row.get("revenue_estimate"):
            raise ValueError(f"consensus projection assignment failed for {row.get('ticker')}")
        if any(target.get(key) != value for key, value in actual_before.items()):
            raise ValueError(f"consensus projection changed actual-result fields for {row.get('ticker')}")
        applied += 1
    if applied != len(projection.get("records", [])):
        raise ValueError("consensus projection did not apply every record")
    print(f"PASS: applied TAC-observed consensus projection to {applied} W47 earnings cards")
    return data


def validate_summary_title(value):
    """Require the black h1 slot to contain a concise market-takeaway, not a section label."""
    raw = str(value or "")
    if "｜" in raw or "\n" in raw or "\r" in raw:
        raise ValueError("summary_title must be a single line without body separators")
    title = " ".join(raw.split())
    if not title:
        raise ValueError("summary_title is required: black summary h1 must contain yesterday's one-line market takeaway")
    if title.casefold() in {x.casefold() for x in SUMMARY_HEADING_LABELS}:
        raise ValueError(f"summary_title is a generic section label ({title!r}); provide a one-line market takeaway")
    if len(title) < 8 or len(title) > 36:
        raise ValueError(f"summary_title must be a concise 8–36 character market takeaway; got {len(title)}")
    return title


def remove_visible_sources_from_summary(node):
    """Remove source-only disclosures/links from the summary card, never from other sections."""
    for element in node.select(
        "details.source-details, details.market-analysis-source-details, "
        "p.market-analysis-sources, .summary-source, .summary-sources, .source, .source-list"
    ):
        element.decompose()
    for link in node.select("a"):
        link.decompose()
    if "資料來源" in node.get_text(" ", strip=True):
        raise ValueError("summary card still contains visible source disclosure")
    return {"visible_sources": False}


def populate_summary_points_preserving_dom(node, points):
    """Update provided summary points in the mother DOM and remove unused trailing slots."""
    if not isinstance(points, list) or not points:
        raise ValueError("summary_points must be a non-empty list aligned to the mother template")
    labels = node.find_all(["b", "strong"], recursive=False)
    if len(points) > len(labels):
        raise ValueError(
            f"summary_points count {len(points)} exceeds mother template slots {len(labels)}"
        )
    for index, point in enumerate(points):
        label = labels[index]
        if not isinstance(point, dict) or not str(point.get("label", "")).strip() or not str(point.get("text", "")).strip():
            raise ValueError(f"summary_points[{index}] requires non-empty label and text")
        # The separator belongs to the bold subheading, matching the approved
        # editorial format: **標題 ｜ **正文. Repeated runs replace, never duplicate it.
        label.string = str(point["label"]).strip() + " ｜ "
        content = label.next_sibling
        if getattr(content, "name", None) == "br":
            content = content.next_sibling
        while isinstance(content, NavigableString) and not str(content).strip():
            content = content.next_sibling
        if not isinstance(content, NavigableString):
            raise ValueError(f"summary_points[{index}] mother paragraph is missing its original text slot")
        content.replace_with(str(point["text"]).strip())

    # A shorter summary is valid: remove unused trailing mother-owned label,
    # paragraph text and separator without inventing filler observations.
    for label in labels[len(points):]:
        content = label.next_sibling
        if getattr(content, "name", None) == "br":
            content = content.next_sibling
        while isinstance(content, NavigableString) and not str(content).strip():
            content = content.next_sibling
        separator = content.next_sibling if isinstance(content, NavigableString) else None
        if isinstance(content, NavigableString):
            content.extract()
        while isinstance(separator, NavigableString) and not str(separator).strip():
            separator = separator.next_sibling
        if getattr(separator, "name", None) == "br":
            separator.extract()
        label.extract()
    return len(points)


def set_market_observation(node, title, value):
    """Fill the mother-owned observation text slots in place; never rebuild the DOM."""
    if node is None:
        raise ValueError("market observation target node is missing")
    if isinstance(value, dict):
        title = str(value.get("heading") or title)
        raw = str(value.get("text") or "").strip()
        points = value.get("points") or []
    elif isinstance(value, list):
        # Legacy Main fixture contract: a list of current focus observations.
        # Render as one joined text block and remove unused mother-template slots.
        raw = "；".join(str(item).strip() for item in value if str(item).strip())
        points = []
    else:
        raw = str(value or "").strip()
        points = []
    if "｜" in raw and raw.startswith("📌"):
        raw = raw.split("｜", 1)[1].strip()

    heading = node.find("b")

    def first_text_after(anchor):
        sibling = anchor.next_sibling if anchor is not None else None
        while sibling is not None:
            if isinstance(sibling, NavigableString) and str(sibling).strip():
                return sibling
            if getattr(sibling, "name", None) and sibling.name != "br":
                candidate = next((x for x in sibling.descendants if isinstance(x, NavigableString) and str(x).strip()), None)
                if candidate is not None:
                    return candidate
            sibling = sibling.next_sibling
        return None

    if heading is None:
        line_break = node.find("br")
        text_slot = first_text_after(line_break) if line_break is not None else next(
            (x for x in node.descendants if isinstance(x, NavigableString) and str(x).strip()), None
        )
        if text_slot is None:
            raise ValueError("market observation has no existing text slot")
        prefix = str(title).strip() + " ｜ " if str(title).strip() else ""
        text_slot.replace_with(prefix + raw)
        return

    if str(title).strip():
        heading.string = str(title).strip() + " ｜ "
    text_slot = first_text_after(heading)
    if text_slot is None:
        raise ValueError("market observation summary text slot is missing")
    text_slot.replace_with(raw)

    point_slots = [item for item in node.find_all("b") if item is not heading]
    # Both legacy list input and a compatibility object with no structured
    # points represent a text-only observation. Remove unused weekday slots
    # in either case; never leave stale mother-template labels visible.
    text_only_observation = isinstance(value, list) or (
        isinstance(value, dict) and not points
    )
    if point_slots and text_only_observation:
        for label_node in point_slots:
            content = label_node.next_sibling
            if getattr(content, "name", None) == "br":
                content = content.next_sibling
            while isinstance(content, NavigableString) and not str(content).strip():
                content = content.next_sibling
            if isinstance(content, NavigableString):
                content.extract()
            label_node.extract()
    elif point_slots and points:
        if len(point_slots) != len(points):
            raise ValueError(f"market observation point count {len(points)} does not match mother slots {len(point_slots)}")
        for label_node, point in zip(point_slots, points):
            label = str(point.get("label") or "").strip()
            point_text = str(point.get("text") or "").strip()
            if not label or not point_text:
                raise ValueError("market observation point requires both label and text")
            label_node.string = label + "："
            point_text_slot = first_text_after(label_node)
            if point_text_slot is None:
                raise ValueError(f"market observation text slot missing for {label}")
            point_text_slot.replace_with(point_text)


def unique(root, selector, label):
    nodes=root.select(selector)
    if len(nodes)!=1:
        raise ValueError(f"{label}: selector {selector!r} count={len(nodes)}")
    return nodes[0]

def source_link(url, label):
    a=BeautifulSoup("", "html.parser").new_tag("a", href=url, target="_blank", rel="noopener")
    a.string=label
    return a


def set_value_slot(node, value):
    """Replace content inside an approved value slot while retaining its wrapper."""
    if node is None:
        raise ValueError("approved value slot missing")
    node.clear()
    if isinstance(value, (list, tuple)):
        for index, part in enumerate(value):
            if index:
                node.append(BeautifulSoup("", "html.parser").new_tag("br"))
            if hasattr(part, "name"):
                node.append(part)
            else:
                node.append(str(part))
    else:
        node.append(str(value))


def earnings_metric_display(item, metric):
    actual_key, estimate_key = (
        ("eps_actual", "eps_estimate") if metric == "eps"
        else ("revenue_actual", "revenue_estimate")
    )
    actual_display = item.get(f"{metric}_actual_display") or (
        str(item.get(actual_key)) if item.get(actual_key) is not None else "實際值待確認"
    )
    estimate_display = item.get(f"{metric}_estimate_display") or (
        str(item.get(estimate_key)) if item.get(estimate_key) is not None else "待確認"
    )
    state = earnings_comparison_status(item, metric)
    status = earnings_status_label(item, metric, state)
    basis = item.get("eps_basis") if metric == "eps" else item.get("revenue_actual_basis")
    parts = [f"實際：{actual_display}", f"預期：{estimate_display}", f"比較：{status}"]
    if basis:
        parts.append(f"口徑：{basis}")
    reason = item.get(f"{metric}_comparison_reason")
    if state == "pending" and reason:
        parts.append(f"原因：{reason}")
    return "；".join(parts)


def update_actual_results_grid(grid, item):
    """Fill the two existing EPS/revenue cards; never clear or recreate card DOM."""
    if grid is None:
        raise ValueError("published earnings results grid missing from approved prototype")
    cards = grid.find_all("div", class_="earnings-actual-card", recursive=False)
    if len(cards) != 2:
        raise ValueError(f"published earnings grid must retain two mother cards; found {len(cards)}")
    for card, metric, label in zip(cards, ("eps", "revenue"), ("EPS", "營收")):
        state = earnings_comparison_status(item, metric)
        if state not in ("beat", "miss", "inline", "pending"):
            state = "pending"
        card["class"] = ["earnings-actual-card", state]
        title = card.select_one(".earnings-actual-card-title")
        set_text(title, label)
        lines = card.select(".earnings-actual-line")
        if len(lines) != 2:
            raise ValueError(f"{label} actual card must retain two comparison lines")
        actual_key, estimate_key = (
            ("eps_actual", "eps_estimate") if metric == "eps"
            else ("revenue_actual", "revenue_estimate")
        )
        actual_display = item.get(f"{metric}_actual_display") or (
            str(item.get(actual_key)) if item.get(actual_key) is not None else "實際值待確認"
        )
        estimate_display = item.get(f"{metric}_estimate_display") or (
            str(item.get(estimate_key)) if item.get(estimate_key) is not None else "待確認"
        )
        for line, caption, value in zip(
            lines, ("實際", "預期"), (actual_display, estimate_display)
        ):
            caption_node = line.select_one("span")
            value_node = line.select_one("strong")
            set_text(caption_node, caption)
            set_text(value_node, value)
        status_node = card.select_one(".earnings-actual-status")
        if status_node is None:
            raise ValueError(f"{label} actual card status slot missing")
        status_node["class"] = ["earnings-actual-status", state]
        set_text(status_node, earnings_status_label(item, metric, state))
        notes = card.select(".earnings-actual-note")
        if not notes:
            raise ValueError(f"{label} actual card evidence note slot missing")
        evidence = consensus_evidence_label(item, metric)
        if metric == "eps" and state == "pending" and item.get("eps_basis"):
            evidence = (evidence + "；" if evidence else "") + "EPS口徑：" + str(item["eps_basis"])
        note_text = evidence or "比較口徑／額外說明待核實"
        set_text(notes[0], note_text)
        for extra in notes[1:]:
            set_text(extra, "")


def fill_earnings_source_slot(value_node, item):
    parts = []
    actual_url = item.get("actual_source_url") or item.get("source_url")
    actual_name = item.get("actual_source_name") or item.get("source_name") or "實際財報來源"
    if actual_url:
        parts.append(source_link(actual_url, actual_name))
    else:
        parts.append("實際財報來源待核實")
    status_source = item.get("report_layer_status_source") or {}
    if status_source.get("url"):
        parts.extend(["公告狀態參考：", source_link(status_source["url"], status_source.get("name") or "第三方發布報導")])
    metric_sources = (
        ("EPS 共識：", item.get("eps_consensus_source_url") or item.get("consensus_source_url"),
         item.get("eps_consensus_source_name") or item.get("consensus_source_name"),
         item.get("eps_consensus_observed_at") or item.get("consensus_observed_at")),
        ("營收共識：", item.get("revenue_consensus_source_url") or item.get("consensus_source_url"),
         item.get("revenue_consensus_source_name") or item.get("consensus_source_name"),
         item.get("revenue_consensus_observed_at") or item.get("consensus_observed_at")),
    )
    seen_sources = set()
    for label, consensus_url, consensus_name, observed in metric_sources:
        if not consensus_url or consensus_url == actual_url or consensus_url in seen_sources:
            continue
        seen_sources.add(consensus_url)
        parts.extend([label, source_link(consensus_url, consensus_name or "共識來源")])
        if observed:
            observed_tw = datetime.fromisoformat(str(observed).replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=8))).strftime("%m/%d %H:%M")
            parts.append(f"（公告前快照 {observed_tw} 台灣時間）")
    set_value_slot(value_node, parts)


def update_published_earnings_detail_fields(details, item, clock):
    fields = details.find_all("div", class_="earnings-detail-field", recursive=False)
    if not fields:
        raise ValueError("published earnings detail-field prototypes missing")
    seen = set()
    for field in fields:
        label_node = field.select_one("label")
        value_node = field.select_one(".earnings-detail-value")
        if label_node is None or value_node is None:
            raise ValueError("published earnings detail-field mother slots incomplete")
        name = label_node.get_text(" ", strip=True)
        if "公布時段" in name:
            session = {"before_market": "盤前", "after_market": "盤後"}.get(item.get("session"), "時段待核實")
            text_value = (
                f"財報發布：{session}（發布時間待核實）；電話會議：{clock}"
                if item.get("time_type") == "call_time"
                else f"財報發布：{session}；時間：{clock if item.get('time_known') else '時間待核實'}"
            )
            set_text(value_node, text_value)
            seen.add("timing")
        elif "EPS" in name and "營收" not in name:
            # MUSE Run 14 (2026-12-10): the EPS 預估／實際 detail row duplicates
            # the top EPS actual/expected card, so remove the whole field.
            field.decompose()
            seen.add("eps")
        elif "營收" in name:
            # MUSE Run 14 (2026-12-10): the 營收預估／實際 detail row duplicates
            # the top 營收 actual/expected card, so remove the whole field.
            field.decompose()
            seen.add("revenue")
        elif "財報判讀" in name:
            reaction = item.get("price_reaction") or "股價反應待核實"
            set_text(value_node, earnings_commentary(item) + "；股價反應：" + str(reaction))
            seen.add("commentary")
        elif "股價" in name:
            reaction = item.get("price_reaction") or "股價反應待核實"
            reaction_url = item.get("price_reaction_source_url")
            if reaction_url:
                set_value_slot(value_node, [str(reaction), "｜", source_link(reaction_url, item.get("price_reaction_source") or "股價來源")])
            else:
                set_text(value_node, reaction)
            seen.add("reaction")
        elif "來源" in name:
            fill_earnings_source_slot(value_node, item)
            seen.add("source")
        else:
            raise ValueError(f"unsupported published earnings mother field: {name}")
    if not ({"commentary", "reaction"} & seen) or "source" not in seen:
        raise ValueError(f"published earnings card missing commentary/reaction or source slot: {sorted(seen)}")


def update_upcoming_earnings_detail_fields(details, item, day, clock, session_label, timing_value):
    fields = details.find_all("div", class_="earnings-detail-field", recursive=False)
    if not fields:
        raise ValueError("upcoming earnings detail-field prototypes missing")
    raw_status = str(item.get("status") or item.get("status_in_db") or "").lower()
    schedule = (
        "已取消；不再列為預定發布"
        if raw_status in ("cancelled", "canceled")
        else (
            f"已延期；改期至 {day}（{session_label}；{timing_value} 台灣時間）"
            if raw_status == "postponed"
            else (
                f"財報發布：{session_label}（發布時間待核實）；電話會議：{clock}"
                if item.get("time_type") == "call_time"
                else f"即將公布；{day}（{session_label}；{timing_value} 台灣時間）"
            )
        )
    )
    eps_est = item.get("eps_estimate_display") or (str(item.get("eps_estimate")) if item.get("eps_estimate") is not None else "尚無共識預估")
    rev_est = item.get("revenue_estimate_display") or (str(item.get("revenue_estimate")) if item.get("revenue_estimate") is not None else "尚無共識預估")
    eps_count = f"（{item['eps_analyst_count']} 位分析師）" if item.get("eps_analyst_count") is not None else "（分析師數未提供）"
    rev_count = f"（{item['revenue_analyst_count']} 位分析師）" if item.get("revenue_analyst_count") is not None else "（分析師數未提供）"
    eps_basis = item.get("eps_basis_display") or item.get("eps_basis") or "平台 EPS 預期口徑（細項未完整揭露）"
    rev_basis = item.get("revenue_basis_display") or "平台 Revenue 預期口徑（細項未完整揭露）"
    eps_line = f"EPS 預估：{eps_est}{eps_count}；口徑：{eps_basis}；共識證據：{item.get('eps_evidence_label') or '平台共識參考'}"
    rev_line = f"營收預估：{rev_est}{rev_count}；口徑：{rev_basis}；共識證據：{item.get('revenue_evidence_label') or '平台共識參考'}"
    observed = item.get("consensus_observed_at")
    if observed:
        observed_tw = datetime.fromisoformat(str(observed).replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
        observed_line = f"共識觀測時間：{observed_tw} 台灣時間"
    else:
        observed_line = "共識觀測時間：未提供"
    if len(fields) == 1:
        label_node = fields[0].select_one("label")
        value_node = fields[0].select_one(".earnings-detail-value")
        if label_node is None or value_node is None:
            raise ValueError("single-slot Monday earnings prototype is incomplete")
        set_text(label_node, "財報預估、共識與發布資訊")
        # Monday's approved mother has one detail-field wrapper. Preserve that
        # wrapper, but render its contents as clearly separated labelled rows
        # instead of one undifferentiated paragraph.
        detail_rows = [
            ("發布資訊", schedule),
            ("EPS 預估", eps_line.replace("EPS 預估：", "", 1)),
            ("營收預估", rev_line.replace("營收預估：", "", 1)),
            ("共識時間", observed_line.replace("共識觀測時間：", "", 1)),
            ("資料判讀", item.get("judgment") or item.get("source_notes") or "觀察重點待核實"),
        ]
        fragments = []
        for row_index, (row_label, row_value) in enumerate(detail_rows):
            row = BeautifulSoup("", "html.parser").new_tag("div")
            row["class"] = ["earnings-detail-line"]
            row["style"] = "padding:6px 0;line-height:1.55;" + ("border-bottom:1px solid #dfe5e8;" if row_index < len(detail_rows)-1 else "")
            label = BeautifulSoup("", "html.parser").new_tag("strong")
            label["style"] = "display:block;font-size:12px;color:#53616b;margin-bottom:2px;"
            label.string = row_label
            value = BeautifulSoup("", "html.parser").new_tag("span")
            value.string = str(row_value)
            row.append(label)
            row.append(value)
            fragments.append(row)
        # Append block rows directly. set_value_slot inserts <br> between
        # all list items, which creates unwanted blank line breaks between
        # block-level row containers on mobile.
        value_node.clear()
        for fragment in fragments:
            value_node.append(fragment)
    elif len(fields) == 5:
        mapped = {
            "公布時段": schedule,
            "EPS": eps_line,
            "營收": rev_line,
            "財報判讀": item.get("judgment") or item.get("source_notes") or "觀察重點待核實",
        }
        seen = set()
        for field in fields:
            label_node = field.select_one("label")
            value_node = field.select_one(".earnings-detail-value")
            if label_node is None or value_node is None:
                raise ValueError("weekday earnings prototype is incomplete")
            name = label_node.get_text(" ", strip=True)
            if "公布時段" in name:
                key = "公布時段"
            elif "EPS" in name and "營收" not in name:
                key = "EPS"
            elif "營收" in name:
                key = "營收"
            elif "財報判讀" in name or "觀察重點" in name:
                key = "財報判讀"
            elif "來源" in name:
                fill_earnings_source_slot(value_node, item)
                seen.add("來源")
                continue
            else:
                raise ValueError(f"unsupported upcoming earnings mother field: {name}")
            set_text(value_node, mapped[key])
            seen.add(key)
        if seen != set(mapped) | {"來源"}:
            raise ValueError(f"weekday upcoming earnings fields incomplete: {sorted(seen)}")
    else:
        raise ValueError(f"unsupported upcoming earnings mother field count: {len(fields)}")


def validate_economic_card(card, context, expected_toggle):
    """Enforce the approved five-zone DOM contract on every rendered economic card."""
    details = card.find("div", class_="econ-details", recursive=False)
    if details is None:
        raise ValueError(f"{context}: .econ-details missing or not a direct child")
    children = [node for node in details.find_all("div", recursive=False)]
    if len(children) != 3:
        raise ValueError(f"{context}: expected exactly three direct detail zones, got {len(children)}")
    grid, impact, source = children
    if "econ-primary-grid" not in grid.get("class", []):
        raise ValueError(f"{context}: first detail zone must be .econ-primary-grid")
    expected = ["econ-prev", "econ-forecast", "econ-actual"]
    fields = grid.find_all("div", class_="econ-field", recursive=False)
    actual = [next((c for c in f.get("class", []) if c in expected), None) for f in fields]
    if actual != expected:
        raise ValueError(f"{context}: primary grid fields must be {expected}, got {actual}")
    for field, label in zip(fields, ("前值", "市場預估", "實際")):
        label_node = field.find("label", recursive=False)
        if label_node is None or label_node.get_text(strip=True) != label or field.select_one(".econ-value") is None:
            raise ValueError(f"{context}: malformed {label} field")
    for field, cls, label in ((impact, "econ-impact", "市場影響"), (source, "econ-source", "資料來源")):
        classes = field.get("class", [])
        label_node = field.find("label", recursive=False)
        if cls not in classes or "wide" not in classes or label_node is None or label_node.get_text(strip=True) != label or field.select_one(".econ-value") is None:
            raise ValueError(f"{context}: malformed full-width {label} field")
    grid_style = " ".join(str(x) for x in card.find_all("style"))
    # CSS is owned by the approved mother; validate the corresponding rule in the document separately.
    summary = card.find("summary", recursive=False)
    if summary is None or len(summary.find_all("span", class_=expected_toggle, recursive=False)) != 1:
        raise ValueError(f"{context}: expected exactly one {expected_toggle} control in summary")
    return True


def set_economic_source(card, item):
    field = card.select_one(".econ-source .econ-value")
    if field is None:
        raise ValueError("economic card source value node missing")
    field.clear()
    if item.get("source_url") and str(item["source_url"]).startswith("https://"):
        field.append(source_link(item["source_url"], item.get("source_name") or "來源"))
    else:
        field.append("來源待核實")

def recalculate_released_earnings(data, observed_at):
    """Recalculate released cards in both current and Monday retrospective sections."""
    counts = {"earnings": 0, "last_week_earnings": 0}
    for section in counts:
        for item in data.get(section, {}).get("events", []):
            if item.get("status") in ("released", "published", "completed"):
                apply_judgment(item, observed_at)
                counts[section] += 1
    return counts

def apply_report_layer_earnings_actuals(data):
    """Apply post-cutoff issuer results to this report only; never mutate main calendar JSON."""
    overlays = data.get("report_layer_earnings_actuals", [])
    if not overlays:
        return 0
    cutoff_text = str(data.get("report_cutoff_taipei") or "")[:16]
    try:
        cutoff = datetime.strptime(cutoff_text, "%Y-%m-%d %H:%M")
    except ValueError as exc:
        raise ValueError("report-layer earnings overlay requires an explicit Taipei report cutoff") from exc
    by_id = {x.get("id"): x for x in data.get("earnings", {}).get("events", [])}
    applied = 0
    for overlay in overlays:
        event_id = overlay.get("event_id")
        target = by_id.get(event_id)
        if target is None:
            raise ValueError(f"report-layer earnings overlay event not found in authoritative calendar: {event_id}")
        if target.get("ticker") != overlay.get("ticker") or target.get("event_date") != overlay.get("event_date"):
            raise ValueError(f"report-layer earnings overlay identity mismatch: {event_id}")
        event_dt = datetime.fromisoformat(str(target.get("event_date")))
        event_local = event_dt.astimezone(timezone(timedelta(hours=8))).replace(tzinfo=None) if event_dt.tzinfo else event_dt
        if event_local > cutoff:
            raise ValueError(f"report-layer earnings overlay is later than report cutoff: {event_id}")
        if target.get("status") in ("released", "published", "completed") or any(
            target.get(k) not in (None, "") for k in ("eps_actual", "revenue_actual")
        ):
            raise ValueError(f"refusing to overwrite authoritative post-release actuals: {event_id}")
        source = overlay.get("actual_source")
        if not isinstance(source, dict) or not str(source.get("url") or "").startswith("https://"):
            raise ValueError(f"report-layer earnings overlay lacks a verifiable issuer source: {event_id}")
        allowed = (
            "eps_actual", "eps_actual_display", "eps_actual_basis", "eps_actual_basis_code",
            "eps_actual_currency", "eps_actual_period", "revenue_actual", "revenue_actual_display",
            "revenue_actual_basis", "revenue_actual_basis_code", "revenue_actual_currency",
            "revenue_actual_unit", "revenue_actual_period", "judgment",
            "price_reaction",
        )
        for key in allowed:
            if key in overlay:
                target[key] = overlay[key]
        target["status"] = "released"
        target["report_layer_only"] = True
        target["actual_source"] = source
        target["source"] = source
        target["source_url"] = source["url"]
        target["source_name"] = source.get("name") or "發行公司官方公告"
        applied += 1
    return applied

def apply_report_layer_earnings_status(data):
    """Mark an elapsed release as published-but-unverified without fabricating actuals."""
    overlays = data.get("report_layer_earnings_status", [])
    if not overlays:
        return 0
    cutoff_text = str(data.get("report_cutoff_taipei") or "")[:16]
    try:
        cutoff = datetime.strptime(cutoff_text, "%Y-%m-%d %H:%M")
    except ValueError as exc:
        raise ValueError("report-layer earnings status requires an explicit Taipei report cutoff") from exc
    by_id = {x.get("id"): x for x in data.get("earnings", {}).get("events", [])}
    applied = 0
    for overlay in overlays:
        event_id = overlay.get("event_id")
        target = by_id.get(event_id)
        if target is None:
            raise ValueError(f"report-layer earnings status event not found in authoritative calendar: {event_id}")
        if target.get("ticker") != overlay.get("ticker") or target.get("event_date") != overlay.get("event_date"):
            raise ValueError(f"report-layer earnings status identity mismatch: {event_id}")
        event_dt = datetime.fromisoformat(str(target.get("event_date")))
        event_local = event_dt.astimezone(timezone(timedelta(hours=8))).replace(tzinfo=None) if event_dt.tzinfo else event_dt
        if event_local > cutoff:
            raise ValueError(f"report-layer earnings status is later than report cutoff: {event_id}")
        if overlay.get("status") != "pending_verification":
            raise ValueError(f"report-layer status overlay may only set pending_verification: {event_id}")
        if target.get("status") in ("released", "published", "completed") or any(
            target.get(k) not in (None, "") for k in ("eps_actual", "revenue_actual")
        ):
            raise ValueError(f"refusing to downgrade authoritative released actuals: {event_id}")
        source = overlay.get("status_source")
        if not isinstance(source, dict) or not str(source.get("url") or "").startswith("https://"):
            raise ValueError(f"report-layer earnings status lacks a verifiable publication-status source: {event_id}")
        target["status"] = "pending_verification"
        target["report_layer_status_only"] = True
        target["report_layer_status_source"] = source
        target["report_layer_status_note"] = overlay.get("note") or (
            "公告時間已過，第三方報導指出結果已發布；發行公司官方實際值尚待核實，" 
            "因此不填入實際EPS／營收，也不作優於／低於預期判斷。"
        )
        applied += 1
    return applied

def apply_last_week_earnings_actuals(data):
    """Apply verified late-reported earnings to Monday's prior-week projection only."""
    overlays = data.get("last_week_earnings_actuals", [])
    if not overlays:
        return 0
    events = data.get("last_week_earnings", {}).get("events", [])
    by_id = {str(item.get("id")): item for item in events}
    cutoff_text = str(data.get("report_cutoff_taipei") or "")[:16]
    try:
        cutoff = datetime.strptime(cutoff_text, "%Y-%m-%d %H:%M")
    except ValueError as exc:
        raise ValueError("last-week earnings overlays require an explicit Taipei report cutoff") from exc
    applied = 0
    allowed = (
        "eps_actual", "eps_actual_display", "eps_actual_basis", "eps_actual_basis_code",
        "eps_actual_currency", "eps_actual_period", "revenue_actual", "revenue_actual_display",
        "revenue_actual_basis", "revenue_actual_basis_code", "revenue_actual_currency",
        "revenue_actual_unit", "revenue_actual_period", "judgment", "price_reaction",
    )
    for row in overlays:
        event_id = str(row.get("event_id") or "").strip()
        target = by_id.get(event_id)
        if target is None:
            raise ValueError(f"last-week earnings overlay event not found: {event_id}")
        if target.get("ticker") != row.get("ticker") or target.get("event_date") != row.get("event_date"):
            raise ValueError(f"last-week earnings overlay identity mismatch: {event_id}")
        event_dt = datetime.fromisoformat(str(target.get("event_date") or target.get("date") or ""))
        event_local = event_dt.astimezone(timezone(timedelta(hours=8))).replace(tzinfo=None) if event_dt.tzinfo else event_dt
        if event_local > cutoff:
            raise ValueError(f"last-week earnings overlay is later than report cutoff: {event_id}")
        if target.get("status") in ("released", "published", "completed") or any(
            target.get(k) not in (None, "") for k in ("eps_actual", "revenue_actual")
        ):
            raise ValueError(f"refusing to overwrite authoritative prior-week earnings actuals: {event_id}")
        source = row.get("actual_source")
        if not isinstance(source, dict) or not str(source.get("url") or "").startswith("https://"):
            raise ValueError(f"last-week earnings overlay lacks a verifiable issuer source: {event_id}")
        for key in allowed:
            if key in row:
                target[key] = row[key]
        target["status"] = "released"
        target["report_layer_only"] = True
        target["actual_source"] = source
        target["source"] = source
        target["source_url"] = source["url"]
        target["source_name"] = source.get("name") or "發行公司官方公告"
        applied += 1
    print(f"PASS: applied {applied} prior-week earnings actuals in report layer; main JSON remains read-only")
    return applied


def apply_last_week_economic_overrides(data):
    """Apply verified late-reported economic actuals to Monday's report projection only."""
    overrides = data.get("last_week_economic_overrides", [])
    if not overrides:
        return 0
    events = data.get("last_week_calendar", {}).get("events", [])
    by_id = {str(item.get("id")): item for item in events}
    cutoff_text = str(data.get("report_cutoff_taipei") or "")[:16]
    try:
        cutoff = datetime.strptime(cutoff_text, "%Y-%m-%d %H:%M")
    except ValueError as exc:
        raise ValueError("last-week economic overrides require an explicit Taipei report cutoff") from exc
    applied = 0
    for row in overrides:
        event_id = str(row.get("event_id") or "").strip()
        target = by_id.get(event_id)
        if target is None:
            raise ValueError(f"last-week economic override event not found: {event_id}")
        if target.get("status") not in ("upcoming", "scheduled") or target.get("actual") not in (None, ""):
            raise ValueError(f"last-week economic override refused: event is not an unreleased empty record: {event_id}")
        event_dt = datetime.fromisoformat(str(target.get("date") or ""))
        event_local = event_dt.astimezone(timezone(timedelta(hours=8))).replace(tzinfo=None) if event_dt.tzinfo else event_dt
        if event_local > cutoff:
            raise ValueError(f"last-week economic override is later than report cutoff: {event_id}")
        actual = str(row.get("actual") or "").strip()
        if len(actual) < 3 or re.match(r"^https?://", actual, re.I):
            raise ValueError(f"last-week economic override actual must be explanatory data text: {event_id}")
        source_url = str(row.get("source_url") or "").strip()
        if not source_url.startswith("https://"):
            raise ValueError(f"last-week economic override lacks a verifiable HTTPS source: {event_id}")
        target["actual"] = actual
        target["status"] = "released"
        target["source_url"] = source_url
        target["source_name"] = str(row.get("source_name") or "官方發布來源")
        target["report_layer_only"] = True
        target["actual_source_note"] = str(row.get("note") or "main report-layer correction; authoritative main JSON unchanged")
        applied += 1
    print(f"PASS: applied {applied} last-week economic actuals in report layer; main JSON remains read-only")
    return applied


def apply_calendar_impact_overrides(data):
    """Repair known URL-corrupted impact text in the report layer only."""
    overrides = data.get("calendar_impact_overrides", [])
    if not overrides:
        return 0
    events = data.get("calendar", {}).get("events", [])
    by_id = {str(item.get("id")): item for item in events}
    applied = 0
    for row in overrides:
        event_id = str(row.get("event_id") or "").strip()
        target = by_id.get(event_id)
        if target is None:
            raise ValueError(f"calendar impact override event not found: {event_id}")
        current = str(target.get("impact") or "").strip()
        if not re.match(r"^https?://", current, re.I):
            raise ValueError(f"calendar impact override refused: source field is not a URL for {event_id}")
        # In the authoritative W48 schema the source URL was mistakenly placed
        # in impact_judgment while source is a plain-text source name. Preserve
        # that URL as source_url before replacing the corrupted impact field.
        existing_source_url = str(target.get("source_url") or "").strip()
        if existing_source_url and not existing_source_url.startswith("https://"):
            raise ValueError(f"calendar impact override found an invalid existing source_url: {event_id}")
        if not existing_source_url:
            target["source_url"] = current
        if not target.get("source_name") and isinstance(target.get("source"), str):
            target["source_name"] = target["source"]
        replacement = str(row.get("impact") or "").strip()
        if len(replacement) < 20 or re.match(r"^https?://", replacement, re.I):
            raise ValueError(f"calendar impact override must be explanatory text, not a URL: {event_id}")
        target["impact"] = replacement
        target["impact_override_note"] = str(row.get("note") or "simulation report-layer correction; authoritative main JSON unchanged")
        applied += 1
    print(f"PASS: applied {applied} report-layer calendar impact corrections; main JSON remains read-only")
    return applied


def earnings_comparison_status(item, metric):
    """Read the persisted, versioned judgment; HTML assembly never infers Beat/Miss."""
    return render_status(item, metric)


def earnings_status_label(item, metric, state):
    """Name missing consensus explicitly when actual results are already published."""
    labels = {
        "beat": "優於預期",
        "miss": "低於預期",
        "inline": "符合預期",
    }
    if item.get("_calendar_publication_state") == "cancelled":
        return "已取消"
    if item.get("_calendar_publication_state") == "postponed":
        return "已延期／改期後續公布"
    if state == "pending":
        if item.get("_calendar_publication_state") == "pending_verification":
            return (
                "公告已發布；實際值待核實"
                if has_release_status_evidence(item)
                else "公布狀態待核實"
            )
        if item.get("status") == "pending_verification":
            return "公布狀態待核實"
        reason = str(item.get(f"{metric}_comparison_reason") or "")
        if reason.startswith("comparison_inputs_not_comparable:"):
            return "比較資料尚未齊備"
        actual_key, estimate_key = (
            ("eps_actual", "eps_estimate") if metric == "eps"
            else ("revenue_actual", "revenue_estimate")
        )
        actual, estimate = item.get(actual_key), item.get(estimate_key)
        if actual not in (None, "") and estimate in (None, ""):
            return "比較資料尚未齊備"
        return "尚未公布"
    return labels.get(state, "尚未公布")


def earnings_commentary(item):
    """Keep editorial prose consistent with the engine's persisted EPS/revenue statuses."""
    statuses = {
        "eps": earnings_comparison_status(item, "eps"),
        "revenue": earnings_comparison_status(item, "revenue"),
    }
    labels = {
        "beat": "優於預期",
        "miss": "低於預期",
        "inline": "符合預期",
        "pending": "尚未公布",
    }
    render_state = item.get("_calendar_publication_state")
    raw = "" if render_state in ("cancelled", "postponed") else str(item.get("judgment") or "").strip()
    kept = []
    if render_state == "cancelled":
        kept.append("財報已取消；不作實際值或優於／低於預期判讀。")
    elif render_state == "postponed":
        kept.append("財報已延期；以最新改期資訊為準，不作原定日期的公布判讀。")
    elif render_state == "pending_verification" or (render_state is None and item.get("status") == "pending_verification"):
        if has_release_status_evidence(item):
            note = item.get("report_layer_status_note") or (
                "公告已發布；發行公司官方實際值尚待核實，因此不填入實際 EPS／營收，也不作優於／低於預期判斷。"
            )
        else:
            note = "預定時間已過，但尚無可核實的發布證據；實際值及優於／低於預期判斷均待核實。"
        kept.append(note)
    elif item.get("status") == "pending_verification":
        kept.append("公布狀態待核實；在取得可核實發布證據前，不填入實際值或作優於／低於預期判斷。")
    for fragment in re.split(r"(?<=[。！？])\s*|[；;]\s*|(?<=\.)\s+(?=[A-Z])", raw):
        part = fragment.strip()
        if not part:
            continue
        # Drop stale legacy "not yet published / values incomplete" labels;
        # the current status is regenerated below from actual/estimate fields.
        legacy_pending = bool(re.search(
            r"(?:EPS|營收|revenue).{0,40}(?:尚未公布／數值尚未齊備|預期資料尚未取得|尚未公布)",
            part,
            flags=re.IGNORECASE,
        ))
        if legacy_pending:
            continue
        directional = bool(re.search(
            r"符合預期|(?:高於|低於|優於|超過|不及).{0,40}(?:共識|預期)|"
            r"Beat|Miss|(?:above|below|higher|lower).{0,35}(?:consensus|expectations)|"
            r"exceed(?:ed|s)? expectations|miss(?:ed)? expectations|outperform(?:ed|s)?|"
            r"underperform(?:ed|s)?",
            part,
            flags=re.IGNORECASE,
        ))
        if not directional:
            kept.append(part)
            continue
        # Directional verdicts are regenerated below from the single-source
        # judgment engine. Never retain an old matching verdict: doing so
        # duplicates EPS/revenue labels each time a Monday retrospective card
        # is recalculated.
        continue
        has_eps = bool(re.search(r"\bEPS\b|每股|per[- ]share", part, flags=re.IGNORECASE))
        has_revenue = bool(re.search(r"營收|revenue|net sales", part, flags=re.IGNORECASE))
        # An unqualified directional sentence is ambiguous; do not preserve it.
        if not has_eps and not has_revenue:
            continue
        if has_eps and not has_revenue:
            status = statuses["eps"]
            if status not in {"beat", "miss", "inline"}:
                continue
            if status == "beat" and re.search(r"低於.{0,40}(?:共識|預期)|不及.{0,40}(?:共識|預期)|Miss|below.{0,35}(?:consensus|expectations)|lower.{0,35}(?:consensus|expectations)|miss(?:ed)? expectations|underperform(?:ed|s)?", part, re.I):
                continue
            if status == "miss" and re.search(r"高於.{0,40}(?:共識|預期)|優於預期|Beat|above.{0,35}(?:consensus|expectations)|higher.{0,35}(?:consensus|expectations)|exceed(?:ed|s)? expectations", part, re.I):
                continue
            if status == "inline":
                continue
        elif has_revenue and not has_eps:
            status = statuses["revenue"]
            if status not in {"beat", "miss", "inline"}:
                continue
            if status == "beat" and re.search(r"低於.{0,40}(?:共識|預期)|不及.{0,40}(?:共識|預期)|Miss|below.{0,35}(?:consensus|expectations)|lower.{0,35}(?:consensus|expectations)|miss(?:ed)? expectations|underperform(?:ed|s)?", part, re.I):
                continue
            if status == "miss" and re.search(r"高於.{0,40}(?:共識|預期)|優於預期|Beat|above.{0,35}(?:consensus|expectations)|higher.{0,35}(?:consensus|expectations)|exceed(?:ed|s)? expectations", part, re.I):
                continue
            if status == "inline":
                continue
        else:
            # A sentence covering both metrics is only safe when both are directional
            # and it contains no polarity conflict. Otherwise the whole sentence is removed.
            if any(statuses[m] not in {"beat", "miss", "inline"} for m in ("eps", "revenue")):
                continue
            if statuses["eps"] == "inline" or statuses["revenue"] == "inline":
                continue
            if re.search(r"高於.{0,40}(?:共識|預期)|優於預期|Beat|above.{0,35}(?:consensus|expectations)|higher.{0,35}(?:consensus|expectations)|exceed(?:ed|s)? expectations", part, re.I) and "miss" in {statuses["eps"], statuses["revenue"]}:
                continue
            if re.search(r"低於.{0,40}(?:共識|預期)|不及.{0,40}(?:共識|預期)|Miss|below.{0,35}(?:consensus|expectations)|lower.{0,35}(?:consensus|expectations)|miss(?:ed)? expectations|underperform(?:ed|s)?", part, re.I) and "beat" in {statuses["eps"], statuses["revenue"]}:
                continue
        kept.append(part)

    summary = "；".join(
        f"{metric.upper() if metric == 'eps' else '營收'}：{earnings_status_label(item, metric, statuses[metric])}"
        for metric in ("eps", "revenue")
    )
    return ("；".join(kept) + ("；" if kept else "") + summary)


def parse_fear_greed_score(value):
    """Return a validated 0..100 Fear & Greed score, or None when unavailable."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        score = float(value)
    else:
        match = re.fullmatch(r"\s*(\d{1,3}(?:\.\d+)?)\s*(?:/100)?\s*", str(value or ""))
        if not match:
            return None
        score = float(match.group(1))
    return score if 0 <= score <= 100 else None


def fear_greed_band(value):
    """Map the validated 0..100 CNN Fear & Greed score to its canonical five bands."""
    score = parse_fear_greed_score(value)
    if score is None:
        return ("Unavailable", "待核實")
    if score <= 24:
        return ("Extreme Fear", "極度恐懼")
    if score <= 44:
        return ("Fear", "恐懼")
    if score <= 55:
        return ("Neutral", "中性")
    if score <= 74:
        return ("Greed", "貪婪")
    return ("Extreme Greed", "極度貪婪")


def apply_fear_greed_status(status_node, value):
    """Keep the visible English/Chinese sentiment labels synchronized with the score."""
    english, chinese = fear_greed_band(value)
    english_node = status_node.select_one("span")
    chinese_node = status_node.select_one("b")
    if english_node is None or chinese_node is None:
        raise ValueError("CNN Fear & Greed status must contain English span and Chinese bold label")
    set_text(english_node, english)
    set_text(chinese_node, chinese)
    status_node["aria-label"] = f"{english} / {chinese}"
    return english, chinese


def apply_fear_greed_marker(marker, value):
    """Bind the visible marker to the validated source score, overriding mother CSS."""
    numeric_score = parse_fear_greed_score(value)
    if numeric_score is None:
        marker["style"] = "display: none !important;"
        marker["aria-hidden"] = "true"
        marker.attrs.pop("data-score", None)
        marker.attrs.pop("aria-label", None)
        return None
    marker["style"] = f"left: {numeric_score:g}% !important;"
    marker["data-score"] = f"{numeric_score:g}"
    marker["aria-label"] = f"Fear and Greed score {numeric_score:g} out of 100"
    marker.attrs.pop("aria-hidden", None)
    return numeric_score


def set_leaf_text_preserving_dom(node, value, context):
    """Replace only a leaf text slot; refuse to delete or flatten child elements."""
    if node is None:
        raise ValueError(f"{context}: required mother text slot missing")
    if any(getattr(child, "name", None) for child in node.contents):
        raise ValueError(f"{context}: target contains child elements; refusing destructive text replacement")
    text_nodes = [child for child in node.contents if isinstance(child, NavigableString)]
    if text_nodes:
        text_nodes[0].replace_with(str(value))
        for extra in text_nodes[1:]:
            extra.extract()
    else:
        node.append(str(value))


def replace_text_after_bold_preserving_dom(container, replacements, context):
    """Update existing text nodes after fixed bold labels; keep every b/br wrapper intact."""
    found = set()
    for label in container.find_all(["b", "strong"]):
        key = label.get_text(" ", strip=True).rstrip("：: ")
        if key not in replacements:
            continue
        sibling = label.next_sibling
        while sibling is not None and isinstance(sibling, NavigableString) and not str(sibling).strip():
            sibling = sibling.next_sibling
        if not isinstance(sibling, NavigableString):
            raise ValueError(f"{context}: text slot after label {key!r} is missing or not a text node")
        sibling.replace_with(" " + str(replacements[key]))
        found.add(key)
    missing = sorted(set(replacements) - found)
    if missing:
        raise ValueError(f"{context}: approved bold labels missing: {missing}")


def populate_earnings_health_dashboard_preserving_dom(health, earnings_health, monday, earnings_week=None):
    """Populate the approved dashboard's existing text slots without rebuilding its cards or layout."""
    if health is None:
        raise ValueError("S&P 500 earnings-health dashboard missing from approved mother")
    required = (
        "as_of_date", "reported_pct", "eps_beat_pct", "revenue_beat_pct",
        "blended_eps_yoy", "blended_revenue_yoy", "eps_surprise",
        "forward_pe", "interpretation", "source_url",
    )
    missing = [key for key in required if not str(earnings_health.get(key, "")).strip()]
    if missing:
        raise ValueError("FactSet earnings-health snapshot missing fields: " + ", ".join(missing))
    if not str(earnings_health["source_url"]).startswith("https://"):
        raise ValueError("FactSet earnings-health snapshot must include an HTTPS source URL")

    direct_divs = health.find_all("div", recursive=False)
    if len(direct_divs) != 5 or "title" not in direct_divs[0].get("class", []):
        raise ValueError("S&P 500 earnings-health mother structure changed; expected title/core/grid/interpretation/next-step")
    title, core, grid, interpretation, next_steps = direct_divs
    title_small = title.find("small", recursive=False)
    set_leaf_text_preserving_dom(
        title_small,
        f"{earnings_health.get('source', 'FactSet')}｜{earnings_health['as_of_date']}（{earnings_health.get('period', 'Q3 2026')}；{earnings_health['reported_pct']} 成份股已公布）",
        "earnings-health snapshot title",
    )

    core_parts = core.find_all("div", recursive=False)
    if len(core_parts) != 3:
        raise ValueError("earnings-health core interpretation must retain its three mother text slots")
    surprise_avg = earnings_health.get("eps_surprise_avg_5y", "待核實")
    headline = (
        f"{earnings_health.get('period', '本季')}獲利與營收年增仍強；"
        f"EPS 平均超預期 {earnings_health['eps_surprise']}，需與歷史均值比較。"
    )
    description = (
        f"截至 {earnings_health['as_of_date']}，{earnings_health['reported_pct']} 的 S&P 500 成份股已公布財報；"
        f"混合 EPS 年增 {earnings_health['blended_eps_yoy']}、混合營收年增 {earnings_health['blended_revenue_yoy']}。"
        f"{earnings_health['interpretation']}"
    )
    set_leaf_text_preserving_dom(core_parts[1], headline, "earnings-health core headline")
    set_leaf_text_preserving_dom(core_parts[2], description, "earnings-health core explanation")

    cards = grid.find_all("div", recursive=False)
    expected_card_count = 4 if monday else 3
    if len(cards) != expected_card_count:
        raise ValueError(
            f"earnings-health mother card count changed: expected {expected_card_count}, got {len(cards)}"
        )
    seen = set()
    for index, card in enumerate(cards, 1):
        parts = card.find_all("div", recursive=False)
        if len(parts) != 3:
            raise ValueError(f"earnings-health card #{index} must retain label/value/note slots")
        label = parts[0].get_text(" ", strip=True)
        if "混合盈餘年增率" in label:
            key = "mixed_eps"
            value = earnings_health["blended_eps_yoy"]
            prior = earnings_health.get("prior_blended_eps_yoy")
            note = f"前期 {prior}；{earnings_health['as_of_date']} FactSet 快照" if prior else f"FactSet 快照｜{earnings_health['as_of_date']}"
        elif "EPS 優於預期" in label:
            key = "eps_beat"
            value = earnings_health["eps_beat_pct"]
            note = (
                f"高於 5 年均值 {earnings_health.get('eps_beat_avg_5y', '待核實')}／"
                f"10 年均值 {earnings_health.get('eps_beat_avg_10y', '待核實')}"
            )
        elif "EPS 平均超預期幅度" in label or "平均 EPS 超預期幅度" in label:
            key = "eps_surprise"
            value = earnings_health["eps_surprise"]
            note = (
                f"5 年均值 {earnings_health.get('eps_surprise_avg_5y', '待核實')}／"
                f"10 年均值 {earnings_health.get('eps_surprise_avg_10y', '待核實')}"
            )
        elif "混合營收年增率" in label:
            key = "mixed_revenue"
            value = earnings_health["blended_revenue_yoy"]
            prior = earnings_health.get("prior_blended_revenue_yoy")
            note = f"前期 {prior}；{earnings_health['as_of_date']} FactSet 快照" if prior else f"FactSet 快照｜{earnings_health['as_of_date']}"
        else:
            raise ValueError(f"unmapped earnings-health mother card label: {label!r}")
        if key in seen:
            raise ValueError(f"duplicate earnings-health mother card: {key}")
        seen.add(key)
        if "｜" in label:
            label = label.split("｜", 1)[0] + "｜" + earnings_health["as_of_date"]
            set_leaf_text_preserving_dom(parts[0], label, f"earnings-health card #{index} label")
        set_leaf_text_preserving_dom(parts[1], value, f"earnings-health card #{index} value")
        set_leaf_text_preserving_dom(parts[2], note, f"earnings-health card #{index} note")
    expected_keys = {"mixed_eps", "eps_beat", "eps_surprise"}
    if monday:
        expected_keys.add("mixed_revenue")
    if seen != expected_keys:
        raise ValueError(f"earnings-health mother card mapping mismatch: {sorted(seen)}")

    interpretation_parts = interpretation.find_all("div", recursive=False)
    if len(interpretation_parts) != 2:
        raise ValueError("earnings-health interpretation block must retain its title and body")
    body = interpretation_parts[1]
    if monday:
        replacements = {
            "正面": (
                f"{earnings_health['eps_beat_pct']} EPS、{earnings_health['revenue_beat_pct']} 營收優於預期；"
                f"混合 EPS 年增 {earnings_health['blended_eps_yoy']}、營收年增 {earnings_health['blended_revenue_yoy']}。"
                f"Mag 7 EPS 成長 {earnings_health.get('mag7_eps_growth', '待核實')}、其他 493 家 {earnings_health.get('other_493_eps_growth', '待核實')}。"
            ),
            "保留": (
                f"EPS 平均超預期 {earnings_health['eps_surprise']}，5 年均值 {surprise_avg}；"
                f"營收平均超預期 {earnings_health.get('revenue_surprise', '待核實')}。"
                f"Mag 7 EPS 成長 {earnings_health.get('mag7_eps_growth', '待核實')}；"
                f"其他 493 家公司 EPS 成長 {earnings_health.get('other_493_eps_growth', '待核實')}。"
            ),
            "估值": (
                f"Forward 12M P/E {earnings_health['forward_pe']}；"
                f"5 年均值 {earnings_health.get('forward_pe_avg_5y', '待核實')}／"
                f"10 年均值 {earnings_health.get('forward_pe_avg_10y', '待核實')}。"
            ),
        }
    else:
        replacements = {
            "混合營收年增率": f"{earnings_health['blended_revenue_yoy']}（{earnings_health['as_of_date']} FactSet 快照）",
            "營收優於預期公司比率": (
                f"{earnings_health['revenue_beat_pct']}；5 年均值 "
                f"{earnings_health.get('revenue_beat_avg_5y', '待核實')}／10 年均值 "
                f"{earnings_health.get('revenue_beat_avg_10y', '待核實')}"
            ),
            "保留": (
                f"EPS 平均超預期 {earnings_health['eps_surprise']}，5 年均值 {surprise_avg}；"
                f"Forward 12M P/E {earnings_health['forward_pe']}，"
                f"5 年均值 {earnings_health.get('forward_pe_avg_5y', '待核實')}／"
                f"10 年均值 {earnings_health.get('forward_pe_avg_10y', '待核實')}；"
                f"Mag 7 EPS 成長 {earnings_health.get('mag7_eps_growth', '待核實')}；"
                f"其他 493 家公司 EPS 成長 {earnings_health.get('other_493_eps_growth', '待核實')}；"
                f"{earnings_health['interpretation']}"
            ),
        }
    replace_text_after_bold_preserving_dom(body, replacements, "earnings-health interpretation")

    replace_text_after_bold_preserving_dom(
        next_steps,
        {"接下來看三件事": (
            "EPS 超預期幅度能否回升、營收成長能否延續，以及獲利成長是否持續擴散至更多產業。"
        )},
        "earnings-health next steps",
    )
    # The approved Monday mother carried a stale October-only S&P 500
    # calendar sentence. Refresh its existing trailing span from the current
    # report snapshot; never leave a previous report week's count/date behind.
    stale_week_note = next_steps.find("span")
    if stale_week_note is not None:
        earnings_week = earnings_week or {}
        week_start = str(earnings_week.get("week_start", ""))
        week_end = str(earnings_week.get("week_end", ""))
        snapshot_date = str(earnings_health.get("as_of_date", ""))
        if not (week_start and week_end and snapshot_date):
            raise ValueError("earnings-health current-week note requires week range and FactSet snapshot date")
        set_leaf_text_preserving_dom(
            stale_week_note,
            f"FactSet 快照截至 {snapshot_date}；本週公司公布時程請以 {week_start}～{week_end} 財報行事曆為準。",
            "earnings-health current-week note",
        )

    source_details = health.find("details", recursive=False)
    source_body = source_details.find("div", recursive=False) if source_details else None
    if source_body is None:
        raise ValueError("earnings-health source disclosure body missing")
    source_text = next(
        (node for node in source_body.contents if isinstance(node, NavigableString) and str(node).strip()),
        None,
    )
    if source_text is None:
        raise ValueError("earnings-health source disclosure text slot missing")
    source_text.replace_with(
        f"{earnings_health.get('source', 'FactSet')}；統計截點 {earnings_health['as_of_date']}。"
        "混合盈餘／營收成長率結合已公布實績與尚未公布公司的分析師預估。"
    )
    source_link_node = source_body.find("a")
    if source_link_node is None:
        raise ValueError("earnings-health source link slot missing from approved mother")
    source_link_node["href"] = earnings_health["source_url"]
    source_link_node.string = "FactSet 官方報告"
    return {"cards": len(cards), "card_keys": sorted(seen), "source_date": earnings_health["as_of_date"]}


def hide_earnings_health_panel(soup, health):
    """Hide (never remove) the earnings-health panel when no snapshot is supplied.

    Owner decision 2026-12-11: once earnings season is over the panel is
    hidden but the mother-owned DOM slot is reserved, so it returns next
    earnings season as soon as data is supplied again. Nav anchors to the
    panel are hidden with it. Stale FactSet data must never be fed in just
    to satisfy the freshness gate.
    """
    for node in [health, *soup.select('a[href="#sp500-earnings-health"]')]:
        node["hidden"] = ""
        style = str(node.get("style") or "").strip().rstrip(";")
        node["style"] = (style + ";" if style else "") + "display:none"
        node["data-earnings-health-state"] = "hidden-no-data"


ANALYSIS_LAYER_KEYS = (
    ("political", "一、政治與地緣政治局勢"),
    ("policy_industry", "二、政策傳導與企業／產業鏈影響"),
    ("macro", "三、宏觀經濟傳導"),
    ("markets", "四、金融市場定價、情緒與風險"),
    ("strategy", "五、機構資金動向與投資策略"),
)
POLITICAL_DOMAINS = (
    "us_policy", "us_china", "geopolitics", "trade_sanctions",
    "major_economies", "energy_resources",
)
# MUSE-branch structured deep-analysis layout (speed-read + collapsible event
# cards). The mother template owns the five layers; this only changes how the
# Builder renders validated structured input inside those layers. Plain
# paragraph input (no structured data) renders exactly as before, and the
# mother template / manifest are untouched.
ANALYSIS_GROUP_LABELS = (
    "事件", "推論", "應對", "先做什麼", "分批加碼條件", "重新防禦條件", "失效條件", "情境",
)
# Direction tags are only ever rendered on 事件 items, and only when the
# structured input supplies one. Values are display label -> CSS class.
ANALYSIS_EVENT_TAGS = {"利空": "bad", "觀望": "watch"}
ANALYSIS_TAKEAWAY_LABELS = {
    "political": "政治",
    "policy_industry": "政策",
    "macro": "宏觀",
    "markets": "市場",
    "strategy": "策略",
}
# Layout CSS for the structured deep-analysis rendering. Scoped to muse-*
# classes only; the existing .event class (another section) is not touched.
# Appended to the last <style> element, only when structured rendering is used.
MUSE_ANALYSIS_LAYOUT_CSS = """
.muse-speed{margin:14px 0 16px;padding:12px 14px;border:1px solid var(--line,#e5e5e0);border-left:4px solid var(--red,#b42332);border-radius:10px;background:#fff}
.muse-speed h3{margin:0 0 6px;font-size:14px}
.muse-speed ol{margin:0;padding-left:20px;font-size:14px;line-height:1.6}
.muse-speed li{margin:4px 0}
.muse-speed li b{color:var(--red,#b42332)}
.muse-speed .muse-speed-note{margin:8px 0 0;font-size:12px;color:var(--muted,#888)}
details.muse-layer{margin-bottom:12px;border:1px solid var(--line,#e5e5e0);border-radius:12px;background:#fff;overflow:hidden}
details.muse-layer summary{list-style:none;cursor:pointer;padding:14px 16px;display:flex;flex-direction:column;gap:2px}
details.muse-layer summary::-webkit-details-marker{display:none}
details.muse-layer summary::after{content:"＋ 展開";align-self:flex-end;font-size:12px;color:var(--muted,#888);font-weight:700}
details.muse-layer[open ] summary::after{content:"－ 收起"}
details.muse-layer summary .muse-t{font-size:16px;font-weight:800}
details.muse-layer summary .muse-take{font-size:13px;color:#555}
#market-analysis details.muse-layer .muse-body{padding:0 16px 16px;border-top:1px dashed var(--line,#e5e5e0)}
#market-analysis details.muse-layer .muse-body h4{margin:14px 0 8px;font-size:14px;color:var(--red,#b42332)}
#market-analysis .muse-event{margin:0 0 10px;padding:10px 12px;background:#fafafa;border-left:3px solid var(--red,#b42332);border-radius:6px;font-size:14px;line-height:1.7}
#market-analysis .muse-event>b{display:block;font-size:14px;margin-bottom:2px}
#market-analysis .muse-event p{margin:0}
#market-analysis .muse-plain{font-size:14px;line-height:1.7;margin:0 0 10px}
.muse-tag{display:inline-block;font-size:11px;font-weight:700;padding:1px 7px;border-radius:20px;margin-left:6px;vertical-align:1px}
.muse-tag.bad{background:#fdecea;color:#b3122e}
.muse-tag.watch{background:#fff4d6;color:#8a6d00}
"""
POLITICAL_CLASSIFICATIONS = {
    "formally_effective", "announced_not_implemented", "political_statement",
    "market_expectation", "unverified",
}


def validate_political_scan(data):
    """Validate dated political findings and explicit base/risk/severe scenario coverage."""
    scan = data.get("political_scan")
    if not isinstance(scan, dict):
        raise ValueError("Fixture is missing required political_scan evidence object")
    checked_at = str(scan.get("checked_at") or "").strip()
    if not checked_at:
        raise ValueError("political_scan.checked_at is required")
    domains = scan.get("domains_checked")
    if not isinstance(domains, list) or domains != list(POLITICAL_DOMAINS):
        raise ValueError("political_scan.domains_checked must contain all six scan domains")
    findings = scan.get("findings")
    if not isinstance(findings, list):
        raise ValueError("political_scan.findings must be a list")
    classifications = []
    for index, finding in enumerate(findings):
        if not isinstance(finding, dict) or not str(finding.get("title") or "").strip():
            raise ValueError(f"political_scan.findings[{index}] requires a title")
        if finding.get("domain") not in POLITICAL_DOMAINS:
            raise ValueError(f"political_scan.findings[{index}] has an unknown domain")
        classification = str(finding.get("classification") or "").strip()
        if not classification:
            raise ValueError(f"political_scan.findings[{index}] requires an explicit classification")
        classifications.append(classification)
        if not str(finding.get("source_url") or "").startswith(("https://", "http://")):
            raise ValueError(f"political_scan.findings[{index}] requires a source URL")
        if not str(finding.get("published_at") or "").strip() or not str(finding.get("checked_at") or "").strip():
            raise ValueError(f"political_scan.findings[{index}] requires publication and check timestamps")
        if not str(finding.get("transmission") or "").strip():
            raise ValueError(f"political_scan.findings[{index}] requires a transmission explanation")
    if not findings and not str(scan.get("no_material_change_note") or "").strip():
        raise ValueError("empty political_scan.findings requires no_material_change_note")
    strategy = ((data.get("market_analysis") or {}).get("strategy") or {})
    strategy_paragraphs = strategy.get("paragraphs") or []
    required_scenarios = ("基準情境", "風險情境", "嚴重情境")
    scenarios_covered = [
        label for label in required_scenarios
        if any(label in str(paragraph) for paragraph in strategy_paragraphs)
    ]
    scenario_coverage = len(scenarios_covered)
    scenario_status = "PASS" if scenario_coverage == 3 else ("PARTIAL" if scenario_coverage else "NOT_TESTED")
    return {
        "status": "PASS",
        "checked_at": checked_at,
        "domains_checked": list(domains),
        "finding_count": len(findings),
        "event_status_classifications": classifications,
        "policy_transmission_completeness": len(findings),
        "scenario_analysis_coverage": scenario_coverage,
        "scenario_analysis_status": scenario_status,
        "scenario_labels_covered": scenarios_covered,
        "no_material_change_note": str(scan.get("no_material_change_note") or ""),
    }

def validate_market_analysis_layout(data, expected_keys):
    """Validate the optional MUSE structured deep-analysis layout input.

    Contract (written by whoever produces editorial.json; passed through by the
    adapter into builder-input.json):
    - data["market_analysis_structured"]: optional dict, layer key -> list of
      groups. Each group: {"group": one of ANALYSIS_GROUP_LABELS, "items": [
      {"sub": heading text WITHOUT the ▪️ bullet, or null for a plain
      paragraph, "text": non-empty text, "tag": "利空" | "觀望" | null}]}.
      Tags are accepted only on 事件 items. Subheadings are editorial
      judgments supplied by the input, never parsed out of paragraph text.
    - data["market_analysis_takeaways"]: optional list of
      {"layer": key, "takeaway": one-sentence conclusion, "label": short label}.
      The speed-read strip renders only when all five layers have one.
    Card length rule (user, 2026-12-29): each 事件/推論/應對 card is about
    three lines on the phone layout (roughly 50-70 Chinese characters,
    2-3 sentences), never one short sentence; 五句速讀 stays one sentence
    per point. Cards under 40 characters emit a stderr warning.
    Absent keys mean plain paragraph rendering, exactly as before. Returns
    (structured, takeaways) as validated dicts keyed by layer; empty when
    the corresponding input is absent.
    """
    structured = {}
    raw_structured = data.get("market_analysis_structured")
    if raw_structured is not None:
        if not isinstance(raw_structured, dict):
            raise ValueError("market_analysis_structured must be an object keyed by layer")
        for key, groups in raw_structured.items():
            if key not in expected_keys:
                raise ValueError(f"market_analysis_structured has unknown layer: {key}")
            if not isinstance(groups, list) or not groups:
                raise ValueError(f"market_analysis_structured.{key} must be a non-empty list of groups")
            clean_groups = []
            for g_index, group in enumerate(groups):
                if not isinstance(group, dict):
                    raise ValueError(f"market_analysis_structured.{key}[{g_index}] must be an object")
                label = group.get("group")
                if label not in ANALYSIS_GROUP_LABELS:
                    raise ValueError(f"market_analysis_structured.{key}[{g_index}] has unknown group: {label!r}")
                items = group.get("items")
                if not isinstance(items, list) or not items:
                    raise ValueError(f"market_analysis_structured.{key}[{g_index}] items must be a non-empty list")
                clean_items = []
                for i_index, item in enumerate(items):
                    if not isinstance(item, dict):
                        raise ValueError(f"market_analysis_structured.{key}[{g_index}].items[{i_index}] must be an object")
                    text = str(item.get("text") or "").strip()
                    if not text:
                        raise ValueError(f"market_analysis_structured.{key}[{g_index}].items[{i_index}] requires non-empty text")
                    sub = item.get("sub")
                    if sub is not None:
                        sub = str(sub).strip()
                        if not sub:
                            raise ValueError(f"market_analysis_structured.{key}[{g_index}].items[{i_index}] has an empty subheading")
                        if sub.startswith("▪"):
                            raise ValueError(f"market_analysis_structured.{key}[{g_index}].items[{i_index}] sub must not include the ▪️ bullet")
                    tag = item.get("tag")
                    if tag is not None:
                        if label != "事件":
                            raise ValueError(f"market_analysis_structured.{key}[{g_index}].items[{i_index}] tag is only allowed on 事件 items")
                        if tag not in ANALYSIS_EVENT_TAGS:
                            raise ValueError(f"market_analysis_structured.{key}[{g_index}].items[{i_index}] has unknown tag: {tag!r}")
                    if len(text) < 40:
                        print(f"WARN: deep-analysis card {sub!r} is only {len(text)} chars; "
                              "user rule 2026-12-29 requires about three lines (50-70 chars)",
                              file=sys.stderr)
                    clean_items.append({"sub": sub, "text": text, "tag": tag})
                clean_groups.append({"group": label, "items": clean_items})
            structured[key] = clean_groups

    takeaways = {}
    raw_takeaways = data.get("market_analysis_takeaways")
    if raw_takeaways is not None:
        if not isinstance(raw_takeaways, list):
            raise ValueError("market_analysis_takeaways must be a list")
        for index, entry in enumerate(raw_takeaways):
            if not isinstance(entry, dict):
                raise ValueError(f"market_analysis_takeaways[{index}] must be an object")
            key = entry.get("layer")
            if key not in expected_keys:
                raise ValueError(f"market_analysis_takeaways[{index}] has unknown layer: {key}")
            if key in takeaways:
                raise ValueError(f"market_analysis_takeaways has a duplicate layer: {key}")
            text = str(entry.get("takeaway") or "").strip()
            if not text:
                raise ValueError(f"market_analysis_takeaways[{index}] requires a non-empty takeaway")
            label = str(entry.get("label") or "").strip() or ANALYSIS_TAKEAWAY_LABELS[key]
            takeaways[key] = {"label": label, "takeaway": text}
    return structured, takeaways


def populate_market_analysis_preserving_dom(soup, data, manifest):
    """Populate five mother-owned analysis nodes; validate evidence but never render citations."""
    contract = manifest.get("analysis_slots", {}).get("market_analysis")
    if not isinstance(contract, dict) or contract.get("required") is not True:
        raise ValueError("Manifest has no required market_analysis slot contract")
    container = unique(soup, contract.get("container_selector", ""), "five-layer market analysis container")
    parent = unique(soup, contract.get("parent_selector", ""), "market analysis parent")
    if container.parent is not parent:
        raise ValueError("market analysis container is not a direct child of its approved parent")
    sentiment = unique(soup, "#sentiment", "market sentiment")
    if container.find_next(id="sentiment") is not sentiment:
        raise ValueError("market analysis must appear before the existing sentiment section")
    title = unique(container, contract.get("title_selector", ""), "market analysis title")
    if title.get_text(" ", strip=True) != "市場深度解析":
        raise ValueError("market analysis mother title changed unexpectedly")

    layers = contract.get("layers")
    if not isinstance(layers, list) or len(layers) != len(ANALYSIS_LAYER_KEYS):
        raise ValueError("Manifest must define exactly five ordered market analysis layers")
    actual_layer_nodes = container.select(":scope > .market-analysis-layer")
    expected_keys = [key for key, _ in ANALYSIS_LAYER_KEYS]
    actual_keys = [node.get("data-analysis-layer") for node in actual_layer_nodes]
    if actual_keys != expected_keys:
        raise ValueError(f"market analysis mother layer order mismatch: {actual_keys}")

    political_scan_receipt = validate_political_scan(data)
    # Optional structured layout input (validated before any DOM mutation).
    # Absent keys mean plain paragraph rendering, exactly as before.
    structured, takeaways = validate_market_analysis_layout(data, expected_keys)
    analysis = data.get("market_analysis")
    if not isinstance(analysis, dict):
        raise ValueError("Fixture is missing required market_analysis five-layer object")
    if set(analysis) != set(expected_keys):
        raise ValueError(
            "market_analysis keys must be exactly "
            + ", ".join(expected_keys)
            + f"; got {sorted(analysis)}"
        )

    # Validate all paragraphs and source evidence before mutating any DOM node.
    prepared = []
    for expected, (key, expected_title) in zip(layers, ANALYSIS_LAYER_KEYS):
        if expected.get("key") != key or expected.get("title") != expected_title:
            raise ValueError(f"Manifest market analysis layer contract mismatch for {key}")
        section = unique(container, expected.get("section_selector", ""), f"market analysis section {key}")
        content = unique(section, expected.get("content_selector", ""), f"market analysis content {key}")
        if section.parent is not container:
            raise ValueError(f"market analysis section {key} is not a direct child of its container")
        heading = section.find(["h2", "h3", "h4"], recursive=False)
        if heading is None or heading.get_text(" ", strip=True) != expected_title:
            raise ValueError(f"market analysis heading changed unexpectedly for {key}")
        heading_id = heading.get("id")
        if not heading_id:
            raise ValueError(f"market analysis heading is missing its id for {key}")

        payload = analysis[key]
        if not isinstance(payload, dict):
            raise ValueError(f"market_analysis.{key} must be an object")
        paragraphs = payload.get("paragraphs")
        sources = payload.get("sources")
        if not isinstance(paragraphs, list) or not paragraphs:
            raise ValueError(f"market_analysis.{key}.paragraphs must be a non-empty list")
        if not isinstance(sources, list) or not sources:
            raise ValueError(f"market_analysis.{key}.sources must contain at least one evidence source")

        clean_paragraphs = []
        for paragraph in paragraphs:
            if not isinstance(paragraph, str) or not paragraph.strip():
                raise ValueError(f"market_analysis.{key} contains an empty/non-text paragraph")
            clean_paragraphs.append(paragraph.strip())

        evidence = []
        for index, source in enumerate(sources):
            if not isinstance(source, dict):
                raise ValueError(f"market_analysis.{key}.sources[{index}] must be an object")
            label = str(source.get("label") or "").strip()
            url = str(source.get("url") or "").strip()
            status = str(source.get("status") or "").strip()
            published_at = str(source.get("published_at") or "").strip()
            checked_at = str(source.get("checked_at") or "").strip()
            parsed = urlparse(url)
            if not label or not status or parsed.scheme not in ("http", "https") or not parsed.netloc:
                raise ValueError(f"market_analysis.{key}.sources[{index}] has invalid label, URL or status")
            if not published_at and not checked_at:
                raise ValueError(f"market_analysis.{key}.sources[{index}] needs published_at or checked_at")
            evidence.append({
                "label": label,
                "url": url,
                "status": status,
                "published_at": published_at or None,
                "checked_at": checked_at or None,
            })
        prepared.append((key, expected_title, section, heading_id, content, clean_paragraphs, evidence))

    receipt = []
    structured_used = False
    for key, expected_title, section, heading_id, content, paragraphs, evidence in prepared:
        groups = structured.get(key)
        if groups:
            # Structured layout: replace the layer <section> with a collapsible
            # <details>. All five layers render collapsed by default (no open
            # attribute on any of them); the reader opens the ones they want.
            structured_used = True
            details = soup.new_tag("details")
            details["class"] = ["market-analysis-layer", "muse-layer"]
            details["data-analysis-layer"] = key
            details["aria-labelledby"] = heading_id
            summary = soup.new_tag("summary")
            title_span = soup.new_tag("span", attrs={"class": "muse-t", "id": heading_id})
            title_span.string = expected_title
            summary.append(title_span)
            takeaway = takeaways.get(key)
            if takeaway is not None:
                take_span = soup.new_tag("span", attrs={"class": "muse-take"})
                take_span.string = takeaway["takeaway"]
                summary.append(take_span)
            details.append(summary)
            classes = list(content.get("class") or [])
            if "muse-body" not in classes:
                classes.append("muse-body")
            content["class"] = classes
            content.clear()
            for group in groups:
                heading4 = soup.new_tag("h4")
                heading4.string = group["group"]
                content.append(heading4)
                for item in group["items"]:
                    if item["sub"] is not None:
                        card = soup.new_tag("div", attrs={"class": "muse-event"})
                        bold = soup.new_tag("b")
                        bold.string = "▪️" + item["sub"]
                        if item["tag"] is not None:
                            bold.append(" ")
                            tag_span = soup.new_tag("span", attrs={"class": f"muse-tag {ANALYSIS_EVENT_TAGS[item['tag']]}"})
                            tag_span.string = item["tag"]
                            bold.append(tag_span)
                        card.append(bold)
                        text_p = soup.new_tag("p")
                        text_p.string = item["text"]
                        card.append(text_p)
                        content.append(card)
                    else:
                        plain = soup.new_tag("p", attrs={"class": "muse-plain"})
                        plain.string = item["text"]
                        content.append(plain)
            details.append(content)
            section.replace_with(details)
            # Receipt text stays the concatenated layer paragraphs, identical to
            # the plain rendering, so provenance keeps working unchanged.
            receipt_text = " ".join(paragraphs)
        else:
            # Only the existing text-content node is cleared and repopulated. Sources
            # remain in the internal receipt/provenance and are intentionally invisible.
            content.clear()
            for paragraph in paragraphs:
                p = BeautifulSoup("", "html.parser").new_tag("p")
                p.string = paragraph
                content.append(p)
            receipt_text = content.get_text(" ", strip=True)
        receipt.append({
            "key": key,
            "title": expected_title,
            "paragraph_count": len(paragraphs),
            "source_count": len(evidence),
            "sources": evidence,
            "text": receipt_text,
        })

    # Speed-read strip: only when every layer has a takeaway.
    if structured_used and len(takeaways) == len(expected_keys):
        strip = soup.new_tag("div", attrs={"class": "muse-speed"})
        strip_heading = soup.new_tag("h3")
        strip_heading.string = "⏱ 五句速讀"
        strip.append(strip_heading)
        ordered = soup.new_tag("ol")
        for key in expected_keys:
            item = soup.new_tag("li")
            bold = soup.new_tag("b")
            bold.string = takeaways[key]["label"] + "："
            item.append(bold)
            item.append(takeaways[key]["takeaway"])
            ordered.append(item)
        strip.append(ordered)
        note = soup.new_tag("p", attrs={"class": "muse-speed-note"})
        note.string = "點開每一個標題，看該點的事件、推論與應對。"
        strip.append(note)
        title.insert_after(strip)

    # Layout CSS: only when structured rendering was used for at least one layer.
    if structured_used:
        styles = soup.find_all("style")
        if not styles:
            raise ValueError("structured market analysis layout needs a <style> element to append to")
        styles[-1].append(MUSE_ANALYSIS_LAYOUT_CSS)

    return {
        "container_selector": contract["container_selector"],
        "layer_order": expected_keys,
        "layers": receipt,
        "political_scan": political_scan_receipt,
        "visible_sources": False,
        "source_evidence_retained_in_receipt": True,
        "structured_layout": structured_used,
        "takeaway_count": len(takeaways),
    }

def update_market_sentiment_interpretation_preserving_dom(sentiment_section, sentiment_text):
    """Update the existing final sentiment card's text slot without rebuilding its wrapper."""
    if sentiment_section is None:
        raise ValueError("market sentiment section missing from approved mother")
    cards = sentiment_section.select(".sbox")
    if not cards:
        raise ValueError("market sentiment interpretation card missing from approved mother")
    interpretation = cards[-1]
    parts = interpretation.find_all("div", recursive=False)
    if len(parts) != 2 or "label" not in parts[0].get("class", []):
        raise ValueError("market sentiment interpretation mother card must retain label and body slots")
    if parts[0].get_text(" ", strip=True) != "📌 核心解讀":
        raise ValueError("market sentiment interpretation label changed unexpectedly")
    set_leaf_text_preserving_dom(parts[1], sentiment_text, "market sentiment interpretation")
    return interpretation


def apply_market_source_verification_manifest(data: dict, source_manifest: dict) -> dict:
    """Never display fixture quote values as current verified prices when source evidence is pending."""
    report_date = data.get("report_date")
    trading_date = data.get("trading_date")
    if source_manifest.get("report_date") != report_date or source_manifest.get("trading_date") != trading_date:
        raise ValueError("market source verification manifest date does not match report fixture")
    rows = source_manifest.get("rows")
    if source_manifest.get("row_count") != 44 or not isinstance(rows, list) or len(rows) != 44:
        raise ValueError("market source verification manifest must contain exactly 44 rows")
    if source_manifest.get("status") not in {"PASS", "PARTIAL", "PENDING"}:
        raise ValueError("market source verification manifest has an unsupported status")
    keys = {(row.get("group"), row.get("name")) for row in rows}
    if len(keys) != 44 or any(not group or not name for group, name in keys):
        raise ValueError("market source verification manifest has duplicate or unnamed rows")
    verified = pending = closed = 0
    for row in rows:
        group, name = row["group"], row["name"]
        source = (data.get("sector_sources", {}).get(name) if group == "sectors"
                  else (data.get(group, {}).get(name, {}).get("source") or {}))
        row_data_date = (source or {}).get("data_date")
        if row.get("data_date") != row_data_date:
            raise ValueError(f"market source manifest data_date differs from fixture: {name}")
        state = row.get("verification_status")
        if state in {"VERIFIED", "BACKUP_VERIFIED"}:
            if row.get("display_value_matches_saved_observation") is not True:
                raise ValueError(f"verified market row lacks value reconciliation: {name}")
            verified += 1
            continue
        if state == "CLOSED":
            closed += 1
            # Any of the 44 contracted instruments may legitimately have a
            # market holiday on this instrument's expected session date. The official
            # closure evidence is validated upstream in the source manifest.
            if row.get("evidence_status") != "MARKET_CLOSED_OFFICIAL_HOLIDAY_EVIDENCE":
                raise ValueError(f"closed market row lacks verified official holiday evidence: {name}")
            browser_record = row.get("browser_observation_record")
            if not isinstance(browser_record, dict):
                raise ValueError(f"closed market row lacks its browser evidence record: {name}")
            if (browser_record.get("read_status") != "MARKET_CLOSED"
                    or browser_record.get("target_date") != row_data_date
                    or browser_record.get("source_page_fetched") is not True
                    or browser_record.get("prior_observation_reused") is not False
                    or not browser_record.get("closure_evidence_url")
                    or not browser_record.get("closure_evidence_reader_ref")
                    or browser_record.get("closure_evidence_line_start") is None
                    or browser_record.get("closure_evidence_line_end") is None):
                raise ValueError(f"closed market row browser evidence is incomplete: {name}")
            if group == "sectors":
                if name not in data.get("sectors", {}):
                    raise ValueError(f"closed sector missing from report fixture: {name}")
                data["sectors"][name] = "休市"
                sector_source = data.get("sector_sources", {}).get(name)
                if not isinstance(sector_source, dict):
                    raise ValueError(f"closed sector source missing: {name}")
                sector_source["change_display"] = "休市"
            else:
                record = data.get(group, {}).get(name)
                if not isinstance(record, dict):
                    raise ValueError(f"closed market row missing from report fixture: {group}/{name}")
                record["display"] = "休市"
                record["change_display"] = ""
                record["qa_status"] = "market_closed"
            continue
        if state != "PENDING_CURRENT_RUN_BROWSER_OBSERVATION":
            raise ValueError(f"unknown market verification state for {name}: {state}")
        pending += 1
        if group == "sectors":
            if name not in data.get("sectors", {}):
                raise ValueError(f"pending sector missing from report fixture: {name}")
            data["sectors"][name] = "待核實"
            sector_source = data.get("sector_sources", {}).get(name)
            if isinstance(sector_source, dict):
                sector_source["change_display"] = "待核實"
        else:
            record = data.get(group, {}).get(name)
            if not isinstance(record, dict):
                raise ValueError(f"pending market row missing from report fixture: {group}/{name}")
            record["display"] = "待核實"
            record["change_display"] = "待核實"
            record["qa_status"] = "source_observation_pending"
    if (
        verified != source_manifest.get("verified_count")
        or pending != source_manifest.get("pending_count")
        or closed != source_manifest.get("closed_count")
        or verified + pending + closed != 44
    ):
        raise ValueError("market source verification counts do not reconcile")
    expected_status = "PASS" if pending == 0 and closed == 0 else "PARTIAL" if verified else "PENDING"
    if source_manifest.get("status") != expected_status:
        raise ValueError("market source verification status does not match row counts")
    return {"verified_count": verified, "pending_count": pending, "closed_count": closed, "status": expected_status}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--market-source-manifest", help="44-row current-run source verification manifest; pending rows render as 待核實")
    ap.add_argument("--output", required=True)
    ap.add_argument("--candidate-test-output", action="store_true", help="allow output only under production/runs/candidate-validation; never a production preview")
    ap.add_argument("--expected-master-sha", required=True)
    ap.add_argument("--key-levels-live", help="optional live OHLC capture envelope produced by collect_key_levels_ohlc.py")
    ap.add_argument("--price-reactions", help="optional Yahoo Finance earnings reaction capture JSON")
    ap.add_argument("--earnings-consensus-projection", help="optional SHA-pinned TAC-observed earnings consensus projection")
    args=ap.parse_args()
    data=json.loads(Path(args.data).read_text())
    if args.market_source_manifest:
        market_source_status = apply_market_source_verification_manifest(
            data, json.loads(Path(args.market_source_manifest).read_text(encoding="utf-8"))
        )
        print(json.dumps({"market_source_status": market_source_status}, ensure_ascii=False))
    # Gate 0: never trust calendar copies embedded in fixtures or the simulation branch.
    # Fetch origin/main and read both ISO weeks from that immutable main commit only.
    calendar_source = load_authoritative_calendar(data["report_date"], expected_commit=(data.get("run_metadata") or {}).get("main_commit_sha"))
    data.update(project_calendar_data(calendar_source))
    apply_last_week_economic_overrides(data)
    apply_last_week_earnings_actuals(data)
    apply_calendar_impact_overrides(data)
    # Recalculate released cards in both the current week and Monday's prior-week section.
    # Numeric consensus/actual pairs are sufficient; PIT and basis metadata remain disclosures.
    recalculate_released_earnings(
        data, data.get("report_cutoff_taipei") or data["report_date"]
    )
    if args.earnings_consensus_projection:
        consensus_projection=json.loads(Path(args.earnings_consensus_projection).read_text(encoding="utf-8"))
        apply_consensus_projection(data, consensus_projection, calendar_source)
        # Apply pre-release estimates first, then recalculate already-released cards.
        recalculate_released_earnings(
            data, data.get("report_cutoff_taipei") or data["report_date"]
        )
    elif data.get("report_date") == "2026-11-16":
        data["earnings_consensus_projection_status"] = {
            "status": "not_available",
            "source": "main_calendar_only",
            "reason": (
                "The authoritative main W47 calendar contains no accepted EPS/revenue "
                "consensus values. Per SIM-1.3, upcoming earnings cards must display "
                "預期資料尚未取得. Do not read simulation-branch calendar snapshots or infer estimates."
            ),
        }
    report_layer_actuals_applied = apply_report_layer_earnings_actuals(data)
    if report_layer_actuals_applied:
        recalculate_released_earnings(
            data, data.get("report_cutoff_taipei") or data["report_date"]
        )
    report_layer_status_applied = apply_report_layer_earnings_status(data)
    if args.price_reactions:
        reaction_doc=json.loads(Path(args.price_reactions).read_text(encoding="utf-8"))
        reaction_calendar_side = "previous" if datetime.fromisoformat(data["report_date"]).weekday() == 0 else "current"
        if (reaction_doc.get("main_commit_sha") != calendar_source["main_commit_sha"]
                or reaction_doc.get("calendar_blob_sha") != calendar_source[reaction_calendar_side]["blob_sha"]
                or reaction_doc.get("calendar_side", reaction_calendar_side) != reaction_calendar_side):
            raise ValueError("earnings price reaction snapshot does not match the authoritative report-week calendar SHA")
        reaction_map=reaction_doc.get("reactions",{})
        reaction_target = "last_week_earnings" if reaction_calendar_side == "previous" else "earnings"
        for event in data.get(reaction_target,{}).get("events",[]):
            reaction=reaction_map.get(event.get("id"))
            if reaction:
                event["price_reaction"]=reaction.get("display")
                event["price_reaction_source"]=reaction.get("source")
                event["price_reaction_source_url"]=reaction.get("source_url")
    is_live_key_levels = False
    if args.key_levels_live:
        live=json.loads(Path(args.key_levels_live).read_text(encoding="utf-8"))
        if live.get("report_date") != data.get("report_date"):
            raise ValueError("live key-level report_date does not match report JSON")
        is_live_key_levels = (
            bool(live.get("captured_at_taipei"))
            and live.get("captured_at_taipei") != "fixture-only"
            and live.get("source") != "deterministic fixture; not live market data"
        )
        levels=live.get("key_levels")
        if not isinstance(levels, dict) or levels.get("baseline_date") != live.get("trading_date"):
            raise ValueError("live key-level baseline_date/trading_date mismatch")
        required_keys=("dow","sp500","nasdaq","sox","russell2000")
        rows=levels.get("items")
        if not isinstance(rows,list) or [row.get("key") for row in rows] != list(required_keys):
            raise ValueError("live key-level artifact must contain the five required indices in canonical order")
        for row in rows:
            if row.get("trading_date") != live.get("trading_date") or row.get("quote_type") != "cash_index":
                raise ValueError(f"live key-level row has invalid trading date or quote type: {row.get('key')}")
            if not row.get("source_name") or not str(row.get("url","")).startswith("https://"):
                raise ValueError(f"live key-level row missing source attribution: {row.get('key')}")
            if not all(row.get(field) for field in ("s2","s1","p","r1","r2","ohlc")):
                raise ValueError(f"live key-level row missing calculated levels/OHLC: {row.get('key')}")
        data["key_levels"]=levels
    # Explicit CFD index proxies must never render as official/cash index closes.
    rejected_cfd_indices = reject_cfd_cash_index_quotes(data)
    # Fail closed on quote records without a traceable source and item-level date.
    # A top-level trading_date is not evidence that every market item was updated that day.
    market_groups = ["global_markets", "bonds", "fx", "energy", "metals"]
    for group_name in market_groups:
        for item_name, record in data.get(group_name, {}).items():
            source = record.get("source") if isinstance(record, dict) else None
            if not isinstance(source, dict) or not source.get("name") or not source.get("url") or not source.get("data_date"):
                if isinstance(record, dict):
                    record["display"] = "待核實"
                    record["change_display"] = "待核實"
                    record["qa_status"] = "missing_item_source_or_date"
    for key in ["vix", "move", "fear_greed"]:
        record = data.get("risk", {}).get(key, {})
        source = record.get("source") if isinstance(record, dict) else None
        item_date = (source or {}).get("data_date") or record.get("as_of_date") or record.get("as_of")
        if not isinstance(source, dict) or not source.get("name") or (not source.get("url") and not (source.get("quote_type") == "user_supplied_market_quote_screenshot" or (source.get("read_method") == "USER_PROVIDED_CLOSING_SCREENSHOT" and source.get("read_status") == "USER_SCREENSHOT_READ_SUCCESS"))) or not item_date:
            record["display"] = "待核實"
            record["change_display"] = "待核實"
            record["qa_status"] = "missing_item_source_or_date"
    sector_sources = data.get("sector_sources", {})
    for ticker in list(data.get("sectors", {})):
        source = sector_sources.get(ticker, {})
        if not source.get("name") or not source.get("url") or not source.get("data_date"):
            data["sectors"][ticker] = "待核實"
    report_date=datetime.fromisoformat(data["report_date"]).date()
    if data.get("timezone")!="Asia/Taipei": raise SystemExit("timezone mismatch")
    monday = report_date.weekday()==0
    manifest=json.loads(MANIFEST.read_text())
    template_record = manifest["templates"]["monday" if monday else "weekdays"]
    master_path = ROOT / template_record["path"]
    raw = master_path.read_text(encoding="utf-8")
    actual=sha_blob(raw)
    approved=template_record["blob_sha"]
    if actual!=approved or actual!=args.expected_master_sha:
        raise SystemExit(f"MAIN MASTER SHA FAIL actual={actual} manifest={approved} expected={args.expected_master_sha}")
    if report_date.weekday()>=5: raise SystemExit("weekend report date is not allowed")
    report_iso=report_date.isoformat()
    report_label=f"{report_date.year}/{report_date.month:02d}/{report_date.day:02d}"
    report_weekday="一二三四五六日"[report_date.weekday()]
    report_cutoff=str(data.get("report_cutoff_taipei") or f"{report_label} 05:25")
    previous_trade=data.get("trading_date","待核實")
    # Quote baseline date (user, 2027-01-02): previous calendar session day
    # (Monday: previous Friday; Tue-Fri: previous day), not last trading day.
    baseline_date=str(data.get("baseline_date") or (report_date - timedelta(days=3 if monday else 1)).isoformat())
    baseline_note=str(data.get("baseline_note") or (f"（休市，最近收盤 {previous_trade}）" if baseline_date != previous_trade else ""))
    key_levels_date_label = previous_trade[5:].replace("-", "/") if len(previous_trade) == 10 else previous_trade
    report_context=(f"週一版；行情資料基準 {baseline_date}{baseline_note}，休市市場右欄顯示休市，敘事引用最近收盤 {previous_trade}。" if monday else f"週二至週五版；行情資料基準 {baseline_date}{baseline_note}，休市市場右欄顯示休市。")
    soup=BeautifulSoup(raw,"html.parser")
    soup=BeautifulSoup(raw,"html.parser")
    # Remove a legacy hidden test meta tag whose stale text says key levels are unverified.
    # The generated report now includes source-checked five-index S2/S1/P/R1/R2 levels.
    for stale_meta in soup.find_all("meta", attrs={"name": "tac-correction-test"}):
        stale_meta.decompose()
    previous_calendar = calendar_source.get("previous")
    provenance = {"repository": "lion-invlab/lion-invlab.github.io", "branch": "main", "main_commit_sha": calendar_source["main_commit_sha"], "current": {k:v for k,v in calendar_source["current"].items() if k != "payload"}, "previous": ({k:v for k,v in previous_calendar.items() if k != "payload"} if previous_calendar else None), "mode": "READ_ONLY"}
    head_node = soup.select_one("head")
    if head_node is None: raise ValueError("HTML head missing; cannot record authoritative calendar provenance")
    head_node.append(Comment(" TAC_CALENDAR_SOURCE " + json.dumps(provenance, ensure_ascii=False, separators=(",", ":"))))
    fed_title = soup.select_one(".fed-live-title")
    if fed_title: set_text(fed_title, "Fed 限時動態")
    for anchor in soup.select("#tac-assets-panel-3 .energy-card .row > b a"):
        label = anchor.get_text(" ", strip=True)
        if label == "WTI原油期貨": set_text(anchor, "WTI 原油期貨")
        elif label == "Brent原油期貨": set_text(anchor, "Brent 原油期貨")
    # Date/title: update only existing text nodes.
    for node in soup.select(".top .report-date, header .report-date"):
        if node.get_text(strip=True):
            # Keep the approved compact inline header; market-basis detail belongs in report content, not the masthead.
            set_text(node,f"｜{report_label}（{report_weekday}）")
    for node in soup.select(".top .date, header .date, .date-line"):
        if node.get_text(strip=True):
            set_text(node,f"{report_label}（{report_weekday}）")
    for node in soup.select("title"):
        set_text(node,f"TAC 投資早報｜{report_label}")
    # Refresh the date shown in the "今日觀察重點" section title.
    focus_heading = soup.select_one(".today-focus-title")
    if focus_heading:
        heading_text = focus_heading.get_text(" ", strip=True)
        if "今日觀察重點" in heading_text:
            heading_text = f"今日觀察重點｜{report_label}（{report_weekday}）"
        set_text(focus_heading, heading_text)
    # The mother template carries a historical report-date meta tag; replace it for every daily build.
    report_date_meta = soup.select_one('meta[name="report-date"]')
    if report_date_meta:
        report_date_meta["content"] = report_iso
    # Enforce the mother-locked daily-report boundary: no one-off DOM/CSS injection is allowed.
    # Extraordinary-event content must first have a mother-owned slot and an approved CSS contract.
    special = data.get("special_focus")
    if special:
        raise ValueError(
            "special_focus cannot be injected into the daily report: no mother-owned slot is approved; "
            "refusing to append custom DOM or CSS"
        )

    # Update the approved summary card's text slot without changing wrappers.
    bluf=unique(soup,"#overview > section.grid.two > article.card.bluf","summary")
    summary=unique(bluf, ".key, .bluf-content, p","summary content")
    summary_title = validate_summary_title(data.get("summary_title"))
    set_text(unique(bluf, "h1", "summary headline"), summary_title)
    populate_summary_points_preserving_dom(summary, data.get("summary_points"))
    summary_source_receipt = remove_visible_sources_from_summary(bluf)
    # Fill the five independent article layers only through Manifest-approved mother slots.
    market_analysis_receipt = populate_market_analysis_preserving_dom(soup, data, manifest)
    # Market sentiment narrative: replace the dedicated final interpretation card,
    # not metric source/disclosure blocks (the mother template has no paragraph slot).
    sent=unique(soup,"#sentiment","sentiment")
    interpretation = update_market_sentiment_interpretation_preserving_dom(sent, data["sentiment"])
    rendered_summary_title = unique(bluf, "h1", "summary headline").get_text(" ", strip=True)
    if rendered_summary_title != summary_title or rendered_summary_title in SUMMARY_HEADING_LABELS:
        raise ValueError("summary headline failed semantic DOM verification")
    if data.get("sentiment") and data["sentiment"] not in interpretation.get_text(" ", strip=True):
        raise ValueError("market sentiment interpretation did not render from current report data")
    if "10/27 已核實" in sent.get_text(" ", strip=True):
        raise ValueError("stale mother-template sentiment interpretation remains")
    # Rebuild every news card's complete data-bearing fields from the current JSON.
    # Never retain mother-template source URLs, publication timestamps or report-window labels.
    from urllib.parse import urlparse
    # Derive the report-specific news window before rendering either news section.
    news_window_start = (report_date - timedelta(days=3 if monday else 1)).strftime("%Y/%m/%d")
    news_window_start_label = news_window_start + " 12:00"
    news_cutoff = str(data.get("news_cutoff_taipei") or report_cutoff)
    try:
        news_cutoff_dt = datetime.strptime(news_cutoff[:16], "%Y-%m-%d %H:%M")
    except ValueError as exc:
        raise ValueError("news_cutoff_taipei must be an explicit Taipei YYYY-MM-DD HH:MM timestamp") from exc
    news_start_dt = datetime.strptime(news_window_start + " 12:00", "%Y/%m/%d %H:%M")
    if news_cutoff_dt < news_start_dt:
        raise ValueError("news cutoff precedes the Monday/weekday news-window start")
    news_window_end_label = news_cutoff_dt.strftime("%Y/%m/%d %H:%M")
    news_window_label = f"{news_window_start_label}–{news_window_end_label}（台灣時間）"
    for section_id, items_key, expected, section_label in [
        ("global-focus","focus_news",5,"全球焦點"),
        ("headlines","headlines",10,"市場熱門頭條")
    ]:
        box=unique(soup,f"#{section_id}",section_id)
        nodes=box.select(".newsitem")
        items=data[items_key]
        if len(items)!=expected:
            raise ValueError(f"{items_key}: expected exactly {expected} current records, got {len(items)}")
        if len(nodes)<expected:
            raise ValueError(f"{section_id}: mother cards {len(nodes)} < {expected}")
        for idx,item in enumerate(items):
            if not item.get("title") or not item.get("summary") or not item.get("url") or not item.get("published_at_tw"):
                raise ValueError(f"{items_key}[{idx}]: title/summary/url/published_at_tw required")
            if not str(item["url"]).startswith("https://"):
                raise ValueError(f"{items_key}[{idx}]: non-HTTPS source URL")
            node=nodes[idx]
            title=unique(node,".news-title, h3, h4, strong",f"{section_id}[{idx}] title")
            prefix=(f"{idx+1}. " if section_id=="global-focus" else f"{idx+1:02d}｜")
            set_text(title,prefix+item["title"])
            summary_nodes=node.select(".news-summary, p, .summary")
            if not summary_nodes:
                raise ValueError(f"{section_id}[{idx}]: summary slot missing")
            set_text(summary_nodes[0],item["summary"])
            meta=unique(node,".newsmeta",f"{section_id}[{idx}] source metadata")
            meta.clear()
            host=urlparse(item["url"]).hostname or "原始來源"
            source=soup.new_tag("a",href=item["url"],target="_blank",rel="noopener")
            published_source = str(item.get("published_at_source") or item['published_at_tw'])
            source_timezone = str(item.get("source_timezone") or "Asia/Taipei")
            published_display = f"{published_source} {source_timezone}" if source_timezone == "Asia/Taipei" else f"{published_source} {source_timezone}（台灣 {item['published_at_tw']}）"
            updated_source = str(item.get("updated_at_source") or item.get("updated_at_tw") or "原文未標示")
            updated_tw = str(item.get("updated_at_tw") or "原文未標示")
            updated_display = updated_source if ("未標示" in updated_source or "未提供絕對時間" in updated_source) else f"{updated_source}（台灣 {updated_tw}）"
            source.string=f"{host}｜原文發布 {published_display}｜最後更新 {updated_display}｜閱讀原文 ↗"
            meta.append(source)
        # Keep the report date and window visible in both news section headers.
        panel_meta=box.select_one(".tab-panel-meta")
        if panel_meta:
            set_text(panel_meta,f"{section_label}｜報告日期 {report_label}｜新聞時間窗：{news_window_label}")
        warning=box.select_one(".news-window-warning")
        if warning and section_id=="global-focus":
            set_text(warning,f"新聞時間窗｜{news_window_label}（台灣時間）。以下 5 則逐則列出發布時間與原始來源；不以行情報價或波動率數據充當新聞。")
    # Replace stale mother-template market snapshot labels; never leave its old 10/23 dates.
    for section_id, section_label in [
        ("global-markets", "全球主要股市"),
        ("bonds", "美債殖利率"),
        ("fx", "外匯"),
        ("tac-assets-panel-3", "能源期貨"),
        ("tac-assets-panel-4", "貴金屬期貨"),
    ]:
        section = unique(soup, f"#{section_id}", section_label)
        for meta in section.select(".tab-panel-meta"):
            set_text(meta, f"{section_label}｜資料基準 {baseline_date}{baseline_note}；各項報價均附資料日期與來源，來源不完整者不納入比較。" )
        for detail in section.select("details.source-details"):
            body = detail.select_one(".source")
            if body:
                set_text_preserving_child_elements(body, f"本區資料基準：{baseline_date}{baseline_note}。逐項來源與報價日期需以當次資料快照核對；若該項未附可核實來源，不沿用母版舊來源，該項不列入本次比較並列入待補資料清單。" )
    # Region quote rows are separate DOM nodes from the U.S. market tab.
    region_rows = {
        "香港恆生指數":"香港恆生指數", "上海綜合指數":"上海綜合指數", "深證成指":"深證成指",
        "日經 225":"日經225", "日經225":"日經225", "韓國 KOSPI":"韓國 KOSPI", "韓國KOSPI":"韓國 KOSPI", "台灣加權指數":"台灣加權指數",
        "新加坡海峽時報指數 STI":"新加坡海峽時報指數 STI", "澳洲 S&P/ASX 200":"澳洲 S&P/ASX 200",
        "英國 FTSE 100":"英國 FTSE 100", "英國FTSE 100":"英國 FTSE 100", "德國 DAX":"德國 DAX", "德國DAX":"德國 DAX", "法國 CAC 40":"法國 CAC 40", "法國CAC 40":"法國 CAC 40",
        "STOXX Europe 600":"STOXX Europe 600",
    }
    # The two approved mothers expose regional quotes in different, SHA-locked DOM locations.
    # Monday retains legacy regional panels; Tue-Fri uses the three native global-market tabs.
    region_panel_specs = [
        ("#asia" if monday else "#tac-global-panel-1", "亞洲", 0),
        ("#tac-region-panel-2" if monday else "#tac-global-panel-2", "歐洲", 1),
    ]
    for selector, region_label, comment_index in region_panel_specs:
        panel = unique(soup, selector, f"{region_label} regional quote panel")
        for row in panel.select(".row"):
            label_node = row.select_one("a.global-index-link")
            if not label_node:
                continue
            key = region_rows.get(label_node.get_text(" ", strip=True))
            if not key:
                continue
            record = data.get("global_markets", {}).get(key, {})
            values = row.select("span.r")
            if len(values) >= 2:
                set_text(values[0], record.get("display", "待核實"))
                change = str(record.get("change_display", "待核實"))
                set_text(values[1], change)
                state = "up" if change.startswith("+") else "down" if change.startswith(("−", "-")) else "flat"
                values[1]["class"] = ["r", state] if change != "待核實" else ["r", "warn"]
        meta = panel.select_one(".tab-panel-meta")
        if meta:
            set_text(meta, f"{region_label}市場｜逐項行情以各自資料日期及來源註記；未附來源者不納入本次比較。" )
        for details_node in panel.select("details.source-details, details.region-source"):
            body = details_node.select_one(".source")
            if body:
                body.clear()
                for label, record in data.get("global_markets", {}).items():
                    if label not in region_rows:
                        continue
                    src = record.get("source") if isinstance(record, dict) else None
                    if isinstance(src, dict) and src.get("name") and src.get("url") and src.get("data_date"):
                        body.append(f"{label}｜{src['name']}｜{src['data_date']}｜")
                        body.append(source_link(src["url"], "來源"))
                        body.append("；")
    # All observation cards use the same semantic DOM: bold 📌 heading + line break + paragraph.
    # Target the active global-market tab panels explicitly; the former #asia / #tac-region-panel-2
    # selectors belonged to legacy region tabs and left the visible Asia tab stale.
    narrative_targets = [
        ("#tac-global-panel-0", "📌 美股觀察", "global_markets", 0),
        ("#tac-global-panel-1", "📌 亞股觀察", "global_markets", 1),
        ("#tac-global-panel-2", "📌 歐股觀察", "global_markets", 2),
        ("#asia", "📌 亞股摘要", "global_markets", 1),
        ("#tac-region-panel-2", "📌 歐股摘要", "global_markets", 2),
        ("#tac-assets-panel-0", "📌 產業觀察", "sectors", None),
        ("#bonds", "📌 債券觀察", "bonds", None),
        ("#fx", "📌 匯率觀察", "fx", None),
        ("#tac-assets-panel-3", "📌 原油觀察", "energy", None),
        ("#tac-assets-panel-4", "📌 貴金屬觀察", "metals", None),
    ]
    required_observations = [
        ("#tac-global-panel-1", "📌 亞股觀察", 1),
        ("#tac-global-panel-2", "📌 歐股觀察", 2),
    ]
    comments = data.get("market_comments", {}).get("global_markets", [])
    for selector, heading, idx in required_observations:
        section = unique(soup, selector, heading)
        note = unique(section, ".market-reason", heading + " card")
        value = comments[idx] if idx < len(comments) else ""
        if not str(value).strip():
            raise ValueError(heading + " content missing from report data")
        set_market_observation(note, heading, value)
    for selector, heading, group_key, idx in narrative_targets:
        if selector in {"#tac-global-panel-1", "#tac-global-panel-2"}:
            continue
        section = soup.select_one(selector)
        if section is None:
            continue
        note = section.select_one(".market-reason")
        if note:
            if group_key == "global_markets":
                comments = data.get("market_comments", {}).get(group_key, [])
                value = comments[idx] if idx is not None and idx < len(comments) else ""
            else:
                value = data.get("market_comments", {}).get(group_key, "")
            if value:
                set_market_observation(note, heading, value)
    # Ensure all quote cards carry current per-item dates in the visible heading.
    # Current report label belongs to source link and section only; never duplicate timezone suffixes.
    for market_section in soup.select("#global-markets, #bonds, #fx, #tac-assets-panel-3, #tac-assets-panel-4"):
        meta_node = market_section.select_one(".tab-panel-meta")
        if meta_node:
            title_text = market_section.select_one(".tac-section-heading h2, .title")
            title_label = title_text.get_text(" ", strip=True) if title_text else "市場行情"
            set_text(meta_node, f"{title_label}｜資料基準 {baseline_date}{baseline_note}；休市市場右欄顯示休市，各品項日期與交易型態依來源逐項列示。")
    # Refresh report masthead, status banner and footer for this report date.
    for node in soup.select(".top .status, header .status, .status"):
        if node.get_text(strip=True):
            set_text(node, f"{report_label}（{report_weekday}）｜{'週一審核版' if monday else '週二至週五審核版'}；行情資料基準 {baseline_date}{baseline_note}，各指標依項目日期與來源判讀")
    review_notice = "本頁為 Main 專用審核版，正式首頁尚未更新；正式發布須經使用者明確核准。"
    scope_note = (
        f"五項關鍵價位採 {key_levels_date_label} 同日現金指數 OHLC 人工覆核，依傳統多空分水嶺公式計算 S2/S1/P/R1/R2；"
        f"其餘44項行情、新聞與行事曆為 {report_cutoff} 查核快照"
        if is_live_key_levels else
        "本版依同一 Run 鎖定資料與核准來源製作，並非即時行情畫面"
    )
    for node in soup.select(".top-warning"):
        set_text(node, "⚠️ Main 審核版｜正式首頁尚未更新")
    for node in soup.select(".tac-side-foot"):
        text_nodes = [child for child in node.contents if isinstance(child, str) and child.strip()]
        if len(text_nodes) != 2:
            raise ValueError(f"Expected two approved leaf text nodes in .tac-side-foot; found {len(text_nodes)}")
        text_nodes[0].replace_with("TAC 投資早報")
        text_nodes[1].replace_with("Main 審核版｜正式首頁尚未更新")
    for warning in soup.select(".data-sync-warning"):
        set_text(warning, f"Main 審核版｜報告日期 {report_iso}｜{scope_note}。{review_notice} 來源或日期不足的行情依其狀態標示，不得以待補資料冒充已核實。")
    footer = soup.select_one("footer.footer")
    if footer:
        set_text(footer, f"TAC 投資早報｜{report_label}（{report_weekday}）審核版｜行情資料基準 {baseline_date}{baseline_note}｜{scope_note}；{review_notice}。資訊整理，不構成投資建議。")
    # Remove duplicate timezone suffix from preformatted window label.
    news_window_label = news_window_label.replace("（台灣時間）", "")
    # The three Today Focus tabs are updated atomically below; do not clear their approved DOM here.
    # Update only the explicitly historical FactSet snapshot; its historical date remains intentional.
    # Update existing global-market value slots by exact Chinese label.
    gm=unique(soup,"#global-markets","global markets")
    for label,record in data["global_markets"].items():
        normalized_label = normalize_market_label(label)
        rows=[r for r in gm.select(".row") if normalized_label in normalize_market_label(r.get_text(" ",strip=True))]
        if len(rows)!=1: raise ValueError(f"global market row {label!r} count={len(rows)}")
        vals=rows[0].select("span.r")
        if len(vals)<1: raise ValueError(f"global market value slot missing: {label}")
        set_text(vals[0],record.get("display","待核實"))
        if len(vals)>1 and record.get("change_display") is not None:
            set_text(vals[1],record["change_display"])
    # Industry ETF rows: keep exact original 11 rows and order by verified % change.
    sectors=unique(soup,"#tac-assets-panel-0","sector panel")
    sector_rows=sectors.select(".sector-row")
    if len(sector_rows)!=11: raise ValueError(f"sector row count={len(sector_rows)}")
    for row in sector_rows:
        ticker_match=re.search(r"\b(XLK|XLY|XLB|XLU|XLI|XLV|XLF|XLC|XLRE|XLP|XLE)\b",row.get_text(" ",strip=True))
        if not ticker_match: raise ValueError("unidentified sector ETF row")
        ticker=ticker_match.group(1)
        slot=unique(row,"span.r",f"ETF {ticker} value")
        set_text(slot,data["sectors"].get(ticker,"待核實"))
    # Sort verified daily changes descending; unknown values stay after verified rows.
    # Python's stable sort preserves the original ETF order when changes are equal.
    def sector_ticker(row):
        match=re.search(r"\b(XLK|XLY|XLB|XLU|XLI|XLV|XLF|XLC|XLRE|XLP|XLE)\b",row.get_text(" ",strip=True))
        if not match: raise ValueError("unidentified sector ETF row during ranking")
        return match.group(1)
    def sector_change(row):
        raw=row.select_one("span.r").get_text(strip=True)
        normalized=raw.replace("%","").replace("−","-").replace("－","-").replace("+","").strip()
        if not re.fullmatch(r"-?\d+(?:\.\d+)?",normalized):
            return None
        return float(normalized)
    ranked=[]
    for row in sector_rows:
        ticker=sector_ticker(row)
        change=sector_change(row)
        ranked.append((row,ticker,change))
    ranked.sort(key=lambda item: (item[2] is None, -(item[2] if item[2] is not None else 0)))
    ranked_rows_for_source = [row for row, _, _ in ranked]
    # Sector source list explicitly calls out every item without complete provenance.
    sector_meta = soup.select_one("#tac-assets-panel-0 .tab-panel-meta")
    if sector_meta:
        set_text(sector_meta, (f"11檔產業ETF｜資料基準 {baseline_date}{baseline_note}｜休市列右欄顯示休市" if all(str(v).strip()=="休市" for v in data.get("sectors",{}).values()) else f"11檔產業ETF單日漲跌幅｜{previous_trade}美股收盤｜所有列示項目均附可追溯來源與資料日期；缺漏者不納入排序") )
    sector_source = soup.select_one("#tac-assets-panel-0 details .source")
    if sector_source:
        sector_source.clear()
        for ticker in [x[1] for x in ranked]:
            src = data.get("sector_sources", {}).get(ticker, {})
            if src.get("name") and src.get("url") and src.get("data_date"):
                sector_source.append(f"{ticker}｜{src['name']}｜{src['data_date']}｜")
                sector_source.append(source_link(src["url"], "來源"))
                sector_source.append("；")
            else:
                sector_source.append(f"{ticker}｜待核實（缺來源或資料日期）；")
    sector_list=sector_rows[0].parent
    for rank,(row,ticker,change) in enumerate(ranked, start=1):
        rank_node=unique(row,".rank",f"ETF {ticker} rank")
        set_text(rank_node,str(rank))
        value_node=unique(row,"span.r",f"ETF {ticker} value")
        if change is None and value_node.get_text(strip=True) == "休市":
            value_node["class"]=["r","flat"]  # baseline-date closure
        elif change is None:
            set_text(value_node,"待核實")
            value_node["class"]=["r","pending"]
        else:
            value_node["class"]=["r","up" if change>0 else "down" if change<0 else "flat"]
        sector_list.append(row)
    # Hard gate: displayed order, rank labels and values must agree.
    displayed=sector_list.select(".sector-row")
    if len(displayed)!=11:
        raise ValueError(f"sector ranking output count={len(displayed)}")
    displayed_tickers=[]
    displayed_changes=[]
    for expected_rank,row in enumerate(displayed,start=1):
        rank_text=unique(row,".rank","sector rank").get_text(strip=True)
        if rank_text!=str(expected_rank):
            raise ValueError(f"sector rank mismatch: expected {expected_rank}, got {rank_text}")
        displayed_tickers.append(sector_ticker(row))
        displayed_changes.append(sector_change(row))
    expected_tickers=[ticker for _,ticker,_ in ranked]
    if displayed_tickers!=expected_tickers:
        raise ValueError("sector ETF DOM order differs from computed ranking order")
    verified=[x for x in displayed_changes if x is not None]
    if verified!=sorted(verified,reverse=True):
        raise ValueError("sector ETF order is not descending by verified daily change")
    first_pending=next((i for i,x in enumerate(displayed_changes) if x is None),len(displayed_changes))
    if any(x is not None for x in displayed_changes[first_pending:]):
        raise ValueError("verified sector ETF appears after an unverified ETF")
    # The sector ETF panel also carries source prose and a dated heading; refresh both.
    sector_meta = sectors.select_one(".tab-panel-meta")
    if sector_meta:
        set_text(sector_meta, (f"11檔產業ETF｜資料基準 {baseline_date}{baseline_note}｜休市列右欄顯示休市" if all(str(v).strip()=="休市" for v in data.get("sectors",{}).values()) else f"11檔產業ETF單日漲跌幅｜{previous_trade}美股收盤｜已核實項目依單日漲跌幅降序；未核實項目列後"))
    sector_source = sectors.select_one("details.sector-source .source") or sectors.select_one("details.source-details .source")
    if sector_source:
        sector_source.clear()
        verified_sector_lines = []
        for ticker in [sector_ticker(row) for row in ranked_rows_for_source]:
            item = data.get("sector_sources", {}).get(ticker, {})
            if item.get("name") and item.get("url") and item.get("data_date"):
                sector_source.append(f"{ticker}｜{item['name']}｜{item['data_date']}｜")
                sector_source.append(source_link(item["url"], "原始來源"))
                sector_source.append("；")
        pending_tickers = [ticker for ticker in data.get("sectors", {}) if ticker not in data.get("sector_sources", {})]
        if pending_tickers:
            sector_source.append("未核實（缺來源／日期，未沿用母版數據）： " + "、".join(pending_tickers))
    # Date and item provenance in every region tab are updated from the same records.
    for selector, _, _ in region_panel_specs:
        panel = soup.select_one(selector)
        if panel:
            region_meta = panel.select_one(".tab-panel-meta")
            if region_meta:
                set_text(region_meta, f"{selector}｜市場報價資料基準 {baseline_date}{baseline_note}；無逐項來源與日期者不納入本次比較。" )
    # Classify global market moves according to the report color convention (rise red, fall green).
    for row in gm.select(".row"):
        spans = row.select("span.r")
        if len(spans) >= 2:
            change = spans[1].get_text(strip=True)
            state = "up" if change.startswith("+") else "down" if change.startswith(("−", "-")) else "flat"
            spans[1]["class"] = ["r", state] if change != "待核實" else ["r", "warn"]
    # Replace all remaining old source paragraphs in risk and market cards with current evidence state.
    # Refresh quote metadata for every instrument group; unresolved rows are explicitly listed.
    for group_id, records in [
        ("global-markets", data.get("global_markets", {})),
        ("bonds", data.get("bonds", {})),
        ("fx", data.get("fx", {})),
        ("tac-assets-panel-3", data.get("energy", {})),
        ("tac-assets-panel-4", data.get("metals", {})),
    ]:
        group = soup.select_one("#" + group_id)
        if not group:
            continue
        summary = []
        for instrument, record in records.items():
            source = record.get("source") if isinstance(record, dict) else None
            if isinstance(source, dict) and source.get("name") and source.get("url") and source.get("data_date"):
                summary.append((record.get("display_name") or instrument, source, record.get("contract_label")))
        for details_node in group.select("details.source-details"):
            source_node = details_node.select_one(".source")
            if source_node:
                source_node.clear()
                if summary:
                    for instrument, source, contract_label in summary:
                        source_node.append(f"{instrument}｜{source['name']}｜")
                        if contract_label:
                            source_node.append(f"合約：{contract_label}｜")
                        source_node.append(f"{source['data_date']}｜")
                        source_node.append(source_link(source["url"], source.get("link_label", "歷史數據")))
                        if source.get("note") and source.get("note") != STAGE2_BOOTSTRAP_NOTE:
                            source_node.append(f"｜補充：{source['note']}")
                        source_node.append("；")
                else:
                    source_node.append("本區沒有具備來源、URL 與逐項資料日期的可核實報價；相關列不納入本次比較。")
    # Bonds, FX, oil and metals are exact-label bindings.
    for container_id,records in [("bonds",data["bonds"]),("fx",data["fx"]),("tac-assets-panel-3",data["energy"]),("tac-assets-panel-4",data["metals"])]:
        container=unique(soup,f"#{container_id}",container_id)
        for label,record in records.items():
            # Display labels may add Latin/Chinese spacing (e.g. "WTI 原油期貨").
            # Match the stable semantic label independent of presentation whitespace.
            normalized_label="".join(str(label).split())
            rows=[r for r in container.select(".row")
                  if normalized_label in "".join(r.get_text(" ",strip=True).split())]
            if len(rows)!=1: raise ValueError(f"{container_id}/{label}: rows={len(rows)}")
            contract_label = record.get("contract_label")
            source_meta = record.get("source") or {}
            label_link = rows[0].select_one("b a")
            if contract_label:
                update_contract_link_label(label_link, contract_label, source_meta, record.get("instrument_url"), instrument_key=label, display_name=record.get("display_name"))
            elif label_link and str(source_meta.get("url") or "").startswith("https://"):
                # The visible instrument link must open the exact source page used for its quote.
                label_link["href"] = source_meta["url"]
                label_link["target"] = "_blank"
                label_link["rel"] = "noopener"
            vals=rows[0].select("span.r")
            if not vals: raise ValueError(f"missing value {container_id}/{label}")
            set_text(vals[0],record.get("display","待核實"))
            if len(vals)>1 and record.get("change_display") is not None:
                change_text = str(record["change_display"]).strip()
                set_text(vals[1], change_text)
                # TAC convention: positive/rising = red (.up); negative/falling = green (.down).
                # Recompute the semantic class from the refreshed value; never retain stale mother-template classes.
                numeric_change = re.match(r"^[+＋]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)", change_text)
                negative_change = re.match(r"^[-−－]\s*([0-9][0-9,]*(?:\.[0-9]+)?)", change_text)
                for cls in ("up", "down", "flat"):
                    if cls in vals[1].get("class", []):
                        vals[1]["class"].remove(cls)
                current_classes = list(vals[1].get("class", []))
                if negative_change:
                    current_classes.append("down")
                elif numeric_change:
                    amount = float(numeric_change.group(1).replace(",", ""))
                    current_classes.append("flat" if amount == 0 else "up")
                else:
                    current_classes.append("pending")
                vals[1]["class"] = current_classes
    # Validate TAC directional colors by visible label after contract codes are moved to source disclosures.
    for container_id, records in [("bonds", data["bonds"]), ("fx", data["fx"]),
                                  ("tac-assets-panel-3", data["energy"]), ("tac-assets-panel-4", data["metals"])]:
        container = unique(soup, f"#{container_id}", container_id)
        for label, record in records.items():
            if record.get("change_display") is None:
                continue
            normalized_label = "".join(str(record.get("display_name") or label).split())
            row = next((r for r in container.select(".row")
                        if normalized_label in "".join(r.get_text(" ", strip=True).split())), None)
            if row is None:
                raise ValueError(f"{container_id}/{label}: directional QA row missing")
            change = row.select("span.r")
            if len(change) < 2:
                raise ValueError(f"{container_id}/{label}: directional QA change span missing")
            cls = change[1].get("class", [])
            value = str(record["change_display"]).strip()
            parsed_change = re.match(r"^([+＋\\-−－]?)\\s*([0-9][0-9,]*(?:\\.[0-9]+)?)", value)
            if parsed_change:
                sign = parsed_change.group(1)
                amount = float(parsed_change.group(2).replace(",", ""))
                expected = "down" if sign in ("-", "−", "－") else "flat" if amount == 0 else "up"
            else:
                expected = None
            if expected and expected not in cls:
                raise ValueError(f"{container_id}/{label}: TAC direction class mismatch for {value}: {cls}, expected {expected}")
    # Refresh risk quote value, move, source and date together. Never retain mother-template quote annotations.
    for key,label in [("vix","VIX"),("move","MOVE")]:
        record = data["risk"][key]
        rows=[r for r in sent.select(".sbox") if (r.select_one(".label-en") and r.select_one(".label-en").get_text(" ",strip=True).strip()==label)]
        if not rows: raise ValueError(f"{label} row not found")
        source = record.get("source") or {}
        is_verified = bool(source.get("name") and source.get("data_date") and (source.get("url") or source.get("quote_type") == "user_supplied_market_quote_screenshot" or (source.get("read_method") == "USER_PROVIDED_CLOSING_SCREENSHOT" and source.get("read_status") == "USER_SCREENSHOT_READ_SUCCESS")))
        # A dated user-supplied closing screenshot is valid backup evidence even
        # when the Investing.com historical row / as_of_date is unavailable.
        # Do not let the missing primary-page date override the explicit screenshot
        # evidence already accepted above.
        screenshot_close_verified = bool(
            key == "move"
            and source.get("read_method") == "USER_PROVIDED_CLOSING_SCREENSHOT"
            and source.get("read_status") == "USER_SCREENSHOT_READ_SUCCESS"
            and source.get("user_screenshot_observation", {}).get("status") == "BACKUP_VERIFIED_USER_CLOSING_SCREENSHOT"
            and source.get("user_screenshot_observation", {}).get("value") is not None
            and source.get("data_date")
        )
        if key == "move" and str(record.get("as_of_date", "")).startswith("未取得") and not screenshot_close_verified:
            is_verified = False
        if screenshot_close_verified:
            # A dated, verified closing screenshot is valid backup evidence. Restore its captured close/change after any pending manifest overlay.
            record["display"] = f'{float(source.get("close_value")):.2f}'
            record["change_display"] = f'{float(source.get("daily_change_percent")):+.2f}%'
            is_verified = True
        if not is_verified:
            record["display"] = "待核實"
            record["change_display"] = "待核實"
        for row in rows:
            # Preserve the approved mother-template MOVE destination even when the
            # dated value itself is supported by a user-supplied screenshot. The link
            # opens the instrument page; source details below continue to identify
            # the actual evidence type and must not imply that this run scraped it.
            if key == "move":
                title_link = row.select_one(".label a.tac-market-link")
                if title_link and not title_link.get("href"):
                    title_link["href"] = "https://hk.investing.com/indices/ice-bofaml-move"
            strong=row.select("strong")
            if not strong: raise ValueError(f"{label} value slot missing")
            set_text(strong[-1],record.get("display","待核實"))
            change_nodes = row.select(".up, .down, .warn, .flat")
            if change_nodes:
                change_node = change_nodes[0]
                set_text(change_node,record.get("change_display","待核實"))
                change_text = str(record.get("change_display","待核實"))
                change_state = "up" if change_text.startswith("+") else "down" if change_text.startswith(("−","-")) else "flat"
                change_node["class"] = [change_state] if change_text != "待核實" else ["warn"]
            source_node = row.select_one(".source-details .source")
            if source_node:
                source_node.clear()
                if is_verified:
                    source_node.append(f'{source.get("name")}｜資料日期 {source.get("data_date")}｜')
                    if source.get("url"):
                        source_node.append(source_link(source["url"], "查看原始資料"))
                    if source.get("note") and source.get("note") != STAGE2_BOOTSTRAP_NOTE:
                        source_node.append("｜" + str(source["note"]))
                else:
                    reason = "來源或資料日期未核實，母版舊數值及變動率已清除。"
                    if record.get("as_of_date"):
                        reason = str(record["as_of_date"]) + "；" + reason
                    source_node.append(reason)
    fg=sent.select(".cnn-fg-preview")
    if fg:
        score=fg[0].select_one(".fg6-score-main")
        if score: set_text(score,data["risk"]["fear_greed"].get("display","待核實"))
    # FedWatch: preserve the mother template's two probability-card slots.
    fed=unique(soup,"#fed .fed-live-watch","FedWatch panel")
    fedwatch_layout_note = populate_fedwatch_two_slots(fed, data)
    ts=data["fedwatch"].get("updated_at_tw","未取得 05:25 前快照")
    for span in fed.select(".fc-split-head span"):
        if "資料時間" in span.get_text() or "官方截圖" in span.get_text() or "Investing.com" in span.get_text():
            set_text(span,f"Fed Rate Monitor｜{ts}")
    # Replace stale mother-template disclaimer with the actual verified snapshot state.
    snapshot_note = f"Investing.com Fed Rate Monitor｜目標會議 {data['fedwatch'].get('target_meeting','待核實')}｜更新時間 {ts}。" + ((" " + fedwatch_layout_note) if fedwatch_layout_note else "")
    snapshot_detail = fed.select_one("details")
    if snapshot_detail:
        detail_body = snapshot_detail.select_one("div")
        if detail_body:
            set_text(detail_body, snapshot_note + " 本版採頁面所列機率分布，非舊截圖或自行估算。")
    source_line = fed.select_one(".fc-source")
    if source_line:
        for text_node in list(source_line.find_all(string=True)):
            if "本次資料截點未取得可核實的機率快照" in str(text_node):
                text_node.replace_with("｜" + snapshot_note)
    # Replace current-week calendar cards from the current W46 records.
    def dateparts(v):
        try:
            z=datetime.fromisoformat(v); return z.strftime("%m/%d"), z.strftime("%H:%M") if z.hour or z.minute else "時間未確認"
        except Exception: return "日期待核實","時間未確認"
    def groupkey(x):
        return classify_calendar_group(x, report_iso, report_cutoff)
    def startext(x):
        n=max(0,min(5,int(x.get("stars") or 0))); return "★"*n+"☆"*(5-n)
    def putfield(card,label,value):
        candidates = {"市場影響": {"市場影響", "觀察重點"}}.get(label, {label})
        matches = [field for field in card.select(".econ-field")
                   if field.select_one("label") and field.select_one("label").get_text(strip=True) in candidates]
        if len(matches) != 1:
            raise ValueError(f"economic card field {label!r}: expected exactly one match, got {len(matches)}")
        field = matches[0]
        lab = field.select_one("label")
        if lab.get_text(strip=True) == "觀察重點":
            set_text(lab, "市場影響")
        value_node = field.select_one(".econ-value")
        if value_node is None:
            raise ValueError("economic card value node missing: " + label)
        set_text(value_node, value if value is not None else "未提供")
    cal=unique(soup,"#calendar","economic calendar")
    econ=data.get("calendar",{}).get("events",[])
    if not econ: raise ValueError("current-week economic calendar data missing")
    title=cal.select_one(".title small")
    if title: set_text(title,"%s～%s｜%s｜資料截點 %s 台灣時間" % (data["calendar"]["week_start"],data["calendar"]["week_end"],data["calendar"]["week_id"],report_cutoff))
    panels=unique(cal,".week-econ-panels","economic panels")
    econ_templates=panels.select("details.econ-event")
    template=next((c for c in econ_templates if len(c.select(".econ-field"))>=5 and any(
        f.select_one("label") and f.select_one("label").get_text(strip=True) in {"市場影響","觀察重點"}
        for f in c.select(".econ-field")
    )),None)
    if template is None: raise ValueError("five-zone economic calendar template missing from approved Monday mother")
    validate_economic_card(template, "approved current-week economic prototype", "econ-toggle")
    template_html=str(template)  # freeze the approved prototype before replacing any list instances
    econ_groups=panels.select(":scope > .calendar-status-group")
    if len(econ_groups)!=3: raise ValueError(f"economic calendar must retain exactly three mother status groups; found {len(econ_groups)}")
    for group in econ_groups:
        if group.select_one(".calendar-status-heading") is None:
            raise ValueError("economic calendar mother status heading missing")
    for group,(key,label) in zip(econ_groups,[("today","今日公布"),("upcoming","即將公布"),("published","已公布")]):
        items=[x for x in econ if groupkey(x)==key]
        heading=group.select_one(".calendar-status-heading")
        display_label = ("已公布／待核實" if key=="published" and any(x.get("_calendar_publication_state")!="released" for x in items) else ("即將公布／含已延期、已取消" if key=="upcoming" and any(x.get("_calendar_publication_state") in ("postponed","cancelled") for x in items) else label))
        set_calendar_status_heading(heading,f"{display_label}｜重要性★★★★☆以上（{len(items)}項）",key)
        listing=group.select_one(".econ-event-list")
        if listing is None:
            empty=group.select_one(".calendar-status-empty")
            if empty is None: raise ValueError(f"economic calendar {key} group has neither event-list nor empty-state slot")
            if not items:
                set_text(empty,"目前沒有符合本分頁條件的已核實重要經濟事件。")
                continue
            classes=[c for c in empty.get("class",[]) if c!="calendar-status-empty"]
            empty["class"]=classes+["econ-event-list"]
            listing=empty
        reset_calendar_listing(listing,"econ-event","目前沒有符合本分頁條件的已核實重要經濟事件。",bool(items))
        for x in items:
            card=BeautifulSoup(template_html,"html.parser").select_one("details.econ-event")
            day,clock=dateparts(x.get("date",""))
            if not x.get("time_known",False): clock="時間未確認"
            for sel,val in [(".econ-date",day),(".econ-time",clock),(".econ-country",x.get("region","")),(".econ-name",x.get("name","")),(".econ-stars",startext(x))]:
                node=card.select_one(sel)
                if node: set_text(node,val)
            for field in card.select(".econ-field"):
                lab=field.select_one("label")
                if lab and lab.get_text(strip=True)=="觀察重點": set_text(lab,"市場影響")
            card["class"]=["econ-event","five-star" if int(x.get("stars") or 0)>=5 else "four-star"]
            putfield(card,"前值",x.get("previous")); putfield(card,"市場預估",x.get("forecast"))
            putfield(card,"實際",calendar_actual_display(x, report_cutoff))
            putfield(card,"市場影響",x.get("impact") or "待核實")
            set_economic_source(card, x)
            validate_economic_card(card, f"current-week economic event {x.get('id') or x.get('name')}", "econ-toggle")
            listing.append(card)
    validate_calendar_group_order(panels,"economic calendar")
    earn=unique(soup,"#earnings","earnings calendar")
    earnings=data.get("earnings",{}).get("events",[])
    if not earnings: raise ValueError("current-week earnings calendar data missing")
    title=earn.select_one(".title small")
    if title: set_text(title,"%s～%s｜%s｜資料截點 %s 台灣時間" % (data["earnings"]["week_start"],data["earnings"]["week_end"],data["earnings"]["week_id"],report_cutoff))
    ep=unique(earn,".week-earnings-panels","earnings panels")
    earnings_mother_cards=ep.select("details.earnings-accordion")
    et=next((c for c in earnings_mother_cards if c.select_one(".earnings-results-grid") is None),None)
    eg=next((g for g in ep.select(".calendar-status-group") if g.select_one(".earnings-accordion-list")),None)
    if not et or not eg: raise ValueError("upcoming earnings calendar mother prototype missing")
    earnings_template_html=str(et)  # freeze the approved upcoming-card prototype
    published_template=next((c for c in earnings_mother_cards if c.select_one(".earnings-results-grid")),None)
    if monday:
        retrospective_prototype=soup.select_one("#last-week-earnings .earnings-accordion-list details.earnings-accordion")
        if retrospective_prototype is not None and retrospective_prototype.select_one(".earnings-results-grid") is not None:
            published_template=retrospective_prototype
    published_template_html=str(published_template) if published_template is not None else None
    earnings_groups=ep.select(":scope > .calendar-status-group")
    if len(earnings_groups)!=3: raise ValueError(f"earnings calendar must retain exactly three mother status groups; found {len(earnings_groups)}")
    for group in earnings_groups:
        if group.select_one(".calendar-status-heading") is None:
            raise ValueError("earnings calendar mother status heading missing")
    def earnings_groupkey(x):
        return classify_calendar_group(x, report_iso, report_cutoff)
    for group,(key,label) in zip(earnings_groups,[("today","今日公布"),("upcoming","即將公布"),("published","已公布")]):
        items=[x for x in earnings if earnings_groupkey(x)==key]
        heading=group.select_one(".calendar-status-heading")
        display_label=("已公布／待核實" if key=="published" and any(x.get("_calendar_publication_state")!="released" for x in items) else ("後續公布／含已延期、已取消" if key=="upcoming" and any(x.get("_calendar_publication_state") in ("postponed","cancelled") for x in items) else label))
        set_calendar_status_heading(heading,f"{display_label}｜TAC 四星／五星（{len(items)}家）",key)
        listing=group.select_one(".earnings-accordion-list")
        if listing is None:
            empty=group.select_one(".calendar-status-empty")
            if empty is None: raise ValueError(f"earnings calendar {key} group has neither accordion-list nor empty-state slot")
            if not items:
                set_text(empty,"目前沒有符合本分頁條件的已核實重要財報事件。")
                continue
            classes=[c for c in empty.get("class",[]) if c!="calendar-status-empty"]
            empty["class"]=classes+["earnings-accordion-list"]
            listing=empty
        reset_calendar_listing(listing,"earnings-accordion","目前沒有符合本分頁條件的已核實重要財報事件。",bool(items))
        for x in items:
            if earnings_groupkey(x) == "published":
                if not published_template_html:
                    raise ValueError("published earnings require an approved mother results-card prototype")
                card=BeautifulSoup(published_template_html,"html.parser").select_one("details.earnings-accordion")
            else:
                card=BeautifulSoup(earnings_template_html,"html.parser").select_one("details.earnings-accordion")
            if card is None:
                raise ValueError("Frozen earnings mother prototype could not be parsed")
            day,clock=dateparts(x.get("date",""))
            if not x.get("time_known",False):
                clock="時間未確認"
            session_label=("盤前" if x.get("session")=="before_market" else "盤後" if x.get("session")=="after_market" else "時段待核實")
            clock_label=("電話會議 "+clock if x.get("time_type")=="call_time" else clock)
            fields=[
                (".earnings-us-date",day),
                (".earnings-tw-date",session_label+"；"+clock_label),
                (".earnings-company-name",x.get("company","")),
                (".earnings-company-sub",str(x.get("ticker",""))+"｜"+str(x.get("industry",""))),
                (".earnings-stars",startext(x)),
            ]
            for sel,val in fields:
                node=card.select_one(sel)
                if node:
                    set_text(node,val)
            apply_earnings_star_style(card, x)
            details=card.select_one(".earnings-accordion-details")
            if details is None:
                raise ValueError("earnings card detail container missing")
            if earnings_groupkey(x) == "published":
                update_actual_results_grid(details.select_one(".earnings-results-grid"),x)
                update_published_earnings_detail_fields(details,x,clock)
            else:
                timing_value=("時間待核實" if not x.get("time_known",False) else clock)
                update_upcoming_earnings_detail_fields(
                    details,x,day,clock,session_label,timing_value
                )
            listing.append(card)
    validate_calendar_group_order(ep,"earnings calendar")
    update_earnings_calendar_source_note(earn, data, monday)
    # Fail closed if any already-released company is missing from the published accordion
    # or appears in more than one status group.
    # The published accordion includes past events even when actual results remain unverified.
    # Such cards must still use the side-by-side EPS/revenue layout with explicit missing-value labels.
    published_expected_tickers={str(x.get("ticker","")).upper() for x in earnings
                                if earnings_groupkey(x) == "published"}
    published_heading=ep.select_one(".calendar-status-heading.published")
    published_group=published_heading.find_parent(class_="calendar-status-group") if published_heading else None
    if published_group is None: raise ValueError("published earnings group missing")
    # Verify every published earnings card uses the two-column results grid and separate analysis/reaction/source blocks.
    for published_card in published_group.select("details.earnings-accordion"):
        published_details=published_card.select_one(".earnings-accordion-details")
        ticker_node=published_card.select_one(".earnings-company-sub")
        ticker=ticker_node.get_text(" ",strip=True) if ticker_node else "unknown ticker"
        results_grid=(published_details.find("div", class_="earnings-results-grid", recursive=False)
                      if published_details is not None else None)
        actual_cards=(results_grid.find_all("div", class_="earnings-actual-card", recursive=False)
                      if results_grid is not None else [])
        if published_details is None or len(actual_cards) != 2:
            detail_html=str(published_details)[:1200] if published_details is not None else "missing details container"
            raise ValueError(f"published earnings card missing side-by-side EPS/revenue result cards: {ticker}; details={detail_html}")
        # Guard both the outer card count and the individual Actual/Estimate rows.
        card_titles=[node.select_one(".earnings-actual-card-title").get_text(" ",strip=True)
                     if node.select_one(".earnings-actual-card-title") else ""
                     for node in actual_cards]
        if card_titles != ["EPS","營收"]:
            raise ValueError(f"published earnings result card titles/order invalid: {ticker}; {card_titles}")
        for result_card in actual_cards:
            row_labels=[row.find("span",recursive=False).get_text(" ",strip=True)
                        if row.find("span",recursive=False) else ""
                        for row in result_card.find_all("div",class_="earnings-actual-line",recursive=False)]
            if row_labels != ["實際","預期"]:
                raise ValueError(f"published earnings value rows must be exactly 實際/預期 once each: {ticker}; {row_labels}")
        direct_fields=published_details.find_all("div", class_="earnings-detail-field", recursive=False)
        required_labels={label.get_text(" ",strip=True) for field in direct_fields for label in field.find_all("label", recursive=False)}
        monday_labels={"財報判讀","股價當日表現","來源"}
        weekday_labels={"公布時段","財報判讀與股價反應","資料來源"}  # MUSE Run 14: EPS/營收預估／實際 detail rows removed as duplicates of the top result cards
        if not (monday_labels.issubset(required_labels) or weekday_labels.issubset(required_labels)):
            raise ValueError(f"published earnings card missing required mother sections: {ticker}; {sorted(required_labels)}")
    published_tickers={str(n.get_text(" ",strip=True)).split("｜",1)[0].strip().upper()
                       for n in published_group.select(".earnings-company-sub")}
    if published_expected_tickers != published_tickers:
        raise ValueError(f"published earnings classification mismatch: expected {sorted(published_expected_tickers)}, rendered {sorted(published_tickers)}")
    for status_class in ("today","upcoming"):
        status_heading=ep.select_one(f".calendar-status-heading.{status_class}")
        group_node=status_heading.find_parent(class_="calendar-status-group") if status_heading else None
        if group_node:
            other={str(n.get_text(" ",strip=True)).split("｜",1)[0].strip().upper()
                   for n in group_node.select(".earnings-company-sub")}
            overlap=other & published_expected_tickers
            if overlap: raise ValueError(f"published earnings duplicated outside published group: {sorted(overlap)}")
    # Monday retrospective: populate dedicated prior-week sections from W45 only.
    if monday:
        last_econ = data.get("last_week_calendar", {})
        last_earn = data.get("last_week_earnings", {})
        lw = unique(soup, "#last-week-calendar", "last-week economic calendar")
        lw_title = lw.select_one(".title small")
        if lw_title:
            set_text(lw_title, f"{last_econ.get('week_start','')}～{last_econ.get('week_end','')}｜{last_econ.get('week_id','')}｜上週五星事件")
        lw_details = unique(lw, "details.last-week-calendar-collapse", "last-week economic collapse")
        lw_list = unique(lw_details, ".econ-event-list", "last-week economic list")
        lw_template = lw_list.select_one("details.econ-event")
        if lw_template is None: raise ValueError("Monday mother last-week economic card template missing")
        # Reuse the approved five-zone current-week card DOM, but retain the
        # retrospective summary/toggle shell from the Monday mother.
        lw_summary_template = lw_template.select_one("summary")
        if lw_summary_template is None: raise ValueError("Monday retrospective summary prototype missing")
        # Freeze the summary before decompose() destroys its parent card and descendants.
        lw_summary_prototype = copy.deepcopy(lw_summary_template)
        for old_card in lw_list.find_all("details", class_="econ-event", recursive=False):
            old_card.decompose()
        for x in last_econ.get("events", []):
            if int(x.get("stars") or 0) < 5 or x.get("status") != "released": continue
            card = BeautifulSoup(template_html, "html.parser").find("details", class_="econ-event")
            summary_clone = copy.deepcopy(lw_summary_prototype)
            card_summary = card.find("summary", recursive=False)
            if summary_clone is None or card_summary is None:
                raise ValueError("Monday retrospective economic summary prototype is incomplete")
            card_summary.replace_with(summary_clone)
            day, clock = dateparts(x.get("date", ""))
            if not x.get("time_known", False): clock = "時間未確認"
            for sel, val in [(".econ-date", day), (".econ-time", clock), (".econ-country", x.get("region", "")), (".econ-name", x.get("name", "")), (".econ-stars", startext(x))]:
                node = card.select_one(sel)
                if node: set_text(node, val)
            card["class"] = ["econ-event", "five-star"]
            putfield(card, "前值", x.get("previous"))
            putfield(card, "市場預估", x.get("forecast"))
            putfield(card, "實際", x.get("actual"))
            putfield(card, "市場影響", x.get("impact") or "未提供")
            set_economic_source(card, x)
            validate_economic_card(card, f"previous-week economic event {x.get('id') or x.get('name')}", "econ-event-toggle")
            lw_list.append(card)
        if not lw_list.select("details.econ-event"): raise ValueError("W45 has no verified five-star published economic events")
        lw_range=f"{last_econ.get('week_start','')[5:7]}/{last_econ.get('week_start','')[8:10]}～{last_econ.get('week_end','')[5:7]}/{last_econ.get('week_end','')[8:10]}"
        lw_summary=lw_details.select_one("summary")
        if lw_summary: set_text(lw_summary, f"展開上週經濟行事曆（{lw_range}）")
        lw_heading=lw.select_one(".calendar-status-heading.published")
        if lw_heading: set_text(lw_heading, "上週已公布｜全球五顆星重要經濟事件")
        le = unique(soup, "#last-week-earnings", "last-week earnings")
        le_title = le.select_one(".title small")
        if le_title: set_text(le_title, f"{last_earn.get('week_start','')}～{last_earn.get('week_end','')}｜{last_earn.get('week_id','')}｜上週五星財報")
        le_details = unique(le, "details.last-week-earnings-collapse", "last-week earnings collapse")
        le_list = unique(le_details, ".earnings-accordion-list", "last-week earnings list")
        le_template = le_list.select_one("details.earnings-accordion")
        if le_template is None: raise ValueError("Monday mother last-week earnings card template missing")
        le_template_html = str(le_template)  # freeze before removing the original card from the live list
        for old_card in le_list.find_all("details", class_="earnings-accordion", recursive=False):
            old_card.decompose()
        _lw_earn_events = last_earn.get("events", [])
        _lw_released_stars = [int(x.get("stars") or 0) for x in _lw_earn_events if x.get("status") == "released"]
        # Holiday weeks may have no 4-5 star released earnings (2026-W53 max 3);
        # list every released card instead of failing the build.
        _lw_min_stars = 5 if any(v >= 5 for v in _lw_released_stars) else (1 if _lw_released_stars else 99)
        if le_title and _lw_min_stars < 5:
            set_text(le_title, f"{last_earn.get('week_start','')}～{last_earn.get('week_end','')}｜{last_earn.get('week_id','')}｜上週代表性財報（最高{max(_lw_released_stars)}星）")
        for x in _lw_earn_events:
            if int(x.get("stars") or 0) < _lw_min_stars or x.get("status") != "released": continue
            card = BeautifulSoup(le_template_html, "html.parser").find("details", class_="earnings-accordion")
            if card is None: raise ValueError("Frozen Monday retrospective earnings prototype could not be parsed")
            day, clock = dateparts(x.get("date", ""))
            if not x.get("time_known", False): clock = "時間未確認"
            fields = [(".earnings-us-date", day), (".earnings-tw-date", ("盤前" if x.get("session")=="before_market" else "盤後" if x.get("session")=="after_market" else "時段待核實")+"；"+clock), (".earnings-company-name", x.get("company","")), (".earnings-company-sub", str(x.get("ticker",""))+"｜"+str(x.get("industry",""))), (".earnings-stars", startext(x))]
            for sel, val in fields:
                node = card.select_one(sel)
                if node: set_text(node, val)
            details = card.select_one(".earnings-accordion-details")
            if details:
                grid = details.select_one(".earnings-results-grid")
                update_actual_results_grid(grid, x)
                update_published_earnings_detail_fields(details, x, clock)
            le_list.append(card)
        if not le_list.select("details.earnings-accordion"): raise ValueError("previous week has no verified published earnings")
        le_range=f"{last_earn.get('week_start','')[5:7]}/{last_earn.get('week_start','')[8:10]}～{last_earn.get('week_end','')[5:7]}/{last_earn.get('week_end','')[8:10]}"
        le_summary=le_details.select_one("summary")
        if le_summary: set_text(le_summary, f"展開上週財報行事曆（{le_range}）")
        le_heading=le.select_one(".calendar-status-heading.published")
        if le_heading: set_text(le_heading, "上週已公布｜五星財報，依公布日期排序" if _lw_min_stars >= 5 else "上週已公布｜假期週無五星財報，列四星代表性財報，依公布日期排序")
        le_source=le.select_one(".source")
        if le_source: set_text(le_source, f"排序依美國公司實際公布日期（{le_range.replace('～','→')}）；台灣時間另列。僅納入重要性五星的已公布代表性公司，非所有市場財報完整清單。EPS 及營收採 GAAP／非 GAAP 時已註明口徑；未能核實的欄位明確標示待核。")


    # Remove stale mother-template dates from news, CNN, FactSet and FedWatch panels.
    news_window = soup.select_one("#news-scan .news-window-warning")
    if news_window:
        set_text(news_window, f"新聞時間窗｜{news_window_label}（台灣時間）。每則新聞均核對原始發布時間、來源時區、台灣換算時間、最後更新狀態及原文連結；未符合時間窗的資料不納入。")
    health = soup.select_one("#sp500-earnings-health")
    earnings_health_data = data.get("earnings_health") or {}
    earnings_health_hidden = not earnings_health_data
    if health and not earnings_health_hidden:
        populate_earnings_health_dashboard_preserving_dom(health, earnings_health_data, monday, data.get("earnings") or {})
    elif health:
        hide_earnings_health_panel(soup, health)
    fed = soup.select_one("#fed")
    if fed:
        meeting = fed.select_one(".fc-fomc-meeting b")
        if meeting: set_text(meeting, "2027/01/26–01/27")
        press = fed.select_one(".fc-fomc-press b")
        if press: set_text(press, "2027/01/28 03:00")
        rate = fed.select_one(".fc-fomc-rate b")
        current_target_range = data.get("fedwatch", {}).get("current_target_range") or "待核實"
        if rate: set_text(rate, current_target_range.replace("–", "%–") + ("%" if current_target_range != "待核實" and not current_target_range.endswith("%") else ""))
        rate_date = fed.select_one(".fc-fomc-rate small")
        if rate_date: set_text(rate_date, "Fed官方最新資料：2026/12/10")
        # Next FOMC press conference (Jan 27, 2027 2:30 p.m. ET = Jan 28 03:30
        # Taipei): overwrite the mother-template residual "10/29（四）02:30"
        # so the Fed panel consistently shows NEXT meeting / statement /
        # press conference. The just-concluded Dec 9, 2026 press conference
        # (Taipei Dec 10 03:30) remains recorded in the calendar FOMC event
        # card (released) and the news scan.
        observation = fed.select_one(".fc-fomc-observation b")
        if observation: set_text(observation, "01/28（四）03:30")
        fed_source = fed.select_one(".fc-source")
        if fed_source:
            fed_source.clear()
            fed_source.append("資料來源：")
            for url, label in [
                ("https://www.investing.com/central-banks/fed-rate-monitor","Investing.com Fed Rate Monitor"),
                ("https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool.html","CME FedWatch"),
                ("https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm","Fed 12/09官方聲明"),
                ("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm","Fed官方會議日曆")
            ]:
                fed_source.append(source_link(url,label)); fed_source.append("｜")
            target_meeting = str(data.get("fedwatch", {}).get("target_meeting") or "下一次FOMC")
            meeting_label = target_meeting[5:].replace("-", "/") if len(target_meeting) >= 10 else target_meeting
            snapshot_note = f"{meeting_label}會議機率資料更新：{data.get('fedwatch',{}).get('updated_at_tw','時間待核實')}；採頁面公布值，非自行估算。"
            fed_source.append(snapshot_note)
        # FedWatch card text, legend, split-bar state and aria-label are rendered once above.
        # Do not overwrite the normalized, validated distribution in a legacy second pass.
    fg = soup.select_one(".cnn-fg-preview")
    if fg:
        fg_record = data.get("risk", {}).get("fear_greed", {})
        fg_value = fg_record.get("display", "待核實")
        fg_source = fg_record.get("source", {})
        fg_date = fg_record.get("as_of", previous_trade)
        date_node = fg.select_one(".fg6-date")
        if date_node:
            source_label = "CNN官方歷史讀值" if "FGScore" not in str(fg_source.get("name","")) else "FGScore｜CNN Provider Index備援"
            if str(fg_value).strip() == "休市":
                set_text(date_node, f"資料基準 {baseline_date} 休市｜最近讀值 {fg_date}")
                outof = fg.select_one(".fg6-outof")
                if outof: outof["style"] = "display:none !important;"
            else:
                set_text(date_node, f"{source_label}｜{fg_date}")
        score = fg.select_one(".fg6-score-main")
        if score: set_leaf_text_preserving_dom(score, fg_value, "CNN Fear & Greed numeric score")
        marker = fg.select_one(".fg6-marker")
        if marker is None:
            raise ValueError("CNN Fear & Greed marker missing from approved mother template")
        # The numeric source field is preferred; display is the existing fixture fallback.
        # This inline !important overrides the approved mother's fixed left:23%!important.
        apply_fear_greed_marker(marker, fg_record.get("value", fg_value))
        status = fg.select_one(".fg6-status")
        if status is None:
            raise ValueError("CNN Fear & Greed status label missing from approved mother template")
        if str(fg_value).strip() == "休市":
            band = ("Closed", "休市")
            for sel, txt in (("span", "Closed"), ("b", "休市")):
                node = status.select_one(sel)
                if node: set_text(node, txt)
            status["aria-label"] = "Closed / 休市"
        else:
            band = apply_fear_greed_status(status, fg_record.get("value", fg_value))
        klass = fg.select_one(".fg6-class")
        if klass: set_text(klass, band[0])
        explanation = fg_source.get("note") or ""
        if explanation == STAGE2_BOOTSTRAP_NOTE or not explanation:
            if fg_source.get("verification_status") == "BACKUP_VERIFIED":
                explanation = "官方 CNN 當日頁面未能取得可核實讀值，故採用已核准的 FGScore 備援來源。"
            else:
                explanation = "未取得可核實的官方歷史讀值，暫不判定市場恐懼或貪婪程度。"
        explain = fg.select_one(".fg6-explain")
        if explain: set_text(explain, explanation)
        source_detail = fg.select_one(".source-details .source")
        if source_detail:
            source_detail.clear()
            source_detail.append(explanation)
    # Refresh regional market tabs using the location registered for each approved mother.
    region_specs = [
        (region_panel_specs[0][0], {"台灣加權指數":"台灣加權指數","香港恆生指數":"香港恆生指數","上海綜合指數":"上海綜合指數","深證成指":"深證成指","日經225":"日經 225","日經 225":"日經 225","韓國KOSPI":"韓國 KOSPI","韓國 KOSPI":"韓國 KOSPI"}, 0, f"亞洲市場｜資料基準 {baseline_date}{baseline_note}", [
            ("https://apnews.com/article/806f71d95105bc7efbc760b194dd8cad","AP市場報導"),
            ("https://www.investing.com/indices/japan-ni225-historical-data","Nikkei 225"),
            ("https://www.investing.com/indices/kospi-historical-data","KOSPI"),
            ("https://www.investing.com/indices/taiwan-weighted-historical-data","TWSE"),
            ("https://www.investing.com/indices/hang-sen-40-historical-data","Hang Seng"),
            ("https://www.investing.com/indices/shanghai-composite-historical-data","Shanghai"),
            ("https://www.investing.com/indices/szse-component-historical-data","Shenzhen")
        ]),
        (region_panel_specs[1][0], {"英國FTSE 100":"英國 FTSE 100","英國 FTSE100":"英國 FTSE 100","德國DAX":"德國 DAX","德國 DAX":"德國 DAX","法國CAC 40":"法國 CAC 40","法國 CAC 40":"法國 CAC 40","STOXX Europe 600":"STOXX Europe 600"}, 1, f"歐洲市場｜資料基準 {baseline_date}{baseline_note}", [
            ("https://www.investing.com/indices/uk-100-historical-data","FTSE 100"),
            ("https://www.investing.com/indices/germany-30-historical-data","DAX"),
            ("https://www.investing.com/indices/france-40-historical-data","CAC 40"),
            ("https://www.investing.com/indices/stoxx-600-historical-data","STOXX Europe 600")
        ])
    ]
    for selector, row_map, comment_index, meta_text, links in region_specs:
        panel = unique(soup, selector, "regional market panel")
        meta = panel.select_one(".tab-panel-meta")
        if meta: set_text(meta, meta_text)
        normalized_map = {"".join(str(label).split()): key for label, key in row_map.items()}
        for row in panel.select(".row"):
            label = row.select_one("a.global-index-link")
            if not label: continue
            normalized_label = "".join(label.get_text(" ", strip=True).split())
            key = normalized_map.get(normalized_label)
            record = data.get("global_markets", {}).get(key) if key else None
            spans = row.select("span.r")
            if record and len(spans) >= 2:
                set_text(spans[0], record.get("display","待核實"))
                change = record.get("change_display","待核實")
                set_text(spans[1], change)
                state = "up" if "+" in str(change) else "down" if ("−" in str(change) or "-" in str(change)) else "flat"
                spans[1]["class"] = ["r", state] if change != "待核實" else ["r", "warn"]
        reason = panel.select_one(".market-reason")
        comments = data.get("market_comments", {}).get("global_markets", [])
        if reason and comment_index < len(comments): set_market_observation(reason, "", comments[comment_index])
        source = panel.select_one(".source")
        if source:
            source.clear()
            source.append("資料來源：")
            for url, label in links:
                source.append(source_link(url,label)); source.append(" ")

    # Observation content is preserved as source text, and overwritten only when full copy provided.
    view=unique(soup,"#view","market observation")
    if data.get("observation"):
        market_tab_label = unique(view, 'label[for="focus-tab-market"]', "market observation tab label")
        set_text(market_tab_label, "盤面觀察重點")
        panel=unique(view,".focus-panel.focus-market","market observation text")
        set_market_observation(panel.select_one(".key") or panel, "盤面觀察重點", data["observation"])

    # Populate all three existing Today Focus tabs; never leave stale mother-template text.
    levels_panel = unique(view, ".focus-panel.focus-levels", "key levels tab")
    levels_box = unique(levels_panel, ".key", "key levels content")
    disclosure_selector = "details.compact-disclosure" if monday else "details.source-details"
    disclosure = levels_box.select_one(disclosure_selector)
    if disclosure is None:
        raise ValueError(f"key levels source/method disclosure missing from approved {'Monday' if monday else 'weekday'} mother template")
    levels_data = data.get("key_levels") or {}
    level_items = levels_data.get("items", [])
    populate_key_levels_preserving_dom(levels_box, level_items, disclosure)
    detail_body = disclosure.select_one("div") if monday else disclosure.select_one(".source")
    if detail_body is None:
        raise ValueError("key levels source/method disclosure body missing from selected mother template")
    detail_body.clear()
    if len(level_items) == 5:
        detail_body.append(f"基準交易日：{levels_data['baseline_date']}（美國當地正式收盤）。{levels_data['formula']} ")
        for item in level_items:
            detail_body.append(soup.new_tag("br"))
            detail_body.append(f"{item['name']}｜{item['ohlc']}｜")
            detail_body.append(source_link(item["url"], item.get("source_name") or "OHLC source"))
            detail_body.append("。")
    else:
        detail_body.append("本次五項現金指數 OHLC 高低價欄位未完整取得；五大指數收盤價仍依本報行情表呈現。多空分水嶺數值待核實，因此不沿用母版舊數值，也不以 CFD／期貨替代。")
    if data.get("core_observation"):
        core_panel = unique(view, ".focus-panel.focus-core", "core observation tab")
        callout = unique(core_panel, ".callout", "core observation content")
        # Update the mother-owned heading and direct text slot in place. Do not
        # clear/rebuild the callout or move/remove its disclosure subtree.
        title_node = callout.find("b", recursive=False)
        if title_node is None:
            raise ValueError("core observation mother heading slot missing")
        title_node.string = data["core_observation"].get("heading", "今日核心觀察") + "："
        main_text = next(
            (child for child in callout.children
             if isinstance(child, NavigableString) and str(child).strip()),
            None,
        )
        if main_text is None:
            raise ValueError("core observation mother text slot missing")
        core_text = str(data["core_observation"].get("text", "")).strip()
        disclosure = callout.select_one("details.compact-disclosure")
        if monday and disclosure is None:
            raise ValueError("Monday core-observation disclosure missing from approved mother template")
        if disclosure is None:
            # Weekday mother has five native heading/text slots. Update every slot
            # in place so no stale prior-report observations survive.
            points = data["core_observation"].get("points", [])
            if points:
                bold_slots = callout.find_all("b", recursive=False)
                if len(points) != len(bold_slots) - 1:
                    raise ValueError(
                        f"weekday core observation requires {len(bold_slots) - 1} follow-up points; found {len(points)}"
                    )
                main_text.replace_with(core_text)
                for point_index, (point_node, point) in enumerate(zip(bold_slots[1:], points), start=1):
                    label = str(point.get("label", "")).strip()
                    text_value = str(point.get("text", "")).strip()
                    if not label or not text_value:
                        raise ValueError(f"core_observation.points[{point_index - 1}] requires label and text")
                    point_node.string = label + "："
                    point_text = point_node.next_sibling
                    if getattr(point_text, "name", None) == "br":
                        point_text = point_text.next_sibling
                    while isinstance(point_text, NavigableString) and not str(point_text).strip():
                        point_text = point_text.next_sibling
                    if not isinstance(point_text, NavigableString):
                        raise ValueError(f"core observation point {point_index} mother text slot missing")
                    point_text.replace_with(text_value)
            else:
                # Backward-compatible single text slot for older weekday fixtures.
                extra = str(data["core_observation"].get("details", "")).strip()
                main_text.replace_with(core_text + (("；補充：" + extra) if extra else ""))
        else:
            # Monday mother: render every core point in the callout exactly like
            # the weekday mother (bold label + text, <br> between points). The
            # mother disclosure is only a supplement slot: keep it solely when
            # real details text exists, under a reader-facing heading, and
            # remove it otherwise. Internal placeholder wording must never
            # reach readers, and points must never be swallowed by it.
            main_text.replace_with(core_text)
            points = data["core_observation"].get("points", []) or []
            for point_index, point in enumerate(points):
                label = str(point.get("label", "")).strip()
                text_value = str(point.get("text", "")).strip()
                if not label or not text_value:
                    raise ValueError(f"core_observation.points[{point_index}] requires label and text")
                label_node = soup.new_tag("b")
                label_node.string = label + "："
                disclosure.insert_before(soup.new_tag("br"))
                disclosure.insert_before(label_node)
                disclosure.insert_before(NavigableString(text_value))
            detail_text = str(data["core_observation"].get("details", "")).strip()
            if detail_text:
                summary_node = disclosure.find("summary")
                if summary_node is None:
                    raise ValueError("core observation disclosure summary slot missing")
                summary_node.clear()
                summary_node.append("補充說明")
                for stale_div in disclosure.find_all("div", recursive=False):
                    stale_div.decompose()
                detail_div = soup.new_tag(
                    "div", attrs={"style": "padding:8px 0;line-height:1.6;color:#626a73"}
                )
                detail_div.append(detail_text)
                disclosure.append(detail_div)
            else:
                disclosure.decompose()
    else:
        raise ValueError("core_observation data missing; refusing to retain stale mother-template core text")
    # Fail closed if any Today Focus tab is stale, missing, or only partially assembled.
    focus_tabs = {
        "market": unique(view, ".focus-panel.focus-market", "market tab"),
        "levels": unique(view, ".focus-panel.focus-levels", "levels tab"),
        "core": unique(view, ".focus-panel.focus-core", "core tab"),
    }
    if len(view.select(".focus-tab-labels label")) != 3 or len(view.select(".focus-panels > .focus-panel")) != 3:
        raise ValueError("Today Focus must retain exactly three approved tabs and panels")
    observation_text = data["observation"].get("text", "") if isinstance(data["observation"], dict) else str(data["observation"])
    if observation_text not in focus_tabs["market"].get_text(" ", strip=True):
        raise ValueError("market observation text did not assemble")
    levels_text = focus_tabs["levels"].get_text(" ", strip=True)
    level_items = (data.get("key_levels") or {}).get("items", [])
    if len(level_items) == 5:
        required_level_fields = ("s2", "s1", "p", "r1", "r2")
        if any(item[field] not in levels_text for item in level_items for field in required_level_fields):
            raise ValueError("one or more of the five same-day cash-index key levels did not assemble")
        required_chinese_labels = ("第二支撐", "第一支撐", "中樞", "第一壓力", "第二壓力")
        if any(label not in levels_text for label in required_chinese_labels):
            raise ValueError("key levels must use all five Chinese labels in vertical rows")
    elif "數值待核實" not in levels_text:
        raise ValueError("pending key levels state did not assemble")
    core_tab_text = focus_tabs["core"].get_text(" ", strip=True)
    if data["core_observation"]["text"] not in core_tab_text:
        raise ValueError("core observation text did not assemble")
    for point in data["core_observation"].get("points", []) or []:
        if str(point.get("label", "")).strip() not in core_tab_text or str(point.get("text", "")).strip() not in core_tab_text:
            raise ValueError("core observation point did not assemble: " + str(point.get("label", "")))
    for placeholder in ("本次未提供", "失敗處理", "額外補充內容", "獨立補充"):
        if placeholder in core_tab_text:
            raise ValueError("internal placeholder wording leaked into core observation: " + placeholder)
    visible_focus_heading = soup.select_one(".today-focus-title")
    if visible_focus_heading and report_label not in visible_focus_heading.get_text(" ", strip=True):
        raise ValueError("today-focus heading retained a stale report date")
    report_date_meta = soup.select_one('meta[name="report-date"]')
    if report_date_meta and report_date_meta.get("content") != report_iso:
        raise ValueError("report-date metadata did not match report_date")
    focus_text = view.get_text(" ", strip=True)
    if "10/23" in focus_text or "2026/10/23" in focus_text:
        raise ValueError("stale 10/23 mother-template text remains in Today Focus")
    # Unverified market rows are intentionally rendered as 待核實 by the current-run manifest.
    # Do not abort the entire report because a Treasury daily change is pending; the row-level
    # pending state is already enforced above and must remain visible rather than using stale data.
    for item in level_items:
        if not any(a.get("href") == item["url"] for a in focus_tabs["levels"].select("a")):
            raise ValueError("key level OHLC source link missing for " + item.get("name", "unknown index"))
    # Enforce the selected template's weekday-specific section contract.
    monday_only_ids = ("#last-week-calendar", "#last-week-earnings")
    if monday:
        for selector in monday_only_ids:
            unique(soup, selector, "Monday-only section")
    elif any(soup.select(selector) for selector in monday_only_ids):
        raise ValueError("weekday mother/output must not contain Monday-only previous-week sections")
    # Populate the fixed, mother-template-owned Fed weekly agenda slots.
    populate_fed_weekly_agenda(soup, data)
    # Final FactSet freshness gate: prevent a stale hard-coded earnings panel from passing QA.
    # When no snapshot is supplied the panel is hidden with its slot reserved
    # (owner decision 2026-12-11); then the gate only proves the slot exists
    # exactly once and is not visible with stale template content.
    final_health = unique(soup, "#sp500-earnings-health", "S&P 500 earnings health")
    if earnings_health_hidden:
        if final_health.get("data-earnings-health-state") != "hidden-no-data" or "hidden" not in final_health.attrs:
            raise ValueError("earnings-health panel must be hidden when no snapshot is supplied")
        visible_health_anchors = [
            anchor for anchor in soup.select('a[href="#sp500-earnings-health"]')
            if anchor.get("data-earnings-health-state") != "hidden-no-data"
        ]
        if visible_health_anchors:
            raise ValueError("earnings-health nav anchor must be hidden with the panel")
    else:
        health_text = final_health.get_text(" ", strip=True)
        expected_health = data.get("earnings_health", {})
        required_health_values = (
            "as_of_date", "reported_pct", "eps_beat_pct", "revenue_beat_pct",
            "blended_eps_yoy", "blended_revenue_yoy", "eps_surprise", "forward_pe",
            "mag7_eps_growth", "other_493_eps_growth",
        )
        missing_health_values = [
            key for key in required_health_values
            if not str(expected_health.get(key, "")).strip()
        ]
        if missing_health_values:
            raise ValueError("FactSet fixture missing required rendered values: " + ", ".join(missing_health_values))
        mismatched_health_values = [
            key for key in required_health_values
            if str(expected_health[key]) not in health_text
        ]
        if mismatched_health_values:
            raise ValueError(
                "S&P 500 earnings-health panel does not match the dated fixture values: "
                + ", ".join(mismatched_health_values)
            )
        factset_source = final_health.select_one("details a")
        if not factset_source or factset_source.get("href") != expected_health.get("source_url"):
            raise ValueError("FactSet source link is missing or does not match the dated fixture URL")
    # Commodity month/code belongs in collapsed source details, never in the visible meta or observation copy.
    for panel_id, records in (("tac-assets-panel-3", data.get("energy", {})), ("tac-assets-panel-4", data.get("metals", {}))):
        panel = unique(soup, f"#{panel_id}", panel_id)
        meta_text = (panel.select_one(".tab-panel-meta") or soup.new_tag("div")).get_text(" ", strip=True)
        reason_text = (panel.select_one(".market-reason") or soup.new_tag("div")).get_text(" ", strip=True)
        source_text = " ".join(node.get_text(" ", strip=True) for node in panel.select("details.source-details .source"))
        for instrument, record in records.items():
            contract_label = str(record.get("contract_label") or "").strip()
            if not contract_label:
                continue
            if contract_label in meta_text or contract_label in reason_text:
                raise ValueError(f"{panel_id}/{instrument}: full contract label leaked outside source details")
            if contract_label not in source_text:
                raise ValueError(f"{panel_id}/{instrument}: contract label missing from source details")
            # Compare display labels independent of harmless Latin/Chinese spacing in the locked mother.
            visible_name = str(record.get("display_name") or instrument).strip()
            visible_row = next(
                (node for node in panel.select(".row")
                 if visible_name in node.get_text(" ", strip=True)),
                None,
            )
            visible_link = visible_row.select_one("b a") if visible_row else None
            if visible_link is None or "".join(visible_link.get_text(" ", strip=True).split()) != "".join(visible_name.split()):
                raise ValueError(f"{panel_id}/{instrument}: visible name must be {visible_name!r}; contract details belong in source disclosure")
            source = record.get("source") or {}
            if source.get("quote_type") != "investing_historical_close":
                raise ValueError(f"{panel_id}/{instrument}: quote must use Investing.com historical close, not Last/preliminary")
            if source.get("url") != record.get("instrument_url"):
                raise ValueError(f"{panel_id}/{instrument}: source URL and product link must be the same history page")
            if "historical-data" not in str(source.get("url") or ""):
                raise ValueError(f"{panel_id}/{instrument}: source URL must be an Investing.com historical-data page")
            # A current-run observation marked pending must stay visibly pending;
            # its saved fixture close is retained only as provenance and must not be
            # compared with (or leak back into) the displayed quote.
            if record.get("display") == "休市":
                # Baseline-date closure (2027-01-02): right column shows 休市;
                # captured close stays in source provenance only.
                continue
            if record.get("qa_status") == "source_observation_pending":
                if record.get("display") != "待核實" or record.get("change_display") != "待核實":
                    raise ValueError(f"{panel_id}/{instrument}: pending source observation must render both quote and change as 待核實")
                continue
            if str(record.get("display") or "").replace(",", "") != str(source.get("history_close") or "").replace(",", ""):
                raise ValueError(f"{panel_id}/{instrument}: displayed quote differs from the captured historical close")
            if str(record.get("change_display") or "") != str(source.get("history_change") or ""):
                raise ValueError(f"{panel_id}/{instrument}: displayed daily change differs from the captured historical row")
    # Commodity commentary must match the settlement values actually displayed.
    energy_text = soup.select_one("#tac-assets-panel-3 .market-reason")
    if energy_text and "延遲 Last" in energy_text.get_text(" ", strip=True):
        raise ValueError("Commodity commentary still conflicts with displayed settlement prices")
    # FINAL regional observation render. Keep the three global-market tabs aligned
    # with the fixture contract (0=US, 1=Asia, 3=Europe) after all earlier mutations.
    final_region_observations = [
        ("#tac-global-panel-0", "📌 美股觀察", 0),
        ("#tac-global-panel-1", "📌 亞股觀察", 1),
        ("#tac-global-panel-2", "📌 歐股觀察", 2),
    ]
    final_comments = data.get("market_comments", {}).get("global_markets", [])
    for selector, heading, idx in final_region_observations:
        panel = unique(soup, selector, heading + " final panel")
        note = unique(panel, ".market-reason", heading + " final card")
        value = final_comments[idx] if idx < len(final_comments) else ""
        if not str(value).strip():
            raise ValueError(heading + " final content missing from report data")
        set_market_observation(note, heading, value)
    for selector, heading, idx in final_region_observations:
        rendered = unique(soup, selector, heading + " final panel").select_one(".market-reason")
        if heading not in rendered.get_text(" ", strip=True) or len(rendered.get_text(" ", strip=True)) < len(heading) + 10:
            raise ValueError(heading + " final observation failed DOM verification")
    # The Monday mother also retains two legacy regional summary panels. Re-render
    # these last so their commentary cannot remain cross-wired to the quote-row indices.
    legacy_region_observations = [
        ("#asia", "📌 亞股摘要", 1),
        ("#tac-region-panel-2", "📌 歐股摘要", 2),
    ]
    for selector, heading, idx in legacy_region_observations:
        panel = soup.select_one(selector)
        if panel is None:
            continue
        note = panel.select_one(".market-reason")
        if note is None:
            raise ValueError(heading + " legacy summary slot missing")
        value = final_comments[idx] if idx < len(final_comments) else ""
        if not str(value).strip():
            raise ValueError(heading + " legacy summary data missing")
        set_market_observation(note, heading, value)
        rendered = note.get_text(" ", strip=True)
        expected_body = str(value).split("｜", 1)[1].strip() if "｜" in str(value) else str(value).strip()
        if expected_body not in rendered:
            raise ValueError(heading + " legacy summary final render mismatch")
    # Final whole-report economic card gate: current-week and Monday retrospective
    # cards must all satisfy the same five-zone DOM contract before serialization.
    current_cards = soup.select("#calendar .week-econ-panels details.econ-event")
    if not current_cards:
        raise ValueError("no current-week economic cards rendered")
    for index, card in enumerate(current_cards, 1):
        validate_economic_card(card, f"final current-week card #{index}", "econ-toggle")
    if monday:
        previous_cards = soup.select("#last-week-calendar .last-week-calendar-collapse .econ-event-list details.econ-event")
        if not previous_cards:
            raise ValueError("no five-star previous-week economic cards rendered")
        for index, card in enumerate(previous_cards, 1):
            validate_economic_card(card, f"final previous-week card #{index}", "econ-event-toggle")
    # Change-% outline box always; optional sparkline shapes after it so the
    # sparkline column layout overrides. Both after all quote gates.
    apply_pct_boxes(soup)
    apply_dated_title_fix(soup)
    apply_nav_position_fix(soup)
    apply_toolbar_home_link(soup)
    apply_sparklines(soup, data)
    apply_desktop_layout(soup)
    apply_seasonal_theme(soup, report_date)
    apply_fund_popup_q1(soup)
    apply_unify_consistency(soup)
    # Embed immutable source identities into the exact HTML that will be QA'd and delivered.
    report_meta = soup.select_one('meta[name="report-date"]')
    if report_meta is None or report_meta.get("content") != report_iso:
        raise ValueError("approved mother report-date metadata missing or mismatched")
    build_provenance = {
        "report_date": report_iso,
        "build_commit_sha": subprocess.run(["git", "rev-parse", "HEAD"], check=True, text=True, capture_output=True).stdout.strip(),
        "template_key": "monday" if monday else "weekdays",
        "template_path": str(master_path.relative_to(ROOT)),
        "template_blob_sha": actual,
        "manifest_path": str(MANIFEST.relative_to(ROOT)),
        "manifest_blob_sha": sha_blob(MANIFEST.read_text(encoding="utf-8")),
        "qa_contract_path": str(QA_CONTRACT.relative_to(ROOT)),
        "qa_contract_blob_sha": sha_blob(QA_CONTRACT.read_text(encoding="utf-8")),
        "active_rules_path": str(ACTIVE_RULES.relative_to(ROOT)),
        "active_rules_blob_sha": sha_blob(ACTIVE_RULES.read_text(encoding="utf-8")),
        "candidate_rules_path": str(CANDIDATE_RULES.relative_to(ROOT)),
        "candidate_rules_blob_sha": sha_blob(CANDIDATE_RULES.read_text(encoding="utf-8")),
        "fixture_path": str(Path(args.data)),
        "fixture_blob_sha": sha_blob(Path(args.data).read_text(encoding="utf-8")),
        "builder_path": str(Path(__file__).relative_to(ROOT)),
        "builder_blob_sha": sha_blob(Path(__file__).read_text(encoding="utf-8")),
        "market_analysis_slot_receipt": market_analysis_receipt,
        "summary_source_receipt": summary_source_receipt,
        # Repository and branch metadata live on each week record, not the
        # top-level calendar envelope returned by load_authoritative_calendar().
        "calendar_repository": calendar_source["current"]["repository"],
        "calendar_branch": calendar_source["current"]["branch"],
        "calendar_main_commit_sha": calendar_source["main_commit_sha"],
        "calendar_current_path": calendar_source["current"]["path"],
        "calendar_current_blob_sha": calendar_source["current"]["blob_sha"],
        "calendar_previous_path": previous_calendar["path"] if previous_calendar else None,
        "calendar_previous_blob_sha": previous_calendar["blob_sha"] if previous_calendar else None,
        "mode": "candidate-validation-only" if args.candidate_test_output else "main-production",
        "review_ready": not bool(data.get("review_ready_blockers", [])),
        "review_ready_blockers": data.get("review_ready_blockers", []),
        "data_audit": {
            "quality_note": data.get("quality_note", ""),
            "warning_note": data.get("warning_note", ""),
            "pending_items": data.get("pending_items", []),
            "report_cutoff_taipei": data.get("report_cutoff_taipei", ""),
            "news_window_taipei": data.get("news_window_taipei", "")
        }
    }
    provenance_comment = Comment(" TAC_BUILD_PROVENANCE " + json.dumps(build_provenance, ensure_ascii=False, separators=(",", ":")) + " ")
    soup.head.append(provenance_comment)
    # Enforce the only permitted write target, even outside GitHub Actions.
    out = resolve_allowed_output_path(report_iso, args.output, candidate_test_output=args.candidate_test_output)
    out.parent.mkdir(parents=True, exist_ok=True)
    rendered_html = str(soup)
    if STAGE2_BOOTSTRAP_NOTE in rendered_html:
        raise ValueError("Internal Stage 2 bootstrap note leaked into rendered report HTML")
    out.write_text(rendered_html, encoding="utf-8")
    print(json.dumps({"output":str(out),"master_sha":actual,"report_date":report_iso,"template":"monday" if monday else "weekdays","builder_sha":build_provenance["builder_blob_sha"],"fixture_sha":build_provenance["fixture_blob_sha"],"calendar_main_commit_sha":calendar_source["main_commit_sha"],"calendar_current_blob_sha":calendar_source["current"]["blob_sha"],"calendar_previous_blob_sha":(calendar_source["previous"]["blob_sha"] if calendar_source.get("previous") else None),"sections_updated":["title","summary","market_analysis","sentiment","news","global_markets","sectors","bonds","fx","energy","metals","risk","fedwatch","calendar headings","five-index OHLC key levels","commodity contract labels","review readiness and data audit"],"review_ready":not bool(data.get("review_ready_blockers", [])),"calendar_source":provenance},ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
