#!/usr/bin/env python3
"""TAC Main production watchdog decision logic (2026-12-16 repair).

Pure decision function over the authoritative run-state ledger. The workflow
(.github/workflows/tac-watchdog.yml) runs this every 10 minutes during the
Taiwan production morning and executes the returned action:

- dispatch_new:      no Run exists yet for today's report date.
- dispatch_recover:  a worker artifact exists (or a stage FAILED/DEFERRED)
                     but the production workflow is not progressing it.
- dispatch_continue: Stage 4 PASS but Stage 5/6 not delivered.
- alert:             waiting on the ChatGPT worker (GitHub cannot wake it);
                     surfaced loudly instead of silently pretending to run.
- none:              delivered, or outside the production window.

The watchdog never creates a second Run for a date that already has an
unfinished one, and every action is idempotent.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")
WINDOW_START = time(5, 20)
WINDOW_END = time(7, 40)
WORKER_ALERT_AFTER = time(6, 45)
DELIVERY_DEADLINE = time(6, 45)


def expected_report_date(today: date) -> date | None:
    if today.weekday() == 5:  # Saturday -> Monday report
        return today + timedelta(days=2)
    if today.weekday() in (1, 2, 3, 4):
        return today
    return None


def find_active_run(repo_root: Path, report_date: date) -> tuple[Path, dict] | None:
    runs_root = repo_root / "production" / "runs"
    if not runs_root.is_dir():
        return None
    prefix = f"TAC-{report_date.isoformat()}-"
    candidates = []
    for run_dir in sorted(runs_root.iterdir()):
        if not run_dir.name.startswith(prefix) or not run_dir.is_dir():
            continue
        state_path = run_dir / "run-state.json"
        context_path = run_dir / "run-context.json"
        if not state_path.is_file() or not context_path.is_file():
            continue
        state = json.loads(state_path.read_text(encoding="utf-8"))
        context = json.loads(context_path.read_text(encoding="utf-8"))
        if state.get("run_id") != run_dir.name or context.get("run_id") != run_dir.name:
            continue
        candidates.append((run_dir, state, context))
    if not candidates:
        return None
    superseded = {c.get("supersedes_run_id") for _, _, c in candidates if c.get("supersedes_run_id")}
    active = [(d, s) for d, s, _ in candidates if d.name not in superseded]
    if len(active) != 1:
        raise ValueError(f"expected at most one active Run for {report_date}, found {len(active)}")
    return active[0]


def decide(repo_root: Path, now_taipei: datetime) -> dict:
    report_date = expected_report_date(now_taipei.date())
    base = {"action": "none", "report_date": report_date.isoformat() if report_date else "",
            "run_id": "", "reason": ""}
    if report_date is None:
        return {**base, "reason": "not a Taiwan production day"}
    if not (WINDOW_START <= now_taipei.time() <= WINDOW_END):
        return {**base, "reason": "outside watchdog window"}
    found = find_active_run(repo_root, report_date)
    if found is None:
        if now_taipei.time() >= DELIVERY_DEADLINE:
            return {**base, "action": "alert",
                    "reason": "DELIVERY_DEADLINE_EXCEEDED: no Run exists for today's report date; refusing to start a late empty Run"}
        return {**base, "action": "dispatch_new",
                "reason": "no Run exists for today's report date after the Stage 1 backup time"}
    run_dir, state = found
    base["run_id"] = run_dir.name
    stages = {k: v["status"] for k, v in state["stages"].items()}
    if stages["STAGE_6"] in ("PASS", "DELIVERED_WITH_NOTES"):
        return {**base, "reason": "already delivered"}
    failed_stages = [name for name, status in stages.items() if status == "FAILED"]
    if failed_stages:
        deadline_fallback = (
            now_taipei.time() >= DELIVERY_DEADLINE
            and failed_stages == ["STAGE_4"]
            and stages["STAGE_2"] in ("PASS", "DELIVERED_WITH_NOTES")
            and stages["STAGE_3"] == "PASS"
            and not (run_dir / "stage4-editorial-content.json").is_file()
        )
        if not deadline_fallback:
            return {**base, "action": "alert",
                    "reason": f"FAILED persisted in run-state; watchdog detected terminal failure: {stages}"}
    if now_taipei.time() >= DELIVERY_DEADLINE:
        missing = [f"{name}={status}" for name, status in stages.items()
                   if status not in ("PASS", "DELIVERED_WITH_NOTES")]
        stage4_content_exists = (run_dir / "stage4-editorial-content.json").is_file()
        if stages["STAGE_4"] == "PASS":
            return {**base, "action": "dispatch_continue",
                    "reason": f"06:45 delivery deadline reached; deliver current Run data and disclose unresolved items: {missing}"}
        if stage4_content_exists:
            return {**base, "action": "dispatch_recover",
                    "reason": f"06:45 delivery deadline reached; recover existing Stage 4 content and disclose unresolved items: {missing}"}
        if stages["STAGE_2"] in ("PASS", "DELIVERED_WITH_NOTES") and stages["STAGE_3"] == "PASS":
            return {**base, "action": "dispatch_continue",
                    "reason": f"06:45 deadline: Stage 4 absent; create explicit absence receipt and deliver market/calendar-only review with notes: {missing}"}
        return {**base, "action": "deadline_fail",
                "reason": f"DELIVERY_DEADLINE_EXCEEDED: Stage 2 market data or Stage 3 calendar is missing; cannot deliver market/calendar-only review: {missing}"}
    observation = (run_dir / "market-history-web-observations.json").is_file()
    editorial = (run_dir / "stage4-editorial-content.json").is_file()
    if stages["STAGE_4"] == "PASS":
        return {**base, "action": "dispatch_continue",
                "reason": "Stage 4 PASS but Stage 5/6 not delivered"}
    if editorial and stages["STAGE_3"] == "PASS":
        return {**base, "action": "dispatch_recover",
                "reason": "editorial artifact present but Stage 4 not PASS"}
    if observation and stages["STAGE_2"] not in ("PASS", "DELIVERED_WITH_NOTES"):
        return {**base, "action": "dispatch_recover",
                "reason": f"Observation present but Stage 2 is {stages['STAGE_2']}"}
    if stages["STAGE_2"] in ("PASS", "DELIVERED_WITH_NOTES") and stages["STAGE_3"] != "PASS":
        return {**base, "action": "dispatch_recover",
                "reason": "Stage 2 frozen but Stage 3 not PASS"}

    if now_taipei.time() >= WORKER_ALERT_AFTER:
        waiting = "Stage 4 editorial" if stages["STAGE_3"] == "PASS" else "Stage 2 Observation"
        return {**base, "action": "alert",
                "reason": f"waiting on ChatGPT worker for {waiting}; stages={stages}"}
    return {**base, "reason": f"in progress: {stages}"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--now-taipei", default=None,
                        help="ISO timestamp for deterministic tests only.")
    args = parser.parse_args()
    if args.now_taipei:
        now = datetime.fromisoformat(args.now_taipei)
        if now.tzinfo is None:
            now = now.replace(tzinfo=TAIPEI)
        now = now.astimezone(TAIPEI)
    else:
        now = datetime.now(TAIPEI)
    result = decide(Path(args.repo_root), now)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as stream:
            for key in ("action", "report_date", "run_id", "reason"):
                stream.write(f"{key}={result[key]}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
