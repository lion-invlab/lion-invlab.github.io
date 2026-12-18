#!/usr/bin/env python3
"""[build-tac-report:2026-11-20] Validate Monday/weekday mother-owned DOM contracts without altering either mother."""
from __future__ import annotations
import argparse
import copy
from collections import Counter
from pathlib import Path
from bs4 import BeautifulSoup, NavigableString


# Explicit allowlist for the MUSE presentation layer. These nodes are created
# by the Builder after all data/DOM checks; mother-owned style/script nodes
# remain byte-for-byte identical and every extra ID must be listed here.
BUILDER_ADDED_NODE_TAGS = {
    "tac-fed-agenda-layout-css": "style",
    "tac-pct-box-css": "style",
    "tac-nav-position-fix": "style",
    "tac-nav-position-fix-js": "script",
    "tac-toolbar-unify": "style",
    "tac-unify-fix": "style",
    "tac-unify-fix-js": "script",
    "tac-desktop-css": "style",
    "tac-desktop-dark-css": "style",
    "tac-desktop-theme-init": "script",
    "tac-theme-toggle": "button",
    "tac-desktop-js": "script",
    "tac-sparkline-css": "style",
    "tac-dated-title-fix": "style",
    "tac-market-analysis-layout-css": "style",
    "tac-seasonal-css": "style",
    "tac-seasonal-js": "script",
    "fed-watch": "span",
}
BUILDER_REQUIRED_NODE_IDS = {
    "tac-fed-agenda-layout-css",
    "tac-pct-box-css",
    "tac-nav-position-fix",
    "tac-nav-position-fix-js",
    "tac-toolbar-unify",
    "tac-unify-fix",
    "tac-unify-fix-js",
    "tac-desktop-css",
    "tac-desktop-dark-css",
    "tac-desktop-theme-init",
    "tac-theme-toggle",
    "tac-desktop-js",
}


def parse(path: str):
    return BeautifulSoup(Path(path).read_text(encoding="utf-8"), "lxml")


def shape(node, omit_dynamic_fed_rows=False, include_style=False):
    if isinstance(node, NavigableString):
        return "#text" if str(node).strip() else None
    if not getattr(node, "name", None):
        return None
    if omit_dynamic_fed_rows and "fc-fomc-weekly-event" in node.get("class", []) and "fc-fomc-weekly-event-template" not in node.get("class", []):
        return None
    attrs = {}
    keys = ("id", "class", "name", "type", "for", "role", "style") if include_style else ("id", "class", "name", "type", "for", "role")
    for key in keys:
        if node.has_attr(key):
            value = node.get(key)
            attrs[key] = tuple(value) if isinstance(value, list) else str(value)
    children = [shape(child, omit_dynamic_fed_rows, include_style) for child in node.children]
    return (node.name, tuple(sorted(attrs.items())), tuple(child for child in children if child is not None))


def require_one(soup, selector, context):
    nodes = soup.select(selector)
    if len(nodes) != 1:
        raise ValueError(f"{context}: expected one {selector}, found {len(nodes)}")
    return nodes[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mother", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--template", choices=("monday", "weekdays"), required=True)
    args = ap.parse_args()
    mother, report = parse(args.mother), parse(args.report)

    # Mother-owned code/CSS remains byte-for-byte immutable. Only the exact
    # Builder-owned presentation nodes below may be added after validation.
    for tag in ("style", "script"):
        left = [(dict(x.attrs), x.get_text()) for x in mother.find_all(tag)]
        right = [
            (dict(x.attrs), x.get_text()) for x in report.find_all(tag)
            if x.get("id") not in BUILDER_ADDED_NODE_TAGS
        ]
        if left != right:
            raise ValueError(f"mother-owned {tag} nodes or contents differ from the approved mother")
    for ident, expected_tag in BUILDER_ADDED_NODE_TAGS.items():
        nodes = report.find_all(id=ident)
        if len(nodes) > 1 or (nodes and nodes[0].name != expected_tag):
            raise ValueError(f"Builder-owned node {ident} must be at most one <{expected_tag}>")
    missing_builder_nodes = sorted(
        ident for ident in BUILDER_REQUIRED_NODE_IDS
        if len(report.find_all(id=ident)) != 1
    )
    if missing_builder_nodes:
        raise ValueError("unified Builder presentation nodes missing: " + ", ".join(missing_builder_nodes))
    # IDs and navigation/tab wiring remain fixed except for the exact Builder-owned additions.
    left_ids = Counter(x.get("id") for x in mother.find_all(id=True))
    right_ids = Counter(
        x.get("id") for x in report.find_all(id=True)
        if x.get("id") not in BUILDER_ADDED_NODE_TAGS
    )
    if left_ids != right_ids:
        missing, added = list((left_ids - right_ids).elements()), list((right_ids - left_ids).elements())
        raise ValueError(f"mother ID inventory changed; missing={missing[:12]}, added={added[:12]}")

    stable_selectors = [
        ("#overview > section.grid.two > article.card.bluf > p", "summary paragraph"),
        ("#fed .fc-fomc-observation", "FOMC core observation slot"),
        ("#fed .fed-live-tab-labels", "Fed live tab labels"),
        ("#fed .fc-fomc-meeting", "FOMC meeting slot"),
        ("#fed .fc-fomc-press", "FOMC press conference slot"),
        ("#fed .fc-fomc-rate", "FOMC policy rate slot"),
        ("#fed .fc-probs", "FedWatch probability cards"),
        ("#fed .fc-split-wrap", "FedWatch distribution bar and legend"),
        ("#fed .fc-fomc-weekly-events", "Fed weekly agenda wrapper"),
        ("#sp500-earnings-health", "S&P 500 earnings-health dashboard"),
        ("#market-analysis", "five-layer market analysis container"),
        ("#sentiment .sent > .sbox:last-child", "market sentiment interpretation card"),
        ("#sentiment .cnn-fg-preview .fg6-score", "CNN Fear & Greed score wrapper"),
        ("#view .focus-panel.focus-market .key", "Today Focus market observation slot"),
        ("#tac-side-tools", "QUICK ACCESS toolbar"),
    ]
    for selector, context in stable_selectors:
        left = require_one(mother, selector, "mother " + context)
        right = require_one(report, selector, "review " + context)
        omit = selector == "#fed .fc-fomc-weekly-events"
        include_style = selector in {"#market-analysis", "#sp500-earnings-health", "#sentiment .sent > .sbox:last-child", "#sentiment .cnn-fg-preview .fg6-score", "#view .focus-panel.focus-market .key"}
        left_compare, right_compare = left, right
        if selector == "#market-analysis":
            # The five content nodes and Builder-owned quick-read strip are dynamic;
            # the five mother-owned layers and all surrounding wrappers remain fixed.
            left_compare, right_compare = copy.deepcopy(left), copy.deepcopy(right)
            for dynamic in left_compare.select(".market-analysis-content") + right_compare.select(".market-analysis-content"):
                dynamic.clear()
            for dynamic in right_compare.select(".muse-speed"):
                dynamic.decompose()
        if selector == "#sp500-earnings-health":
            # MUSE hides this mother-owned slot when no fresh FactSet snapshot exists.
            # Permit only the exact display:none addition, while proving the original
            # style, DOM skeleton and every navigation anchor remain reserved.
            hidden_state = right.get("data-earnings-health-state") == "hidden-no-data"
            if hidden_state:
                if not right.has_attr("hidden"):
                    raise ValueError("earnings-health hidden-no-data state requires the hidden attribute")
                base_style = str(left.get("style") or "").strip().rstrip(";")
                expected_style = (base_style + ";" if base_style else "") + "display:none"
                if str(right.get("style") or "").strip().rstrip(";") != expected_style:
                    raise ValueError("earnings-health hidden state may only append display:none to the mother style")
                mother_links = mother.select('a[href="#sp500-earnings-health"]')
                report_links = report.select('a[href="#sp500-earnings-health"]')
                if len(mother_links) != len(report_links):
                    raise ValueError("earnings-health navigation anchor inventory changed")
                for source_link, report_link in zip(mother_links, report_links):
                    link_base = str(source_link.get("style") or "").strip().rstrip(";")
                    link_expected = (link_base + ";" if link_base else "") + "display:none"
                    if (not report_link.has_attr("hidden")
                            or report_link.get("data-earnings-health-state") != "hidden-no-data"
                            or str(report_link.get("style") or "").strip().rstrip(";") != link_expected):
                        raise ValueError("earnings-health navigation must be hidden without removing its mother slot")
                right_compare = copy.deepcopy(right)
                if left.has_attr("style"):
                    right_compare["style"] = left.get("style")
                else:
                    right_compare.attrs.pop("style", None)
            elif right.has_attr("hidden") or right.get("data-earnings-health-state"):
                raise ValueError("earnings-health hidden state is inconsistent with an available snapshot")
        if selector == "#tac-side-tools":
            # The unified Builder adds one explicit route back to the report homepage.
            right_compare = copy.deepcopy(right)
            for link in right_compare.select("a.tac-side-link"):
                if "早報首頁" in link.get_text(" ", strip=True):
                    link.decompose()
        if selector in {
            "#overview > section.grid.two > article.card.bluf > p",
            "#view .focus-panel.focus-market .key",
        }:
            # These mother-owned containers retain their exact tag and attributes.
            # Their editorial text and line-break count are data-driven and may
            # legitimately differ between reports; do not freeze old copy/paragraphs.
            shell = lambda node: (
                node.name,
                tuple(sorted((key, tuple(value) if isinstance(value, list) else str(value))
                             for key, value in node.attrs.items()))
            )
            same_shape = shell(left_compare) == shell(right_compare)
        else:
            same_shape = shape(left_compare, omit_dynamic_fed_rows=omit, include_style=include_style) == shape(right_compare, omit_dynamic_fed_rows=omit, include_style=include_style)
        if not same_shape:
            raise ValueError(f"{context} DOM skeleton changed from the approved mother")

    # Five-layer article content is dynamic, but its five mother-owned sections and evidence links are mandatory.
    expected_analysis = [
        ("political", "一、政治與地緣政治局勢"),
        ("policy_industry", "二、政策傳導與企業／產業鏈影響"),
        ("macro", "三、宏觀經濟傳導"),
        ("markets", "四、金融市場定價、情緒與風險"),
        ("strategy", "五、機構資金動向與投資策略"),
    ]
    for soup, label in ((mother, "mother"), (report, "review")):
        if label == "review":
            summary_card = require_one(soup, "#overview > section.grid.two > article.card.bluf", label + " summary")
            if summary_card.select("a, details.source-details, details.market-analysis-source-details, .source, .source-list, .summary-source, .summary-sources, p.market-analysis-sources") or "資料來源" in summary_card.get_text(" ", strip=True):
                raise ValueError(f"{label}: summary card exposes forbidden visible source disclosure")
        analysis = require_one(soup, "#market-analysis", label + " five-layer analysis")
        sections = analysis.select(":scope > .market-analysis-layer")
        actual = [(x.get("data-analysis-layer"), x.find(["h2", "h3", "h4"], recursive=False).get_text(" ", strip=True) if x.find(["h2", "h3", "h4"], recursive=False) else "") for x in sections]
        if actual != expected_analysis:
            raise ValueError(f"{label}: five-layer analysis headings/order mismatch: {actual}")
        if label == "review":
            for key, _ in expected_analysis:
                content = require_one(analysis, f'[data-analysis-content="{key}"]', label + " analysis content " + key)
                if not content.find("p", recursive=False):
                    raise ValueError(f"{label}: analysis layer {key} has no rendered paragraph")
                if content.select("a, details.market-analysis-source-details, .source, .source-list, .market-analysis-sources") or "資料來源" in content.get_text(" ", strip=True):
                    raise ValueError(f"{label}: analysis layer {key} exposes forbidden visible source disclosure")

    # Market commentary is dynamic text only; preserve every mother-owned note skeleton and inline style.
    left_notes = mother.select(".market-reason")
    right_notes = report.select(".market-reason")
    if len(left_notes) != len(right_notes) or [
        shape(node, include_style=True) for node in left_notes
    ] != [
        shape(node, include_style=True) for node in right_notes
    ]:
        raise ValueError("market observation DOM skeleton or inline styles changed from the approved mother")

    # Verify the two tab radio controls and label wiring without diffing their dynamic panel contents.
    for soup, label in ((mother, "mother"), (report, "review")):
        radios = soup.select("#fed .fed-live-tabs > input[type=radio]")
        labels = soup.select("#fed .fed-live-tab-labels > label")
        if len(radios) != 2 or len(labels) != 2:
            raise ValueError(f"{label}: Fed live tabs must retain exactly two radio controls and two labels")
        if [(x.get("id"), x.get("name"), x.get("type")) for x in radios] != [
            ("fed-live-tab-watch", "fed-live-tab", "radio"),
            ("fed-live-tab-fomc", "fed-live-tab", "radio"),
        ]:
            raise ValueError(f"{label}: Fed live radio IDs/order changed")
        if [x.get("for") for x in labels] != ["fed-live-tab-watch", "fed-live-tab-fomc"]:
            raise ValueError(f"{label}: Fed live tab label wiring changed")

    # The weekly agenda's generated rows are dynamic, but its four fixed slots must remain.
    for soup, label in ((mother, "mother"), (report, "review")):
        box = require_one(soup, "#fed .fc-fomc-weekly-events", label + " Fed agenda")
        for selector in (".fc-fomc-weekly-events-title", ".fc-fomc-weekly-events-list",
                         ".fc-fomc-weekly-event-template", ".fc-fomc-weekly-events-empty"):
            require_one(box, selector, label + " Fed agenda slot")
    # Today Focus is a mother-owned three-tab component. Its data text may
    # change, but tab wiring, panel shells, the core callout tree, and the
    # key-level disclosure controls must remain the approved mother structure.
    expected_focus_panels = [
        ["focus-panel", "focus-market"],
        ["focus-panel", "focus-levels"],
        ["focus-panel", "focus-core"],
    ]
    for soup, label in ((mother, "mother"), (report, "review")):
        view = require_one(soup, "#view", label + " Today Focus")
        tabs = require_one(view, ".focus-tabs", label + " Today Focus tabs")
        radios = tabs.select(":scope > input[type=radio]")
        labels = tabs.select(":scope > .focus-tab-labels > label")
        panels = tabs.select(":scope > .focus-panels > .focus-panel")
        if len(radios) != 3 or len(labels) != 3 or len(panels) != 3:
            raise ValueError(f"{label}: Today Focus must retain exactly three radios, labels and panels")
        if [(x.get("id"), x.get("name"), x.get("type")) for x in radios] != [
            ("focus-tab-market", "focus-tab", "radio"),
            ("focus-tab-levels", "focus-tab", "radio"),
            ("focus-tab-core", "focus-tab", "radio"),
        ]:
            raise ValueError(f"{label}: Today Focus radio IDs/order changed")
        if [x.get("for") for x in labels] != [
            "focus-tab-market", "focus-tab-levels", "focus-tab-core"
        ]:
            raise ValueError(f"{label}: Today Focus label wiring changed")
        if [x.get("class") for x in panels] != expected_focus_panels:
            raise ValueError(f"{label}: Today Focus panel order/classes changed")
        levels_key = require_one(view, ".focus-panel.focus-levels > .key", label + " key levels slot")
        # The approved Monday and weekday mothers use different native disclosure classes.
        # Validate the selected mother contract; never force one template's selector onto the other.
        disclosure_selector = "details.compact-disclosure" if args.template == "monday" else "details.source-details"
        levels_disclosure = require_one(
            levels_key, disclosure_selector, label + " key levels disclosure"
        )
        require_one(levels_disclosure, "summary", label + " key levels disclosure summary")
        if len(levels_disclosure.find_all("div", recursive=False)) != 1:
            raise ValueError(f"{label}: key levels disclosure body wrapper changed")
        if any(getattr(child, "name", None) == "div" for child in levels_key.children):
            raise ValueError(f"{label}: key levels content slot contains injected card wrappers")
        mother_levels = require_one(
            mother, f"#view .focus-panel.focus-levels .key {disclosure_selector} > summary", "mother key levels summary"
        )
        report_levels = require_one(
            report, f"#view .focus-panel.focus-levels .key {disclosure_selector} > summary", "review key levels summary"
        )
        if shape(mother_levels) != shape(report_levels):
            raise ValueError(f"{label}: key levels disclosure summary changed")
        core_callout = require_one(
            view, ".focus-panel.focus-core > .callout", label + " core observation callout"
        )
        expected_core_headings = 1 if args.template == "monday" else 5
        actual_core_headings = len(core_callout.find_all("b", recursive=False))
        if actual_core_headings != expected_core_headings:
            raise ValueError(
                f"{label}: core observation heading slots {actual_core_headings} != "
                f"the {args.template} mother contract ({expected_core_headings})"
            )
        # Earnings cards are repeated data rows, but each row must be cloned from
    # the correct mother prototype and populated through its existing slots.
    def earnings_prototypes(soup, template_label):
        panel = require_one(soup, "#earnings .week-earnings-panels", template_label + " earnings panel")
        cards = panel.select("details.earnings-accordion")
        upcoming = next((card for card in cards if card.select_one(".earnings-results-grid") is None), None)
        published = next((card for card in cards if card.select_one(".earnings-results-grid") is not None), None)
        if template_label == "mother" and args.template == "monday":
            retrospective = soup.select_one("#last-week-earnings .earnings-accordion-list details.earnings-accordion")
            if retrospective is not None and retrospective.select_one(".earnings-results-grid") is not None:
                published = retrospective
        if upcoming is None:
            raise ValueError(f"{template_label}: upcoming earnings mother prototype missing")
        return upcoming, published

    mother_upcoming, mother_published = earnings_prototypes(mother, "mother")
    expected_upcoming_fields = len(mother_upcoming.select(".earnings-accordion-details > .earnings-detail-field"))
    if mother_published is None:
        if args.template == "monday":
            raise ValueError("Monday mother retrospective published earnings prototype missing")
        raise ValueError("weekday mother published earnings prototype missing")
    expected_published_fields = len(mother_published.select(".earnings-accordion-details > .earnings-detail-field"))
    if expected_upcoming_fields not in (1, 5) or expected_published_fields not in (3, 5):
        raise ValueError(
            f"unexpected earnings mother slot counts: upcoming={expected_upcoming_fields}, published={expected_published_fields}"
        )

    def validate_earnings_card_shell(card, published, context):
        details = card.select_one(".earnings-accordion-details")
        if details is None:
            raise ValueError(f"{context}: earnings detail wrapper missing")
        fields = details.find_all("div", class_="earnings-detail-field", recursive=False)
        expected = expected_published_fields if published else expected_upcoming_fields
        if len(fields) != expected:
            raise ValueError(f"{context}: detail-field count {len(fields)} != mother prototype {expected}")
        grid = details.find("div", class_="earnings-results-grid", recursive=False)
        if published:
            if grid is None:
                raise ValueError(f"{context}: published card lost its mother results grid")
            actual_cards = grid.find_all("div", class_="earnings-actual-card", recursive=False)
            if len(actual_cards) != 2:
                raise ValueError(f"{context}: published card must retain two EPS/revenue mother cards")
            for actual in actual_cards:
                if len(actual.select(".earnings-actual-line")) != 2 or len(actual.select(".earnings-actual-status")) != 1:
                    raise ValueError(f"{context}: actual result card slots changed")
                if len(actual.select(".earnings-actual-note")) != 1:
                    raise ValueError(f"{context}: actual result evidence-note slot changed")
        elif grid is not None:
            raise ValueError(f"{context}: upcoming card unexpectedly contains published result grid")

    for soup, label in ((report, "review"),):
        panel = require_one(soup, "#earnings .week-earnings-panels", label + " earnings panel")
        for group in panel.select(":scope > .calendar-status-group"):
            heading = group.select_one(".calendar-status-heading")
            group_class = "published" if heading and "published" in heading.get("class", []) else (
                "upcoming" if heading and "upcoming" in heading.get("class", []) else "today"
            )
            for index, card in enumerate(group.select(":scope > .earnings-accordion-list > details.earnings-accordion")):
                validate_earnings_card_shell(card, group_class == "published", f"{label} {group_class} earnings card {index + 1}")
    if args.template == "monday":
        for index, card in enumerate(report.select("#last-week-earnings .earnings-accordion-list > details.earnings-accordion")):
            validate_earnings_card_shell(card, True, f"review Monday retrospective earnings card {index + 1}")

    if args.template == "monday":
            core_disclosure = require_one(
                core_callout, "details.compact-disclosure", label + " core observation disclosure"
            )
            if len(core_disclosure.find_all("div", recursive=False)) != 2:
                raise ValueError(f"{label}: core observation disclosure must retain two mother detail slots")
    left_core = require_one(mother, "#view .focus-panel.focus-core > .callout", "mother core callout")
    right_core = require_one(report, "#view .focus-panel.focus-core > .callout", "review core callout")
    if shape(left_core) != shape(right_core):
        raise ValueError("Today Focus core callout DOM skeleton changed from the approved mother")
    left_levels = require_one(mother, "#view .focus-panel.focus-levels > .key", "mother key levels slot")
    right_levels = require_one(report, "#view .focus-panel.focus-levels > .key", "review key levels slot")
    if (left_levels.name, tuple(sorted((k, tuple(v) if isinstance(v, list) else str(v))
                                      for k, v in left_levels.attrs.items()))) != (
        right_levels.name, tuple(sorted((k, tuple(v) if isinstance(v, list) else str(v))
                                        for k, v in right_levels.attrs.items()))
    ):
        raise ValueError("Today Focus key levels content-slot wrapper changed")

    if args.template == "monday":
        for selector in ("#last-week-calendar details.last-week-calendar-collapse > summary",
                         "#last-week-earnings details.last-week-earnings-collapse > summary"):
            if shape(require_one(mother, selector, "mother Monday disclosure")) != shape(require_one(report, selector, "review Monday disclosure")):
                raise ValueError(f"Monday disclosure DOM changed: {selector}")
    elif mother.select("#last-week-calendar, #last-week-earnings") or report.select("#last-week-calendar, #last-week-earnings"):
        raise ValueError("weekday report unexpectedly contains Monday-only disclosure sections")

    print(f"PASS: mother-owned DOM contract unchanged ({args.template}); style/script, ID inventory, summary, Fed, toolbar and disclosures verified")


if __name__ == "__main__":
    main()
