#!/usr/bin/env python3
"""One-Run, fail-closed correction of a Stage 4 snapshot binding after JSON numeric-type drift."""
from __future__ import annotations
import argparse, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN_ID = "TAC-2026-12-04-47199111972"
EXPECTED_PRE_REPAIR = "ffc95c59786d8369e8d9697279d6a12f17c880dc43d2d1a99a71f2b0c034f054"
EXPECTED_FROZEN = "82b35a9799dd4dae58ea6e2b9e7f4ea0c3a16c37259a529eb1e0344abfd8253c"
EXPECTED_EDITORIAL_SHA256 = "2da94284d592a31ae30a051075d34ca8a71227c8"  # Git blob SHA-1, independently checked below via raw SHA-256 binding
FIELD = ("risk", "fear_greed", "source", "close_value")

sys.path.insert(0, str(ROOT / "production/runner"))
from run_stage4 import market_snapshot_digest
from stage_wr_loader import load_stage_wr
from run_state import validate_state
from accept_stage_submission import write_state_atomic

def raw_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise SystemExit(f"Missing or unsafe file: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise SystemExit(f"Expected JSON object: {path}")
    return value

def write(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    args = ap.parse_args()
    if args.run_id != RUN_ID:
        raise SystemExit("This reconciliation is authorized only for the named 2026-12-04 Run.")
    run = ROOT / "production/runs" / RUN_ID
    if run.is_symlink() or run.resolve().parent != (ROOT / "production/runs").resolve():
        raise SystemExit("Run directory must be a direct non-symlink child of production/runs.")

    context = read(run / "run-context.json")
    state_path = run / "run-state.json"
    state = read(state_path)
    validate_state(state, expected_run_id=RUN_ID)
    if context.get("run_id") != RUN_ID or context.get("report_date") != "2026-12-04" or context.get("trading_date") != "2026-12-03":
        raise SystemExit("Run context identity mismatch.")
    if state["stages"]["STAGE_1"]["status"] != "PASS" or state["stages"]["STAGE_2"]["status"] != "PARTIAL" or state["stages"]["STAGE_3"]["status"] != "PASS":
        raise SystemExit("Stage 1/2/3 statuses changed; refusing reconciliation.")
    if state["stages"]["STAGE_4"]["status"] != "PASS" or state["stages"]["STAGE_5"]["status"] != "READY" or state["stages"]["STAGE_6"]["status"] != "NOT_STARTED":
        raise SystemExit("Downstream state changed; this one-off reconciliation is no longer applicable.")

    wr = load_stage_wr("STAGE_4", context)
    if wr.get("status") != "PASS" or wr.get("wr_loaded") is not True:
        raise SystemExit("Stage 4 WR preflight failed.")

    request = read(run / "stage4-evidence-reconciliation-request.json")
    if request != {
        "run_id": RUN_ID,
        "reason": "Restore a JSON numeric type changed during Stage 4 editorial persistence; no market value or editorial content changes.",
        "expected_pre_repair_snapshot_sha256": EXPECTED_PRE_REPAIR,
        "expected_frozen_snapshot_sha256": EXPECTED_FROZEN,
        "field": "risk.fear_greed.source.close_value",
        "from_json_type": "integer",
        "from_value": 47,
        "to_json_type": "number",
        "to_value": 47.0
    }:
        raise SystemExit("Reconciliation request does not match the pre-authorized exact correction.")

    fixture = run / "report-data.json"
    analysis_path = run / "analysis-data.json"
    receipt_path = run / "stage4-analysis-receipt.json"
    editorial_path = run / "stage4-editorial-content.json"
    summary = read(run / "stage2-run-summary.json")
    stage2 = read(run / "stage2-market-snapshot-receipt.json")
    receipt = read(receipt_path)
    editorial = read(editorial_path)
    analysis = read(analysis_path)
    data = read(fixture)

    if summary.get("status") != "PARTIAL" or summary.get("market_snapshot_sha256") != EXPECTED_FROZEN:
        raise SystemExit("Stage 2 frozen summary mismatch.")
    if stage2.get("status") != "PARTIAL" or stage2.get("run_id") != RUN_ID:
        raise SystemExit("Stage 2 handoff must remain PARTIAL for this exact Run.")
    if editorial.get("run_id") != RUN_ID or editorial.get("market_snapshot_sha256") != EXPECTED_FROZEN:
        raise SystemExit("Current editorial artifact is not bound to the frozen Stage 2 snapshot.")
    if raw_sha(editorial_path) != receipt.get("editorial_input", {}).get("sha256"):
        raise SystemExit("Current Stage 4 editorial artifact SHA differs from accepted receipt.")
    bundle_sha = raw_sha(run / "stage4-research-bundle.json")
    if editorial.get("research_bundle_sha256") != bundle_sha or receipt.get("research_bundle_sha256") != bundle_sha:
        raise SystemExit("Research bundle binding mismatch.")
    if receipt.get("status") != "PASS" or receipt.get("run_id") != RUN_ID or receipt.get("market_snapshot_sha256_before") != EXPECTED_PRE_REPAIR or receipt.get("market_snapshot_sha256_after") != EXPECTED_PRE_REPAIR:
        raise SystemExit("Stage 4 receipt is not the expected pre-repair receipt.")
    if analysis.get("market_snapshot_sha256") != EXPECTED_PRE_REPAIR:
        raise SystemExit("Analysis artifact does not match the expected pre-repair snapshot binding.")

    obj = data
    for key in FIELD[:-1]:
        if not isinstance(obj.get(key), dict):
            raise SystemExit("Expected target path is missing.")
        obj = obj[key]
    old = obj.get(FIELD[-1])
    if type(old) is not int or old != 47:
        raise SystemExit("Target value is not exactly integer 47; refusing broad mutation.")
    before_digest = market_snapshot_digest(data)
    if before_digest != EXPECTED_PRE_REPAIR:
        raise SystemExit(f"Unexpected pre-repair snapshot digest: {before_digest}")

    # This is the only market-data mutation: restore float representation 47.0.
    obj[FIELD[-1]] = 47.0
    after_digest = market_snapshot_digest(data)
    if after_digest != EXPECTED_FROZEN:
        raise SystemExit(f"Restored snapshot does not equal the frozen Stage 2 digest: {after_digest}")
    write(fixture, data)

    analysis["market_snapshot_sha256"] = EXPECTED_FROZEN
    write(analysis_path, analysis)

    receipt["market_snapshot_sha256_before"] = EXPECTED_FROZEN
    receipt["market_snapshot_sha256_after"] = EXPECTED_FROZEN
    receipt["market_snapshot_unchanged"] = True
    receipt["editorial_run_binding"]["market_snapshot_sha256"] = EXPECTED_FROZEN
    receipt["outputs"]["report-data.json"] = raw_sha(fixture)
    receipt["outputs"]["analysis-data.json"] = raw_sha(analysis_path)
    receipt["evidence_reconciliation"] = {
        "status": "PASS",
        "receipt_path": f"production/runs/{RUN_ID}/stage4-evidence-reconciliation-receipt.json",
        "restored_field": "risk.fear_greed.source.close_value",
        "before_value": 47,
        "after_value": 47.0,
        "frozen_market_snapshot_sha256": EXPECTED_FROZEN
    }
    write(receipt_path, receipt)

    audit = {
        "schema_version": "1.0",
        "status": "PASS",
        "operation": "STAGE4_EVIDENCE_BINDING_RECONCILIATION",
        "run_id": RUN_ID,
        "report_date": "2026-12-04",
        "trading_date": "2026-12-03",
        "executed_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "authorization_scope": "ONE_RUN_ONLY; NO_STAGE1_2_3_RERUN; NO_STAGE4_AMENDMENT; NO_SCHEDULE_OR_HOMEPAGE_CHANGE",
        "stage2_status_preserved": "PARTIAL",
        "stage4_status_preserved": "PASS",
        "changed_market_field_only": "risk.fear_greed.source.close_value",
        "value_before": 47,
        "value_after": 47.0,
        "snapshot_sha256_before": before_digest,
        "snapshot_sha256_after": after_digest,
        "stage2_frozen_snapshot_sha256": EXPECTED_FROZEN,
        "editorial_input_sha256": raw_sha(editorial_path),
        "research_bundle_sha256": bundle_sha,
        "report_data_sha256_after": raw_sha(fixture),
        "analysis_data_sha256_after": raw_sha(analysis_path),
        "stage4_analysis_receipt_sha256_after": raw_sha(receipt_path),
        "state_version_before": state["state_version"]
    }
    audit_path = run / "stage4-evidence-reconciliation-receipt.json"
    if audit_path.exists():
        raise SystemExit("Reconciliation audit already exists; refusing a second mutation.")
    write(audit_path, audit)

    # Keep Stage 4 PASS; update only its receipt binding in the authoritative state.
    state["state_version"] += 1
    state["updated_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    state["stages"]["STAGE_4"]["output_sha256"] = raw_sha(receipt_path)
    validate_state(state, expected_run_id=RUN_ID)
    write_state_atomic(state_path, state)

    audit["state_version_after"] = state["state_version"]
    audit["run_state_sha256_after"] = raw_sha(state_path)
    write(audit_path, audit)
    print(json.dumps({
        "status": "PASS",
        "run_id": RUN_ID,
        "stage2_status": state["stages"]["STAGE_2"]["status"],
        "stage4_status": state["stages"]["STAGE_4"]["status"],
        "stage5_status": state["stages"]["STAGE_5"]["status"],
        "snapshot_sha256": after_digest,
        "audit_receipt": str(audit_path.relative_to(ROOT))
    }, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
