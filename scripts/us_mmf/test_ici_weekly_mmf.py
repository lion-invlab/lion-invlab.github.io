#!/usr/bin/env python3
"""QA for ICI's latest weekly U.S. money market fund asset snapshot."""
from __future__ import annotations
import csv, sys
from pathlib import Path
path = Path(sys.argv[1] if len(sys.argv) > 1 else "data/us-mmf/ici_weekly_mmf_latest.csv")
with path.open(newline="", encoding="utf-8") as f:
    rows = list(csv.DictReader(f))
required = {"report_date","previous_report_date","government_usd_billion","government_change_usd_billion","prime_usd_billion","prime_change_usd_billion","tax_exempt_usd_billion","tax_exempt_change_usd_billion","total_usd_billion","total_change_usd_billion"}
assert len(rows) == 1 and required.issubset(rows[0]), "Missing ICI snapshot or required fields"
r = rows[0]
current = {k: float(r[k]) for k in ("government_usd_billion","prime_usd_billion","tax_exempt_usd_billion","total_usd_billion")}
changes = {k: float(r[k]) for k in ("government_change_usd_billion","prime_change_usd_billion","tax_exempt_change_usd_billion","total_change_usd_billion")}
assert all(v > 0 for v in current.values()), "Non-positive ICI asset value"
assert abs(sum(current[k] for k in ("government_usd_billion","prime_usd_billion","tax_exempt_usd_billion"))-current["total_usd_billion"]) <= 0.03, "ICI categories do not reconcile to total"
assert abs(sum(changes[k] for k in ("government_change_usd_billion","prime_change_usd_billion","tax_exempt_change_usd_billion"))-changes["total_change_usd_billion"]) <= 0.03, "ICI weekly changes do not reconcile"
assert r["report_date"] > r["previous_report_date"], "ICI report dates are not increasing"
print(f"PASS: ICI week {r['report_date']} vs {r['previous_report_date']}; total USD {current['total_usd_billion']:.2f}bn; weekly change USD {changes['total_change_usd_billion']:+.2f}bn")
