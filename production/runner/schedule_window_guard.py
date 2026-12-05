#!/usr/bin/env python3
"""Fail-closed gate for TAC's seasonal GitHub schedule events.

GitHub scheduled events are best-effort. Main therefore retries Stage 1 at
+5 and +10 minutes, but only the intended Taiwan production window may create
a Run. A delayed event must never roll the report date forward or create a
second authoritative Run for a report date.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")
NEW_YORK = ZoneInfo("America/New_York")
SUMMER_CRON = "45,50,55 19 * * 1-5"
WINTER_CRON = "45,50,55 20 * * 1-5"
ACCEPTANCE_MINUTES = 15
PRODUCTION_WEEKDAYS = {1, 2, 3, 4, 5}  # Tuesday through Saturday in Taiwan


def expected_report_date(production_date: date) -> date:
    """Saturday production creates the following Monday-dated report."""
    return production_date + timedelta(days=2) if production_date.weekday() == 5 else production_date


def _read_json_object(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot safely inspect Run ledger file: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Run ledger file is not a JSON object: {path}")
    return value


def find_existing_run(repo_root: Path, report_date: date) -> str | None:
    """Find same-date Runs by directory identity and fail closed on ambiguity.

    A valid state file is authoritative and blocks schedule creation even when
    run-context.json is missing. A context-only Legacy Run remains nonblocking.
    Same-date orphan directories and malformed/mismatched ledger files are
    ambiguous and therefore fail closed rather than being silently ignored.
    """
    runs_root = repo_root / "production" / "runs"
    if not runs_root.is_dir():
        raise FileNotFoundError(f"Run directory is unavailable: {runs_root}")

    prefix = f"TAC-{report_date.isoformat()}-"
    for run_dir in sorted(runs_root.iterdir()):
        if not run_dir.name.startswith(prefix):
            continue
        if not run_dir.is_dir():
            raise ValueError(f"Same-date Run entry is not a directory: {run_dir}")

        state_path = run_dir / "run-state.json"
        context_path = run_dir / "run-context.json"

        if state_path.exists():
            state = _read_json_object(state_path)
            if state.get("run_id") != run_dir.name:
                raise ValueError(f"Run state ID does not match directory: {state_path}")
            if state.get("report_date") != report_date.isoformat():
                raise ValueError(f"Run state report_date does not match directory date: {state_path}")
            return run_dir.name

        if context_path.exists():
            context = _read_json_object(context_path)
            if context.get("run_id") != run_dir.name:
                raise ValueError(f"Legacy context ID does not match directory: {context_path}")
            if context.get("report_date") != report_date.isoformat():
                raise ValueError(f"Legacy context report_date does not match directory date: {context_path}")
            # Context-only Legacy Runs are auditable but do not block a blank-first Run.
            continue

        raise ValueError(f"Same-date Run directory has no classifiable ledger: {run_dir}")

    return None


def evaluate_schedule(
    actual_cron: str,
    now_utc: datetime,
    repo_root: Path,
) -> dict:
    """Evaluate a schedule event without creating or mutating any Run."""
    if now_utc.tzinfo is None:
        raise ValueError("now_utc must be timezone-aware")

    now_utc = now_utc.astimezone(timezone.utc)
    taipei_now = now_utc.astimezone(TAIPEI)
    new_york_now = now_utc.astimezone(NEW_YORK)
    is_us_dst = bool(new_york_now.dst() and new_york_now.dst().total_seconds())
    expected_cron = SUMMER_CRON if is_us_dst else WINTER_CRON
    expected_start = time(3, 45) if is_us_dst else time(4, 45)
    report_date = expected_report_date(taipei_now.date())

    result = {
        "should_run": False,
        "actual_cron": actual_cron,
        "expected_cron": expected_cron,
        "taipei_now": taipei_now.isoformat(),
        "new_york_now": new_york_now.isoformat(),
        "expected_local_start": expected_start.strftime("%H:%M"),
        "report_date": report_date.isoformat(),
        "delay_minutes": None,
        "reason": "",
    }

    if actual_cron != expected_cron:
        result["reason"] = "WRONG_SEASONAL_CRON"
        return result
    if taipei_now.weekday() not in PRODUCTION_WEEKDAYS:
        result["reason"] = "OUTSIDE_TAIWAN_PRODUCTION_DAYS"
        return result

    scheduled_at = datetime.combine(taipei_now.date(), expected_start, TAIPEI)
    delay_seconds = (taipei_now - scheduled_at).total_seconds()
    result["delay_minutes"] = round(delay_seconds / 60, 2)

    if delay_seconds < 0 or delay_seconds >= ACCEPTANCE_MINUTES * 60:
        result["reason"] = "OUTSIDE_TAIWAN_ACCEPTANCE_WINDOW"
        return result

    try:
        existing_run = find_existing_run(Path(repo_root), report_date)
    except (OSError, ValueError) as exc:
        result["reason"] = "RUN_LEDGER_UNREADABLE"
        result["detail"] = str(exc)
        return result
    if existing_run:
        result["reason"] = "REPORT_RUN_ALREADY_EXISTS"
        result["existing_run_id"] = existing_run
        return result

    result["should_run"] = True
    result["reason"] = "VALID_SEASONAL_SCHEDULE"
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cron", required=True)
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--now-utc", help="Optional ISO timestamp for deterministic tests only.")
    args = parser.parse_args()

    now = datetime.fromisoformat(args.now_utc.replace("Z", "+00:00")) if args.now_utc else datetime.now(timezone.utc)
    result = evaluate_schedule(args.cron, now, Path(args.repo_root))
    lines = [
        f"should_run={'true' if result['should_run'] else 'false'}",
        f"actual_cron={result['actual_cron']}",
        f"expected_cron={result['expected_cron']}",
        f"taipei_now={result['taipei_now']}",
        f"expected_local_start={result['expected_local_start']}",
        f"report_date={result['report_date']}",
        f"delay_minutes={result['delay_minutes']}",
        f"reason={result['reason']}",
    ]
    if result.get("existing_run_id"):
        lines.append(f"existing_run_id={result['existing_run_id']}")
    if result.get("detail"):
        lines.append("detail=" + result["detail"].replace("\n", " "))
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as stream:
            stream.write("\n".join(lines) + "\n")
    else:
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
