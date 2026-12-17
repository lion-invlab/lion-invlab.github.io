#!/usr/bin/env python3
"""Persist a production job failure into run-state.json (2026-12-16 repair).

Previously a failed job left run-state at READY/SUBMITTED with
overall_status=RUNNING, indistinguishable from work still in progress, so
neither a watchdog nor a human could tell the pipeline had died. This script
is called from `if: failure()` workflow steps and records the failure in the
authoritative state file:

- READY/DEFERRED stage (worker artifact never arrived) -> DEFERRED with an
  error_code, so a later checkpoint submission can still be accepted.
- SUBMITTED/RUNNING stage (artifact arrived but processing failed) -> FAILED
  with an error_code; a corrected artifact can be re-accepted through the
  recovery path in accept_stage_submission.py.
- PASS/DELIVERED_WITH_NOTES stages are never rewound.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_state import transition_state, validate_state  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

# Receipt whose presence proves the stage completed its runner work.
RECEIPTS = {
    "STAGE_2": "stage2-market-snapshot-receipt.json",
    "STAGE_3": "stage3-calendar-receipt.json",
    "STAGE_4": "stage4-analysis-receipt.json",
    "STAGE_5": "stage5-render-qa-receipt.json",
    "STAGE_6": "stage6-delivery-receipt.json",
}
ORDER = ("STAGE_2", "STAGE_3", "STAGE_4", "STAGE_5", "STAGE_6")


def detect_failed_stage(run_dir: Path, state: dict) -> str | None:
    """First stage that is neither complete nor backed by its receipt."""
    for stage in ORDER:
        status = state["stages"][stage]["status"]
        if status in ("PASS", "DELIVERED_WITH_NOTES"):
            continue
        return stage
    return None


def record_failure(run_dir: Path, error_code: str, stage: str | None = None) -> dict:
    state_path = run_dir / "run-state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    validate_state(state, expected_run_id=run_dir.name)
    stage = stage or detect_failed_stage(run_dir, state)
    if stage is None:
        return {"status": "NOOP", "reason": "all stages complete", "run_id": run_dir.name}
    current = state["stages"][stage]["status"]
    if current in ("PASS", "DELIVERED_WITH_NOTES"):
        return {"status": "NOOP", "reason": f"{stage} already {current}", "run_id": run_dir.name}
    if current in ("READY", "DEFERRED", "NOT_STARTED"):
        if current == "NOT_STARTED":
            state = transition_state(
                state, stage=stage, expected_version=state["state_version"],
                expected_status="NOT_STARTED", new_status="READY")
            current = "READY"
        if current == "DEFERRED" and state["stages"][stage].get("error_code") == error_code:
            return {"status": "NOOP", "reason": f"{stage} already DEFERRED", "run_id": run_dir.name}
        if current == "DEFERRED":
            state = transition_state(
                state, stage=stage, expected_version=state["state_version"],
                expected_status="DEFERRED", new_status="READY")
            current = "READY"
        state = transition_state(
            state, stage=stage, expected_version=state["state_version"],
            expected_status="READY", new_status="DEFERRED", error_code=error_code,
            reason=f"Workflow job failed: {error_code}")
        new_status = "DEFERRED"
    elif current in ("SUBMITTED", "RUNNING"):
        state = transition_state(
            state, stage=stage, expected_version=state["state_version"],
            expected_status=current, new_status="FAILED", error_code=error_code,
            reason=f"Workflow job failed: {error_code}")
        new_status = "FAILED"
    elif current == "FAILED":
        return {"status": "NOOP", "reason": f"{stage} already FAILED", "run_id": run_dir.name}
    else:
        return {"status": "NOOP", "reason": f"{stage} is {current}", "run_id": run_dir.name}
    validate_state(state, expected_run_id=run_dir.name)
    temp = state_path.with_name(".run-state.json.failure.tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, state_path)
    return {"status": new_status, "stage": stage, "error_code": error_code,
            "run_id": run_dir.name, "overall_status": state["overall_status"],
            "state_version": state["state_version"]}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--error-code", required=True)
    parser.add_argument("--stage", choices=ORDER, default=None)
    args = parser.parse_args()
    run_dir = Path(args.run_dir)
    if not run_dir.is_absolute():
        run_dir = ROOT / run_dir
    print(json.dumps(record_failure(run_dir.resolve(), args.error_code, args.stage),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
