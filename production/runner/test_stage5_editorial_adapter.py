#!/usr/bin/env python3
"""Main Stage 5 editorial adapter regression against the captured 2026-12-01 Run."""
from __future__ import annotations

import copy
import json
import tempfile
from pathlib import Path
import unittest

from run_stage5 import normalize_stage4_editorial_for_builder, prepare_pending_aware_interaction_smoke

ROOT = Path(__file__).resolve().parents[2]
RUN_ID = "TAC-2026-12-01-46524408951"
RUN_DIR = ROOT / "production" / "runs" / RUN_ID
CHECKED_AT = "2026-12-01T09:30:00Z"
LAYERS = ("political", "policy_industry", "macro", "markets", "strategy")
DOMAINS = (
    "us_policy", "us_china", "geopolitics",
    "trade_sanctions", "major_economies", "energy_resources",
)


class Stage5EditorialAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        required = (
            "report-data.json",
            "stage4-editorial-content.json",
            "market-source-verification-manifest.json",
            "market-history-browser-observations.json",
        )
        for name in required:
            if not (RUN_DIR / name).is_file():
                raise RuntimeError(f"Missing same-Run Stage 5 adapter fixture: {name}")
        cls.fixture = json.loads((RUN_DIR / "report-data.json").read_text(encoding="utf-8"))
        cls.editorial = json.loads((RUN_DIR / "stage4-editorial-content.json").read_text(encoding="utf-8"))
        cls.manifest = json.loads((RUN_DIR / "market-source-verification-manifest.json").read_text(encoding="utf-8"))
        cls.observations = json.loads((RUN_DIR / "market-history-browser-observations.json").read_text(encoding="utf-8"))

    def build(self):
        fixture = copy.deepcopy(self.fixture)
        editorial_before = copy.deepcopy(self.editorial)
        manifest_before = copy.deepcopy(self.manifest)
        observations_before = copy.deepcopy(self.observations)
        receipt = normalize_stage4_editorial_for_builder(
            fixture, self.editorial, self.manifest, CHECKED_AT, self.observations
        )
        self.assertEqual(self.editorial, editorial_before)
        self.assertEqual(self.manifest, manifest_before)
        self.assertEqual(self.observations, observations_before)
        return fixture, receipt

    def test_stage4_five_quick_read_sentences_reach_builder_without_synthetic_copy(self):
        editorial = copy.deepcopy(self.editorial)
        editorial["summary_points"] = [
            {"label": f"速讀{i + 1}", "text": f"Stage 4 authored quick-read sentence {i + 1}."}
            for i in range(5)
        ]
        fixture = copy.deepcopy(self.fixture)
        fixture.pop("market_analysis_takeaways", None)
        fixture.pop("market_analysis_structured", None)
        receipt = normalize_stage4_editorial_for_builder(
            fixture, editorial, self.manifest, CHECKED_AT, self.observations
        )
        takeaways = fixture.get("market_analysis_takeaways") or []
        self.assertEqual(len(takeaways), 5)
        self.assertEqual(
            [item["takeaway"] for item in takeaways],
            [item["text"] for item in editorial["summary_points"]],
        )
        self.assertEqual(
            [item["layer"] for item in takeaways],
            list(LAYERS),
        )
        self.assertNotIn("market_analysis_structured", fixture)
        self.assertEqual(receipt["builder_layout"]["quick_read_count"], 5)
        self.assertEqual(receipt["builder_layout"]["structured_layer_count"], 0)

    def test_same_run_identity_and_five_layer_original_text_are_preserved(self):
        self.assertEqual(self.editorial["run_id"], RUN_ID)
        self.assertEqual(self.editorial["report_date"], "2026-12-01")
        self.assertEqual(self.editorial["trading_date"], "2026-11-30")
        fixture, receipt = self.build()
        self.assertEqual(set(fixture["market_analysis"]), set(LAYERS))
        for key in LAYERS:
            self.assertEqual(
                fixture["market_analysis"][key]["paragraphs"][0],
                self.editorial["market_analysis"][key].strip(),
            )
            self.assertTrue(fixture["market_analysis"][key]["sources"], key)
        self.assertEqual(receipt["source_count_by_layer"], {
            "political": 3, "policy_industry": 2, "macro": 4, "markets": 27, "strategy": 4,
        })
        expected_news_urls = {
            "political": {
                "https://www.reuters.com/world/us-issues-advisory-saying-china-is-riskier-business-2026-11-30/",
                "https://www.reuters.com/technology/nvidia-deploy-tracking-tools-curb-chip-smuggling-2026-11-30/",
                "https://www.investing.com/news/stock-market-news/european-shares-gain-on-tech-boost-spain-election-optimism-5055112",
            },
            "policy_industry": {
                "https://www.reuters.com/technology/nvidia-deploy-tracking-tools-curb-chip-smuggling-2026-11-30/",
                "https://www.reuters.com/world/us-issues-advisory-saying-china-is-riskier-business-2026-11-30/",
            },
            "macro": {
                "https://english.www.gov.cn/archive/statistics/202611/30/content_WS6b0d15f0c6d00ca5f9a0ea7c.html",
                "https://www150.statcan.gc.ca/n1/daily-quotidien/261130/dq261130a-eng.htm",
                "https://malaysia.news.yahoo.com/italy-eu-harmonised-cpi-stable-102815408.html",
                "https://www.reuters.com/markets/europe/german-retail-sales-rise-less-than-expected-october-2026-11-30/",
            },
        }
        for layer, expected_urls in expected_news_urls.items():
            actual_urls = {source["url"] for source in fixture["market_analysis"][layer]["sources"]}
            self.assertEqual(actual_urls, expected_urls, layer)

    def test_explicit_layer_sources_do_not_require_legacy_default_news_urls(self):
        editorial = copy.deepcopy(self.editorial)
        macro_url = "https://www.reuters.com/markets/europe/german-retail-sales-rise-less-than-expected-october-2026-11-30/"
        # The explicit Stage 4 layer payload is authoritative. Remove the URL
        # from the news list to prove Stage 5 does not eagerly resolve legacy
        # hard-coded news defaults before honoring the explicit source list.
        editorial["headlines"] = [
            item for item in editorial.get("headlines", [])
            if item.get("url") != macro_url
        ]
        editorial["focus_news"] = [
            item for item in editorial.get("focus_news", [])
            if item.get("url") != macro_url
        ]
        editorial["market_analysis"]["macro"] = {
            "paragraphs": [str(editorial["market_analysis"]["macro"]).strip()],
            "sources": [{
                "label": "Germany retail sales release",
                "url": macro_url,
                "status": "VERIFIED",
                "published_at": "2026-11-30T07:00:00Z",
                "checked_at": CHECKED_AT,
            }],
        }
        fixture = copy.deepcopy(self.fixture)
        normalize_stage4_editorial_for_builder(
            fixture, editorial, self.manifest, CHECKED_AT, self.observations
        )
        self.assertEqual(
            fixture["market_analysis"]["macro"]["sources"],
            editorial["market_analysis"]["macro"]["sources"],
        )

    def test_current_stage4_url_source_and_findings_schema_is_supported(self):
        editorial = copy.deepcopy(self.editorial)
        political_urls = [
            "https://www.reuters.com/world/us-issues-advisory-saying-china-is-riskier-business-2026-11-30/",
            "https://www.reuters.com/technology/nvidia-deploy-tracking-tools-curb-chip-smuggling-2026-11-30/",
            "https://www.investing.com/news/stock-market-news/european-shares-gain-on-tech-boost-spain-election-optimism-5055112",
        ]
        editorial["market_analysis"]["political"] = {
            "paragraphs": ["Current Stage 4 political analysis."],
            "sources": political_urls,
        }
        editorial["political_scan"] = {
            "domains_checked": list(DOMAINS),
            "domains": [
                {"domain": domain, "note": f"{domain} scanned; no other material policy event omitted."}
                for domain in DOMAINS
            ],
            "checked_at": CHECKED_AT,
            "findings": [
                {"domain": "us_policy", "status": "confirmed_development",
                 "finding": "A legislative development remains pending final enactment.",
                 "sources": [political_urls[0]]},
                {"domain": "us_china", "status": "ongoing_scrutiny",
                 "finding": "Congressional scrutiny continues.",
                 "sources": [political_urls[1]]},
                {"domain": "major_economies", "status": "market_expectation_not_official_decision",
                 "finding": "This is a market expectation, not an official decision.",
                 "sources": [political_urls[2]]},
            ],
        }
        fixture = copy.deepcopy(self.fixture)
        receipt = normalize_stage4_editorial_for_builder(
            fixture, editorial, self.manifest, CHECKED_AT, self.observations
        )
        self.assertEqual(receipt["political_findings"], 3)
        self.assertEqual(fixture["political_scan"]["domains_checked"], list(DOMAINS))
        self.assertEqual(
            {item["classification"] for item in fixture["political_scan"]["findings"]},
            {"confirmed_development", "ongoing_scrutiny", "market_expectation_not_official_decision"},
        )
        self.assertEqual(
            {item["source_url"] for item in fixture["political_scan"]["findings"]},
            set(political_urls),
        )

    def test_every_layer_source_has_a_real_url_status_and_timestamp(self):
        fixture, _ = self.build()
        allowed_status = {
            "VERIFIED", "BACKUP_VERIFIED", "PENDING_CURRENT_RUN_BROWSER_OBSERVATION",
        }
        for layer, payload in fixture["market_analysis"].items():
            for index, source in enumerate(payload["sources"]):
                self.assertTrue(source["label"], (layer, index))
                self.assertTrue(source["url"].startswith("https://"), (layer, index, source))
                self.assertIn(source["status"], allowed_status, (layer, index, source))
                self.assertTrue(source["published_at"] or source["checked_at"], (layer, index, source))

    def test_move_and_fear_greed_states_are_not_promoted(self):
        fixture, receipt = self.build()
        market_sources = fixture["market_analysis"]["markets"]["sources"]
        move = [source for source in market_sources if "tradingview.com/symbols/ICE-MOVE/" in source["url"]]
        fear_greed = [source for source in market_sources if "fgscore.com" in source["url"]]
        self.assertEqual(len(move), 1)
        self.assertEqual(move[0]["status"], "PENDING_CURRENT_RUN_BROWSER_OBSERVATION")
        self.assertEqual(len(fear_greed), 1)
        self.assertEqual(fear_greed[0]["status"], "BACKUP_VERIFIED")
        self.assertEqual(receipt["screenshot_evidence"]["move"], "USER_PROVIDED_SCREENSHOT")
        self.assertEqual(receipt["screenshot_evidence"]["fedwatch"], "USER_PROVIDED_SCREENSHOT_NO_URL")
        # No URL exists for the user-provided FedWatch screenshot; never fabricate one.
        all_urls = [source["url"].lower() for payload in fixture["market_analysis"].values() for source in payload["sources"]]
        self.assertFalse(any("fedwatch" in url for url in all_urls))

    def test_political_findings_have_supported_classifications_and_six_domains(self):
        fixture, receipt = self.build()
        scan = fixture["political_scan"]
        self.assertEqual(scan["domains_checked"], list(DOMAINS))
        self.assertEqual(receipt["political_domains_checked"], 6)
        findings = scan["findings"]
        self.assertEqual([item["classification"] for item in findings], [
            "political_statement", "announced_not_implemented", "market_expectation",
        ])
        self.assertEqual(len(findings), 3)
        for item in findings:
            self.assertTrue(item["source_url"].startswith("https://"))
            self.assertTrue(item["published_at"])
            self.assertTrue(item["checked_at"])
            self.assertTrue(item["transmission"])

    def test_three_scenarios_exist_only_in_stage5_fixture_copy(self):
        fixture, receipt = self.build()
        strategy = fixture["market_analysis"]["strategy"]["paragraphs"]
        for label in ("基準情境", "風險情境", "嚴重情境"):
            self.assertTrue(any(label in paragraph for paragraph in strategy), label)
        self.assertEqual(receipt["scenario_labels"], ["基準情境", "風險情境", "嚴重情境"])
        # The accepted Stage 4 text remains untouched and is not rewritten with new labels.
        original = self.editorial["market_analysis"]["strategy"]
        self.assertIsInstance(original, str)
        self.assertFalse(any(label in original for label in ("基準情境", "風險情境", "嚴重情境")))

    def test_original_stage1_to_stage4_files_are_not_modified(self):
        before = {
            name: (RUN_DIR / name).read_bytes()
            for name in (
                "report-data.json",
                "stage4-editorial-content.json",
                "market-source-verification-manifest.json",
                "market-history-browser-observations.json",
            )
        }
        self.build()
        for name, raw in before.items():
            self.assertEqual((RUN_DIR / name).read_bytes(), raw, name)


    def test_stage4_source_field_alias_is_accepted(self):
        editorial = copy.deepcopy(self.editorial)
        reference = (editorial.get("focus_news") or editorial.get("headlines") or [])[0]
        expected_url = reference["url"]
        for layer in LAYERS:
            prior = editorial["market_analysis"][layer]
            paragraph = " ".join(prior.get("paragraphs", [])) if isinstance(prior, dict) else str(prior)
            editorial["market_analysis"][layer] = {
                "paragraphs": [paragraph or f"{layer} analysis"],
                "sources": [{
                    "source": reference.get("source") or reference.get("label") or "Reuters",
                    "url": expected_url,
                    "status": "VERIFIED",
                    "published_at": reference.get("published_at") or "2026-12-01T12:00:00Z",
                    "checked_at": CHECKED_AT,
                }],
            }
        editorial["political_scan"] = {
            "domains_checked": list(DOMAINS),
            "domains": [
                {"domain": domain, "note": f"{domain} scanned; no new material policy event verified."}
                for domain in DOMAINS
            ],
            "checked_at": CHECKED_AT,
            "findings": [],
            "no_material_change_note": "All six domains were checked; no new material policy event was verified.",
        }
        fixture = copy.deepcopy(self.fixture)
        normalize_stage4_editorial_for_builder(
            fixture, editorial, self.manifest, CHECKED_AT, self.observations
        )
        for layer in LAYERS:
            actual = fixture["market_analysis"][layer]["sources"]
            self.assertEqual(actual[0]["url"], expected_url, layer)
            self.assertTrue(actual[0]["label"], layer)

    def test_explicit_empty_findings_and_no_material_change_are_not_synthesized(self):
        editorial = copy.deepcopy(self.editorial)
        editorial["political_scan"] = {
            "domains_checked": list(DOMAINS),
            "domains": [
                {"domain": domain, "note": f"{domain} 已完成掃描，未確認新增重大政策事件。"}
                for domain in DOMAINS
            ],
            "checked_at": CHECKED_AT,
            "findings": [],
            "no_material_change_note": "六領域均已完成掃描；本新聞窗口未確認新增重大政策事件。",
        }
        fixture = copy.deepcopy(self.fixture)
        receipt = normalize_stage4_editorial_for_builder(
            fixture, editorial, self.manifest, CHECKED_AT, self.observations
        )
        self.assertEqual(fixture["political_scan"]["findings"], [])
        self.assertEqual(
            fixture["political_scan"]["no_material_change_note"],
            editorial["political_scan"]["no_material_change_note"],
        )
        self.assertEqual(receipt["political_findings"], 0)
        self.assertEqual(receipt["scenario_labels"], [])
        self.assertEqual(set(fixture["political_scan"]["domain_notes"]), set(DOMAINS))
        self.assertTrue(all(fixture["political_scan"]["domain_notes"].values()))
        self.assertEqual(fixture["market_analysis"]["strategy"]["paragraphs"],
                         editorial["market_analysis"]["strategy"].get("paragraphs")
                         if isinstance(editorial["market_analysis"]["strategy"], dict)
                         else [editorial["market_analysis"]["strategy"]])


    def test_fedwatch_official_source_url_is_not_mistaken_for_screenshot_url(self):
        editorial = copy.deepcopy(self.editorial)
        cme_url = "https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool.html"
        editorial.setdefault("source_evidence", []).append({
            "claim": "CME FedWatch screenshot evidence for the current Run",
            "source": "CME Group | FedWatch Tool",
            "url": cme_url,
            "published_at": "2026-12-16T04:25:00+08:00",
            "checked_at": CHECKED_AT,
            "verification_status": "VERIFIED",
        })
        editorial_before = copy.deepcopy(editorial)
        fixture = copy.deepcopy(self.fixture)

        receipt = normalize_stage4_editorial_for_builder(
            fixture, editorial, self.manifest, CHECKED_AT, self.observations
        )

        # The official CME page is a source citation, not a locator for the
        # user-provided screenshot. Stage 5 must neither reject the citation
        # nor promote it into market-analysis screenshot/source evidence.
        self.assertEqual(editorial, editorial_before)
        self.assertEqual(
            receipt["screenshot_evidence"]["fedwatch"],
            "USER_PROVIDED_SCREENSHOT_NO_URL",
        )
        market_urls = [
            source["url"]
            for layer in fixture["market_analysis"].values()
            for source in layer["sources"]
        ]
        self.assertNotIn(cme_url, market_urls)


    def test_run_scoped_interaction_adapter_allows_verified_official_ons_and_zew_sources(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temporary_dir:
            adapter_path, record = prepare_pending_aware_interaction_smoke(Path(temporary_dir))
            adapter = adapter_path.read_text(encoding="utf-8")

        self.assertIn('host === "ons.gov.uk" || host.endsWith(".ons.gov.uk")', adapter)
        self.assertIn('source.includes("office for national statistics") || source.includes("ons")', adapter)
        self.assertIn('host === "zew.de" || host.endsWith(".zew.de")', adapter)
        self.assertIn('source.includes("zew")', adapter)
        self.assertIn("officialOecd", adapter)
        self.assertIn("officialOns || officialZew", adapter)
        self.assertIn("official ONS and official ZEW", record["source_policy_extension"])
        self.assertIn("|Musalem", adapter)
        self.assertIn("St. Louis Fed President Musalem", record["calendar_agenda_policy_extension"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
