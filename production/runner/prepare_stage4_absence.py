#!/usr/bin/env python3
"""Create the audited Stage 4 absence receipt at the 06:45 Taipei deadline."""
from __future__ import annotations
import argparse, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(Path(__file__).resolve().parent))
from run_state import transition_state, validate_state
from accept_stage_submission import write_state_atomic

DEADLINE_CODE="DELIVERY_DEADLINE_EXCEEDED_STAGE4_ABSENT"

def _sha(path:Path)->str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def prepare_stage4_absence(run_dir:Path, *, now:str|None=None)->dict:
    run_dir=Path(run_dir)
    state_path=run_dir/"run-state.json"
    context_path=run_dir/"run-context.json"
    if not state_path.is_file() or not context_path.is_file():
        raise ValueError("Stage 4 absence requires the exact Run context and authoritative run-state")
    context=json.loads(context_path.read_text(encoding="utf-8"))
    state=json.loads(state_path.read_text(encoding="utf-8"))
    validate_state(state,expected_run_id=context["run_id"])
    timestamp=now or datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
    parsed=datetime.fromisoformat(timestamp.replace("Z","+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Stage 4 absence timestamp must include an explicit timezone")
    taipei=parsed.astimezone(ZoneInfo("Asia/Taipei"))
    if (taipei.hour,taipei.minute)<(6,45):
        raise ValueError("Stage 4 absence cannot be declared before 06:45 Asia/Taipei")
    if (run_dir/"stage4-editorial-content.json").exists():
        raise ValueError("Stage 4 editorial content exists; absence fallback is forbidden")
    if state["stages"]["STAGE_2"]["status"] not in {"PASS","DELIVERED_WITH_NOTES"}:
        raise ValueError("Stage 4 absence fallback requires completed Stage 2 market data")
    if state["stages"]["STAGE_3"]["status"]!="PASS":
        raise ValueError("Stage 4 absence fallback requires completed Stage 3 calendar")
    stage4=state["stages"]["STAGE_4"]
    if stage4["status"]=="SKIPPED":
        receipt_path=run_dir/"stage4-absence-receipt.json"
        if not receipt_path.is_file():
            raise ValueError("Stage 4 is SKIPPED without its absence receipt")
        return json.loads(receipt_path.read_text(encoding="utf-8"))
    if stage4["status"]=="FAILED":
        state=transition_state(state,stage="STAGE_4",expected_version=state["state_version"],
            expected_status="FAILED",new_status="READY",recovery=True,
            now=timestamp,reason="Recover Stage 4 only to record the 06:45 absence terminal event.")
        stage4=state["stages"]["STAGE_4"]
    if stage4["status"] not in {"READY","DEFERRED"}:
        raise ValueError(f"Stage 4 absence cannot supersede active or completed state: {stage4['status']}")
    prior_history=list(stage4.get("attempt_history") or [])
    prior_errors=[{"error_code":x.get("error_code"),"reason":x.get("reason")}
                  for x in prior_history if x.get("error_code") or x.get("reason")]
    stage3_receipt=run_dir/"stage3-calendar-receipt.json"
    if not stage3_receipt.is_file():
        raise ValueError("Stage 4 absence fallback is missing the same-Run Stage 3 calendar receipt")
    receipt_path=run_dir/"stage4-absence-receipt.json"
    if receipt_path.exists():
        # Recover safely if the immutable receipt was written but the following
        # run-state atomic write was interrupted. Never rewrite the receipt.
        receipt=json.loads(receipt_path.read_text(encoding="utf-8"))
        expected_identity={
            "status":"SKIPPED_DEADLINE","run_id":context["run_id"],
            "report_date":context["report_date"],"trading_date":context["trading_date"],
            "deadline":"06:45 Asia/Taipei","error_code":DEADLINE_CODE,
            "market_data_source":"Same-Run Stage 2 frozen market snapshot",
            "calendar_source":"Same-Run Stage 3 calendar receipt",
        }
        mismatches=[key for key,value in expected_identity.items() if receipt.get(key)!=value]
        if mismatches or not str(receipt.get("absence_reason") or "").strip():
            raise ValueError("Existing Stage 4 absence receipt is not valid for this exact Run: "+", ".join(mismatches))
    else:
        absence_reason="Stage 4 editorial handoff was not submitted by the 06:45 Asia/Taipei deadline."
        latest_error=next((item for item in reversed(prior_errors) if item.get("error_code")),None)
        if latest_error:
            absence_reason += f" 前次錯誤 {latest_error.get('error_code')}：{latest_error.get('reason') or '未提供原因'}"
        receipt={
            "schema_version":"1.0","status":"SKIPPED_DEADLINE",
            "run_id":context["run_id"],"report_date":context["report_date"],
            "trading_date":context["trading_date"],"deadline":"06:45 Asia/Taipei",
            "declared_at_taipei":taipei.isoformat(),
            "error_code":DEADLINE_CODE,
            "absence_reason":absence_reason,
            "prior_stage4_errors":prior_errors,
            "market_data_source":"Same-Run Stage 2 frozen market snapshot",
            "calendar_source":"Same-Run Stage 3 calendar receipt",
            "editorial_content":"ABSENT; no previous report, prior-day copy, or synthetic analysis may be used."
        }
        receipt_path.write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    receipt_sha=_sha(receipt_path)
    state=transition_state(state,stage="STAGE_4",expected_version=state["state_version"],
        expected_status=stage4["status"],new_status="SKIPPED",now=timestamp,
        input_sha256=_sha(stage3_receipt),output_sha256=receipt_sha,
        receipt_path=str(receipt_path.relative_to(ROOT)) if receipt_path.is_relative_to(ROOT) else str(receipt_path),
        error_code=DEADLINE_CODE,reason=receipt["absence_reason"])
    stage5_status=state["stages"]["STAGE_5"]["status"]
    if stage5_status=="NOT_STARTED":
        state=transition_state(state,stage="STAGE_5",expected_version=state["state_version"],
            expected_status="NOT_STARTED",new_status="READY",now=timestamp,
            reason="Stage 5 authorized to build the explicit Stage 4 absence preview from same-Run market and calendar data.")
    elif stage5_status not in {"READY","FAILED"}:
        raise ValueError(f"Stage 4 absence cannot start Stage 5 from {stage5_status}")
    elif stage5_status=="FAILED":
        state=transition_state(state,stage="STAGE_5",expected_version=state["state_version"],
            expected_status="FAILED",new_status="READY",recovery=True,now=timestamp,
            reason="Recover Stage 5 for the explicit Stage 4 absence preview.")
    validate_state(state,expected_run_id=context["run_id"])
    write_state_atomic(state_path,state)
    return receipt

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--run-dir",required=True)
    ap.add_argument("--now")
    args=ap.parse_args()
    run_dir=Path(args.run_dir)
    if not run_dir.is_absolute():
        run_dir=ROOT/run_dir
    runs=ROOT/"production/runs"
    if runs.is_symlink() or runs.resolve()!=runs.absolute() or run_dir.is_symlink() or run_dir.resolve().parent!=runs.resolve():
        raise SystemExit("Stage 4 absence Run directory must be a direct non-symlink child of production/runs")
    print(json.dumps(prepare_stage4_absence(run_dir,now=args.now),ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
