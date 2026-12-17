#!/usr/bin/env python3
"""Regression tests: distinguish prior observations from current source-page fetching."""
import copy
import json
from pathlib import Path
from build_market_source_verification_manifest import build_manifest
from build_review_html import apply_market_source_verification_manifest

def main():
    data=json.loads(Path("production/testdata/report-data-2026-11-23.json").read_text(encoding="utf-8"))
    result=build_manifest(data,"2026-11-23")
    assert result["row_count"]==44
    assert result["verified_count"]==0
    assert result["pending_count"]==44
    assert result["status"]=="DELIVERED_WITH_NOTES"
    # Preserve operationally distinct failures even though none is a verified quote.
    failure_observations = {
        ("global_markets", "道瓊工業指數"): {
            "status": "TOOL_READ_FAILURE", "read_status": "TOOL_READ_FAILURE",
            "source_page_fetched": False,
        },
        ("global_markets", "標普500指數"): {
            "status": "SOURCE_NO_DATA", "read_status": "SOURCE_NO_DATA",
            "source_page_fetched": True,
        },
    }
    failure_manifest = build_manifest(data, "2026-11-23", failure_observations)
    failure_rows = {(r["group"], r["name"]): r for r in failure_manifest["rows"]}
    assert failure_rows[("global_markets", "道瓊工業指數")]["market_data_status"] == "TOOL_READ_FAILURE"
    assert failure_rows[("global_markets", "標普500指數")]["market_data_status"] == "SOURCE_NO_DATA"
    assert failure_manifest["market_status_counts"]["TOOL_READ_FAILURE"] == 1
    assert failure_manifest["market_status_counts"]["SOURCE_NO_DATA"] == 1
    assert sum(failure_manifest["market_status_counts"].values()) == 44
    assert failure_manifest["pending_count"] == 44
    assert result["source_pages_fetched"] is False
    assert result["displayed_values_independently_reconciled"] is False
    assert result["prior_observation_reused_count"]==0
    assert result["prior_observation_missing_time_count"]==44
    assert result["browser_observation_records_complete"] is False
    assert result["observation_record_hash_missing_count"]==0
    assert result["raw_response_sha256_saved_count"]==0
    assert len({(r["group"],r["name"]) for r in result["rows"]})==44
    assert all(r["verification_status"]=="PENDING_CURRENT_RUN_BROWSER_OBSERVATION" for r in result["rows"])
    assert all(r["verification_status"]!="BACKUP_VERIFIED" for r in result["rows"])
    pending=[r for r in result["rows"] if r["verification_status"]=="PENDING_CURRENT_RUN_BROWSER_OBSERVATION"]
    assert len(pending)==44
    verified=[r for r in result["rows"] if r["verification_status"] in ("VERIFIED","BACKUP_VERIFIED")]
    assert all(r["source_page_fetched"] is False for r in result["rows"])
    assert all(r["display_value_reconciled"] is False for r in result["rows"])
    assert verified==[]
    assert all(r["observation_provenance"]=="NO_COMPLETE_CURRENT_RUN_OBSERVATION" for r in result["rows"])
    assert all(r["evidence_status"]=="SOURCE_OBSERVATION_PENDING" for r in result["rows"])
    assert all(r["observation_record_sha256"] is None for r in result["rows"])
    assert all(r["browser_observation_record"] is None for r in result["rows"])
    
    
    
    
    for row in verified:
        if row["group"] in ("energy","metals"):
            assert str(row["display"]).removesuffix("%")==str(row["browser_observation_record"]["observed_value"]),row["name"]
        if row["group"]=="sectors":
            assert str(row["change_display"])==str(row["browser_observation_record"]["observed_change"]),row["name"]
            assert row["browser_observation_record"]["observed_value"] is not None,row["name"]
    bond_rows={r["name"]:r for r in result["rows"] if r["group"]=="bonds"}
    expected={
      "2年期美債殖利率":"https://www.investing.com/rates-bonds/u.s.-2-year-bond-yield-historical-data",
      "10年期美債殖利率":"https://www.investing.com/rates-bonds/u.s.-10-year-bond-yield-historical-data",
      "30年期美債殖利率":"https://www.investing.com/rates-bonds/u.s.-30-year-bond-yield-historical-data"}
    assert set(bond_rows)==set(expected)
    for name,url in expected.items():
        assert bond_rows[name]["source_url"]==url
        assert bond_rows[name]["source_role"]=="PRIMARY"
        assert "home.treasury.gov" in bond_rows[name]["cross_check_url"]
        assert bond_rows[name]["cross_check_role"]=="CROSS_CHECK_ONLY"
    assert all(r["raw_response_sha256"] is None for r in result["rows"])
    assert "舊 Fixture 觀察紀錄不納入驗證" in result["warning"]
    assert all(r["observed_at_tw"] is None for r in result["rows"])

    # A directly observed exchange holiday is distinct from a missing quote.
    closed_data = copy.deepcopy(data)
    closed_data["global_markets"]["日經225"]["display"] = "-"
    closed_data["global_markets"]["日經225"]["change_display"] = "休市"
    closed_data["global_markets"]["日經225"]["source"]["data_date"] = "2026-11-23"
    closed_data["report_date"] = "2026-11-24"
    closed_data["trading_date"] = "2026-11-23"
    # This is a synthetic whole-session closure fixture; align every source date to the synthetic trading date.
    for group in ("global_markets", "bonds", "fx", "energy", "metals", "risk"):
        for item in (closed_data.get(group) or {}).values():
            source = item.get("source") or {}
            source["data_date"] = "2026-11-23"
    for source in (closed_data.get("sector_sources") or {}).values():
        source["data_date"] = "2026-11-23"
    closed_observations = {
        ("global_markets", "日經225"): {
            "read_status": "MARKET_CLOSED",
            "source_page_fetched": True,
            "source_url": closed_data["global_markets"]["日經225"]["source"]["url"],
            "target_date": "2026-11-23",
            "expected_display_value": "-",
            "instrument_identity_status": "VERIFIED",
            "instrument_identity": "Nikkei 225 cash index",
            "field_mapping_status": "VERIFIED",
            "closure_evidence_url": "https://www8.cao.go.jp/chosei/shukujitsu/gaiyou.html",
            "closure_evidence_reader_ref": "synthetic-closure-test-ref",
            "closure_evidence_line_start": 19,
            "closure_evidence_line_end": 40,
            "provenance": "CURRENT_CHATGPT_WEB_OPEN_OBSERVATION",
            "read_method": "CHATGPT_WEB_OPEN_HISTORICAL_PAGE",
            "prior_observation_reused": False,
            "finished_at_utc": "2026-11-27T00:00:00Z",
            "finished_at_tw": "2026-11-27T08:00:00+08:00",
        }
    }
    closed_manifest = build_manifest(closed_data, "2026-11-24", closed_observations)
    nikkei_row = next(r for r in closed_manifest["rows"]
                      if r["group"] == "global_markets" and r["name"] == "日經225")
    assert nikkei_row["verification_status"] == "CLOSED"
    assert nikkei_row["display_value_reconciled"] is True
    assert nikkei_row["display_value_matches_saved_observation"] is False
    # Regression: browser readers may explicitly serialize an unknown expected display as null.
    # The manifest must reconcile against the already-populated fixture display ("-"), not reject closure.
    null_expected_observations = copy.deepcopy(closed_observations)
    null_expected_observations[("global_markets", "日經225")]["expected_display_value"] = None
    null_expected_manifest = build_manifest(closed_data, "2026-11-24", null_expected_observations)
    null_expected_row = next(r for r in null_expected_manifest["rows"]
                             if r["group"] == "global_markets" and r["name"] == "日經225")
    assert null_expected_row["verification_status"] == "CLOSED"
    assert null_expected_row["browser_observation_record"]["expected_display_value"] == "-"
    assert nikkei_row["evidence_status"] == "MARKET_CLOSED_OFFICIAL_HOLIDAY_EVIDENCE"
    assert closed_manifest["verified_count"] == 0
    assert closed_manifest["closed_count"] == 1
    assert closed_manifest["pending_count"] == 43
    assert closed_manifest["status"] == "DELIVERED_WITH_NOTES"
    closed_render = copy.deepcopy(closed_data)
    closed_overlay = apply_market_source_verification_manifest(closed_render, closed_manifest)
    assert closed_render["global_markets"]["日經225"]["display"] == "-"
    assert closed_render["global_markets"]["日經225"]["change_display"] == "休市"
    assert closed_render["global_markets"]["日經225"]["qa_status"] == "market_closed"
    assert closed_overlay["closed_count"] == 1

    # MOVE closure is evidenced independently by SIFMA's official fixed-income holiday notice.
    move_closed_data = copy.deepcopy(closed_data)
    move_item = move_closed_data["risk"]["move"]
    move_closed_data["report_date"] = "2026-11-27"
    move_closed_data["trading_date"] = "2026-11-26"
    for group in ("global_markets", "bonds", "fx", "energy", "metals", "risk"):
        for item in (move_closed_data.get(group) or {}).values():
            (item.get("source") or {})["data_date"] = "2026-11-26"
    for source in (move_closed_data.get("sector_sources") or {}).values():
        source["data_date"] = "2026-11-26"
    move_item["display"] = "-"
    move_item["change_display"] = "休市"
    move_source = move_item["source"]
    move_source["data_date"] = "2026-11-26"
    move_closed_observation = {
        ("risk", "move"): {
            "read_status": "MARKET_CLOSED",
            "source_page_fetched": True,
            "source_url": move_source["url"],
            "target_date": "2026-11-26",
            "expected_display_value": "-",
            "page_title": "ICE BofAML MOVE (MOVE) Historical Data",
            "instrument_identity_status": "VERIFIED",
            "instrument_identity": "ICE BofAML MOVE (MOVE)",
            "field_mapping_status": "VERIFIED",
            "observed_value_field": "收市",
            "observed_change_field": "升跌（%）",
            "observed_headers": ["日期", "收市", "開市", "高", "低", "成交量", "升跌（%）"],
            "observed_row_text": "2026-11-26 target session is a full US fixed-income market holiday; no MOVE close is expected.",
            "closure_evidence_url": "https://www.sifma.org/news/press-releases/sifma-fixed-income-market-close-recommendations-in-the-u-s-the-u-k-and-japan-for-thanksgiving-day-2026",
            "closure_evidence_text": "SIFMA recommends a full market close on Thursday, November 26, 2026.",
            "closure_evidence_reader_ref": "SIFMA_TEST_REF",
            "closure_evidence_line_start": 15,
            "closure_evidence_line_end": 25,
            "provenance": "CURRENT_CHATGPT_WEB_OPEN_OBSERVATION",
            "read_method": "CHATGPT_WEB_OPEN_HISTORICAL_PAGE",
            "prior_observation_reused": False,
            "finished_at_utc": "2026-11-27T00:00:00Z",
            "finished_at_tw": "2026-11-27T08:00:00+08:00",
        }
    }
    move_closed_manifest = build_manifest(move_closed_data, "2026-11-27", move_closed_observation)
    move_closed_row = next(r for r in move_closed_manifest["rows"] if r["group"] == "risk" and r["name"] == "move")
    assert move_closed_row["verification_status"] == "CLOSED"
    assert move_closed_row["market_data_status"] == "CLOSED"
    assert move_closed_row["evidence_status"] == "MARKET_CLOSED_OFFICIAL_HOLIDAY_EVIDENCE"
    assert move_closed_row["display_value_matches_saved_observation"] is False
    assert move_closed_manifest["closed_count"] == 1
    assert move_closed_manifest["market_status_counts"]["CLOSED"] == 1

    # Synthetic-only positive case: this validates the manifest contract,
    # not real source evidence and must never be used for report production.
    synthetic_observations = {}
    for group in ("global_markets", "bonds", "fx", "energy", "metals", "risk"):
        for name, item in (data.get(group) or {}).items():
            source = item.get("source") or {}
            value = source.get("history_close") or source.get("close_value") or source.get("score_value")
            change = source.get("history_change") or source.get("daily_change_percent") or source.get("band")
            if name == "fear_greed":
                value = "9.67368421052632"
            from build_market_source_verification_manifest import IDENTITY_ALIASES, _identity_matches
            assert _identity_matches("fx", "歐元／美元", "EUR USD")
            assert _identity_matches("global_markets", "澳洲 S&P/ASX 200", "S&P/ASX200")
            identity = IDENTITY_ALIASES.get(name, [name])[0]
            is_cnn = group == "risk" and name == "fear_greed"
            if is_cnn:
                value = source.get("source_score_value") or source.get("score_value")
                change = source.get("source_band") or source.get("band")
                cnn_url = (source.get("approved_primary_urls") or [source.get("url")])[0]
            synthetic_observations[(group, name)] = {
                "status": "VERIFIED", "http_status": 200, "source_page_fetched": True,
                "read_status": "PAGE_CONTENT_READ_SUCCESS",
                "source_url": cnn_url if is_cnn else source.get("url"), "target_date": source.get("data_date"),
                "observed_date": source.get("data_date"), "instrument_identity_status": "VERIFIED",
                "field_mapping_status": "VERIFIED", "display_value_match": True,
                "display_change_match": True, "observed_value": value, "observed_change": change,
                "instrument_identity": identity,
                "observed_value_field": "Current Score" if is_cnn else "Price",
                "observed_change_field": "Current Band" if is_cnn else "Change %",
                "observed_headers": ["Current Score", "Current Band"] if is_cnn else ["Price", "Change %"],
                "observed_row_text": f'{source.get("data_date")} | {value} | {change}',
                "page_title": "CNN Business Fear & Greed Index" if is_cnn else "Synthetic historical data page",
                "web_reader_ref": "CNN_TEST_REF" if is_cnn else "SYNTHETIC_TEST_REF",
                "web_line_start": 1, "web_line_end": 5,
                "source_timestamp_utc": f'{source.get("data_date")}T11:00:00Z' if is_cnn else None,
                "source_role": "PRIMARY" if is_cnn else source.get("source_role", "PRIMARY"),
                "finished_at_utc": "2026-11-23T11:00:00Z", "finished_at_tw": "2026-11-23T19:00:00+08:00",
                "read_method": "CNN_OFFICIAL_CURRENT_DASHBOARD" if is_cnn else "SYNTHETIC_TEST_ONLY",
                "provenance": "CURRENT_CNN_OFFICIAL_DASHBOARD_OBSERVATION" if is_cnn else "SYNTHETIC_TEST_ONLY",
            }
    for name, source_display in (data.get("sectors") or {}).items():
        source = (data.get("sector_sources") or {}).get(name) or {}
        synthetic_observations[("sectors", name)] = {
            "status": "VERIFIED", "http_status": 200, "source_page_fetched": True,
            "read_status": "PAGE_CONTENT_READ_SUCCESS", "source_url": source.get("url"),
            "target_date": source.get("data_date"), "observed_date": source.get("data_date"),
            "instrument_identity_status": "VERIFIED", "field_mapping_status": "VERIFIED",
            "display_value_match": True, "display_change_match": True,
            "observed_value": source.get("history_close"), "observed_change": source.get("history_change"),
            "instrument_identity": name, "observed_value_field": "Price", "observed_change_field": "Change %",
            "finished_at_utc": "2026-11-23T11:00:00Z", "finished_at_tw": "2026-11-23T19:00:00+08:00",
            "read_method": "SYNTHETIC_TEST_ONLY", "provenance": "SYNTHETIC_TEST_ONLY",
        }
    # A shortened session is still a trading session: never infer CLOSED from the adjacent holiday.
    early_close_data = copy.deepcopy(data)
    early_close_data["report_date"] = "2026-11-30"
    early_close_data["trading_date"] = "2026-11-27"
    for group in ("global_markets", "bonds", "fx", "energy", "metals", "risk"):
        for item in (early_close_data.get(group) or {}).values():
            (item.get("source") or {})["data_date"] = "2026-11-27"
    for source in (early_close_data.get("sector_sources") or {}).values():
        source["data_date"] = "2026-11-27"
    early_close_observations = copy.deepcopy(synthetic_observations)
    for observation in early_close_observations.values():
        observation["target_date"] = "2026-11-27"
        observation["observed_date"] = "2026-11-27"
    early_close_manifest = build_manifest(early_close_data, "2026-11-30", early_close_observations)
    early_close_move = next(r for r in early_close_manifest["rows"] if r["group"] == "risk" and r["name"] == "move")
    assert early_close_move["verification_status"] == "VERIFIED"
    assert early_close_move["market_data_status"] == "VERIFIED"

    # Investing.com Historical Data labels the close column "Close/Price".
    # It is the same close field as Price/Close and must not demote valid Box evidence.
    close_price_observations = copy.deepcopy(synthetic_observations)
    for key, observation in close_price_observations.items():
        if key != ("risk", "fear_greed"):
            observation["observed_value_field"] = "Close/Price"
            observation["observed_headers"] = ["Date", "Close/Price", "Open", "High", "Low", "Change %"]
    close_price_manifest = build_manifest(data, "2026-11-23", close_price_observations)
    assert close_price_manifest["status"] == "PASS"
    assert close_price_manifest["verified_count"] == 44
    assert close_price_manifest["pending_count"] == 0

    # One closed exchange plus 43 verified quotes is fully accounted and PASS.
    partial_data = copy.deepcopy(closed_data)
    partial_data["global_markets"]["日經225"]["display"] = "-"
    partial_data["global_markets"]["日經225"]["change_display"] = "休市"
    partial_observations = copy.deepcopy(synthetic_observations)
    for observation in partial_observations.values():
        observation["target_date"] = "2026-11-23"
        observation["observed_date"] = "2026-11-23"
    partial_observations.pop(("global_markets", "日經225"))
    partial_observations[("global_markets", "日經225")] = copy.deepcopy(
        closed_observations[("global_markets", "日經225")]
    )
    partial = build_manifest(partial_data, "2026-11-24", partial_observations)
    assert partial["verified_count"] == 43
    assert partial["closed_count"] == 1
    assert partial["pending_count"] == 0
    assert partial["status"] == "PASS"
    assert partial["displayed_values_independently_reconciled"] is True

    positive = build_manifest(data, "2026-11-23", synthetic_observations)
    if positive["status"] != "PASS":
        pending_rows = [
            {key: row.get(key) for key in ("group", "name", "verification_status", "source_page_fetched", "display_value_reconciled", "observation_provenance", "raw_response_sha256", "observed_at_tw")}
            for row in positive["rows"] if row.get("verification_status") not in ("VERIFIED", "BACKUP_VERIFIED")
        ]
        raise AssertionError("synthetic positive manifest did not pass: " + json.dumps(pending_rows, ensure_ascii=False))
    assert positive["verified_count"] == 44 and positive["pending_count"] == 0
    assert positive["prior_observation_reused_count"] == 0
    assert positive["source_pages_fetched"] is True
    assert positive["displayed_values_independently_reconciled"] is True
    cnn_manifest_rows = [r for r in positive["rows"] if r.get("group") == "risk" and r.get("name") == "fear_greed"]
    non_cnn_manifest_rows = [r for r in positive["rows"] if not (r.get("group") == "risk" and r.get("name") == "fear_greed")]
    assert all(r["observation_provenance"] == "SYNTHETIC_TEST_ONLY" for r in non_cnn_manifest_rows)
    assert len(cnn_manifest_rows) == 1 and cnn_manifest_rows[0]["observation_provenance"] == "CURRENT_CNN_OFFICIAL_DASHBOARD_OBSERVATION"
    assert all(len(r["observation_record_sha256"]) == 64 for r in positive["rows"])
    print("PASS: 44 unique rows; all fixture-carried observations remain pending and cannot pass Stage 2")
    print("PASS: no false claim of current-run source-page fetching or independent numeric reconciliation")
    # Realistic CNN official API row while the fixture URL remains the FGScore backup page.
    cnn_data = copy.deepcopy(data)
    cnn_source = cnn_data["risk"]["fear_greed"]["source"]
    cnn_source["source_role"] = "BACKUP_1"
    cnn_source["source_score_value"] = "16.9658627087199"
    cnn_source["backup_source_score_value"] = "17"
    cnn_source["score_value"] = "17"
    cnn_source["band"] = "Extreme Fear"
    cnn_source["daily_change_percent"] = "Extreme Fear"
    cnn_source["cross_check"] = {
        "name": "CNN Business official Fear & Greed previous_close API",
        "url": "https://production.dataviz.cnn.io/index/fearandgreed/graphdata",
        "role": "PRIMARY",
    }
    cnn_observations = copy.deepcopy(synthetic_observations)
    cnn_fg = cnn_observations[("risk", "fear_greed")]
    cnn_fg.update({
        "status": "VERIFIED",
        "http_status": 200,
        "source_page_fetched": True,
        "read_status": "API_RESPONSE_READ_SUCCESS",
        "read_method": "CNN_OFFICIAL_PREVIOUS_CLOSE",
        "provenance": "CURRENT_CNN_OFFICIAL_API_OBSERVATION",
        "observed_value": "16.9658627087199",
        "observed_change": "extreme fear",
        "observed_value_field": "fear_and_greed.previous_close",
        "observed_change_field": "derived_from_fear_and_greed.previous_close_using_cnn_bands",
        "instrument_identity": "CNN Fear & Greed Index",
        "data_endpoint_url": "https://production.dataviz.cnn.io/index/fearandgreed/graphdata",
        "previous_close_target_date": cnn_source.get("data_date"),
        "source_timestamp_utc": "2026-11-23T11:00:00+00:00",
        "raw_response_sha256": "c" * 64,
        "target_date": cnn_source.get("data_date"),
        "observed_date": cnn_source.get("data_date"),
        "finished_at_utc": "2026-11-23T11:00:01Z",
        "finished_at_tw": "2026-11-23T19:00:01+08:00",
    })
    cnn_manifest = build_manifest(cnn_data, "2026-11-23", cnn_observations)
    cnn_row = next(r for r in cnn_manifest["rows"] if r["group"] == "risk" and r["name"] == "fear_greed")
    assert cnn_row["verification_status"] == "BACKUP_VERIFIED"
    assert cnn_row["evidence_method"] == "CNN_OFFICIAL_PREVIOUS_CLOSE"
    assert cnn_row["cross_check_name"] == "CNN Business official Fear & Greed previous_close API"
    assert cnn_row["cross_check_role"] == "PRIMARY"
    assert cnn_row["browser_observation_record"]["expected_source_raw_value"] == "16.9658627087199"

    # FGScore backup-page fallback must compare against its own rounded integer, not CNN raw precision.
    backup_observations = copy.deepcopy(cnn_observations)
    backup_fg = backup_observations[("risk", "fear_greed")]
    backup_fg.update({
        "read_status": "PAGE_CONTENT_READ_SUCCESS",
        "read_method": "CHATGPT_WEB_OPEN_HISTORICAL_PAGE",
        "provenance": "CURRENT_CHATGPT_WEB_OPEN_OBSERVATION",
        "observed_value": "17",
        "observed_change": "Extreme Fear",
        "observed_value_field": "Score",
        "observed_change_field": "Band",
        "data_endpoint_url": None,
        "previous_close_target_date": None,
        "source_timestamp_utc": None,
        "raw_response_sha256": None,
        "source_role": "BACKUP_1",
        "evidence_source_url": cnn_source["url"],
    })
    backup_manifest = build_manifest(cnn_data, "2026-11-23", backup_observations)
    backup_row = next(r for r in backup_manifest["rows"] if r["group"] == "risk" and r["name"] == "fear_greed")
    assert backup_row["verification_status"] == "BACKUP_VERIFIED"
    assert "核准備援來源" in backup_row["notes"]
    assert backup_row["evidence_source_role"] == "BACKUP_1"
    assert backup_row["browser_observation_record"]["expected_source_raw_value"] == "17"

    print("PASS: synthetic test-only current-run observation bundle exercises the positive manifest path")
    from test_stage2_field_provenance import main as test_stage2_field_provenance
    test_stage2_field_provenance()

if __name__=="__main__": main()
