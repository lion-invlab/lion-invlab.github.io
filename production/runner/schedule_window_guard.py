#!/usr/bin/env python3
"""Fail closed when GitHub delivers a TAC schedule event before its Taiwan window."""
from __future__ import annotations

import argparse
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")
NEW_YORK = ZoneInfo("America/New_York")
MAX_SCHEDULE_LATENESS = timedelta(minutes=20)


def evaluate_schedule_window(actual_cron: str, now_utc: datetime) -> dict:
    """Validate cron/DST, Taiwan production day, and actual local start window."""
    if now_utc.tzinfo is None or now_utc.utcoffset() is None:
        raise ValueError("now_utc must be timezone-aware")

    now_utc = now_utc.astimezone(timezone.utc)
    new_york_now = now_utc.astimezone(NEW_YORK)
    taipei_now = now_utc.astimezone(TAIPEI)
    is_us_dst = bool(new_york_now.dst() and new_york_now.dst().total_seconds())
    expected_cron = "45 19 * * 1-5" if is_us_dst else "45 20 * * 1-5"
    target_clock = time(3, 45) if is_us_dst else time(4, 45)
    target = datetime.combine(taipei_now.date(), target_clock, tzinfo=TAIPEI)
    lateness = taipei_now - target

    if actual_cron != expected_cron:
        reason = "CRON_MISMATCH"
    elif taipei_now.weekday() not in (1, 2, 3, 4, 5):
        reason = "OUTSIDE_TAIWAN_PRODUCTION_DAYS"
    elif lateness < timedelta(0):
        reason = "EARLY_TRIGGER"
    elif lateness > MAX_SCHEDULE_LATENESS:
        reason = "STALE_TRIGGER"
    else:
        reason = "IN_WINDOW"

    return {
        "should_run": reason == "IN_WINDOW",
        "reason": reason,
        "actual_cron": actual_cron,
        "expected_cron": expected_cron,
        "taipei_now": taipei_now.isoformat(),
        "new_york_now": new_york_now.isoformat(),
        "target_taipei": target.isoformat(),
        "lateness_seconds": int(lateness.total_seconds()),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cron", default="")
    args = parser.parse_args()
    result = evaluate_schedule_window(args.cron, datetime.now(timezone.utc))
    for key, value in result.items():
        if key == "should_run":
            value = "true" if value else "false"
        print(f"{key}={value}")


if __name__ == "__main__":
    main()
