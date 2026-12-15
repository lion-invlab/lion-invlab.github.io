#!/usr/bin/env python3
from __future__ import annotations
import csv, json, sys
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "tac-chart1" / "chart1_quarterly.json"
SERIES = {
    "gdp": "A191RO1Q156NBEA",
    "cpi": "CPIAUCSL",
}
BASE = "https://fred.stlouisfed.org/graph/fredgraph.csv?id="

def fetch(series_id: str) -> list[dict]:
    req = Request(BASE + series_id, headers={"User-Agent": "TAC-Investment-Research/1.0 (Chart 1 data refresh)"})
    with urlopen(req, timeout=45) as response:
        raw = response.read().decode("utf-8-sig")
    rows = list(csv.DictReader(raw.splitlines()))
    if not rows or "observation_date" not in rows[0]:
        raise RuntimeError(f"FRED CSV schema invalid for {series_id}")
    value_key = next((k for k in rows[0] if k != "observation_date"), None)
    if value_key != series_id:
        raise RuntimeError(f"FRED CSV series identity mismatch: expected {series_id}, got {value_key}")
    out = []
    for row in rows:
        raw_value = (row.get(series_id) or "").strip()
        try:
            value = float(raw_value) if raw_value not in ("", ".") else None
        except ValueError:
            value = None
        out.append({"date": row["observation_date"], "value": value})
    return out

def quarter(date_text: str) -> str:
    d = date.fromisoformat(date_text)
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"

def main() -> None:
    gdp = fetch(SERIES["gdp"])
    cpi = fetch(SERIES["cpi"])
    cpi_by_date = {x["date"]: x["value"] for x in cpi}
    monthly = defaultdict(list)
    for item in cpi:
        if item["value"] is None:
            continue
        d = date.fromisoformat(item["date"])
        previous_year = date(d.year - 1, d.month, 1).isoformat()
        previous = cpi_by_date.get(previous_year)
        if previous is None or previous == 0:
            continue
        monthly[quarter(item["date"])].append((item["value"] / previous - 1) * 100)

    observations = []
    for item in gdp:
        if item["value"] is None:
            continue
        q = quarter(item["date"])
        values = monthly.get(q, [])
        # Use only complete quarters with all three monthly CPI YoY observations.
        if len(values) != 3:
            continue
        d = date.fromisoformat(item["date"])
        observations.append({
            "quarter": q,
            "date": item["date"],
            "year": d.year,
            "gdp": round(item["value"], 6),
            "cpi": round(sum(values) / 3, 6),
        })
    observations.sort(key=lambda x: x["date"])
    if len(observations) < 100:
        raise RuntimeError(f"Insufficient matched quarterly observations: {len(observations)}")
    payload = {
        "schema_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "series": SERIES,
        "sources": {
            "gdp": "https://fred.stlouisfed.org/series/A191RO1Q156NBEA",
            "cpi": "https://fred.stlouisfed.org/series/CPIAUCSL",
        },
        "method": "Quarterly real GDP year-over-year growth paired with the arithmetic mean of three monthly CPI index year-over-year rates in the same quarter. Only complete CPI quarters are retained.",
        "observations": observations,
        "latest_quarter": observations[-1]["quarter"],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Wrote {OUT}: {len(observations)} quarterly observations, latest {observations[-1]['quarter']}")
    print(f"Latest GDP YoY={observations[-1]['gdp']:.2f}%; CPI YoY quarterly mean={observations[-1]['cpi']:.2f}%")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
