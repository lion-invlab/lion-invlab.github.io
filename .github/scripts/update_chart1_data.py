#!/usr/bin/env python3
from __future__ import annotations
import csv, json, sys, tempfile, time
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "tac-chart1" / "chart1_quarterly.json"
FRED_GDP_SERIES = "A191RO1Q156NBEA"
FRED_CPI_SERIES = "CPIAUCSL"
FRED_GDP_URL = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={FRED_GDP_SERIES}"
FRED_CPI_URL = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={FRED_CPI_SERIES}"

def download(url: str, destination: Path) -> None:
    last_error = None
    print(f"Downloading official FRED CSV: {url}", flush=True)
    for attempt in range(1, 3):
        try:
            req = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; TAC-Investment-Research/1.0)", "Accept": "text/csv,*/*"})
            with urlopen(req, timeout=25) as response, destination.open("wb") as out:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
            if not destination.is_file() or destination.stat().st_size < 1000:
                raise RuntimeError(f"Downloaded source file is unexpectedly small: {url}")
            print(f"Downloaded {destination.name}: {destination.stat().st_size} bytes", flush=True)
            return
        except Exception as exc:
            last_error = exc
            if attempt == 2:
                break
            wait = 5
            print(f"Download attempt {attempt}/2 failed ({exc}); retrying in {wait}s", flush=True)
            time.sleep(wait)
    raise RuntimeError(f"Unable to download official FRED series after 2 attempts: {url}: {last_error}")

def parse_number(value):
    if value is None:
        return None
    raw = str(value).strip().replace(",", "")
    if raw in ("", ".", "—", "NA", "N/A"):
        return None
    try:
        return float(raw)
    except ValueError:
        return None

def parse_fred(path: Path, series_id: str, minimum: int) -> list[dict]:
    out = []
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames or "observation_date" not in reader.fieldnames or series_id not in reader.fieldnames:
            raise RuntimeError(f"FRED {series_id} CSV schema/identity mismatch: {reader.fieldnames}")
        for row in reader:
            value = parse_number(row.get(series_id))
            date_text = (row.get("observation_date") or "").strip()
            if value is None:
                continue
            try:
                date.fromisoformat(date_text)
            except ValueError:
                continue
            out.append({"date": date_text, "value": value})
    out.sort(key=lambda x: x["date"])
    if len(out) < minimum:
        raise RuntimeError(f"FRED {series_id} has insufficient valid observations: {len(out)}")
    return out

def quarter(date_text: str) -> str:
    d = date.fromisoformat(date_text)
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"

def main() -> None:
    with tempfile.TemporaryDirectory() as temp:
        tempdir = Path(temp)
        gdp_file = tempdir / f"{FRED_GDP_SERIES}.csv"
        cpi_file = tempdir / f"{FRED_CPI_SERIES}.csv"
        download(FRED_GDP_URL, gdp_file)
        download(FRED_CPI_URL, cpi_file)
        gdp_raw = parse_fred(gdp_file, FRED_GDP_SERIES, 100)
        cpi = parse_fred(cpi_file, FRED_CPI_SERIES, 500)

    gdp_by_quarter = {}
    for item in gdp_raw:
        q = quarter(item["date"])
        if q in gdp_by_quarter:
            raise RuntimeError(f"Duplicate FRED GDP quarterly observation: {q}")
        gdp_by_quarter[q] = item["value"]

    cpi_by_date = {x["date"]: x["value"] for x in cpi}
    monthly = defaultdict(list)
    for item in cpi:
        d = date.fromisoformat(item["date"])
        previous_year = date(d.year - 1, d.month, 1).isoformat()
        previous = cpi_by_date.get(previous_year)
        if previous is None or previous == 0:
            continue
        monthly[quarter(item["date"])].append((item["value"] / previous - 1) * 100)

    observations = []
    for q, gdp_value in sorted(gdp_by_quarter.items()):
        values = monthly.get(q, [])
        if len(values) != 3:
            continue
        year, quarter_num = q.split("-Q")
        month = (int(quarter_num) - 1) * 3 + 1
        observations.append({
            "quarter": q,
            "date": f"{year}-{month:02d}-01",
            "year": int(year),
            "gdp": round(gdp_value, 6),
            "cpi": round(sum(values) / 3, 6),
        })
    if len(observations) < 100:
        raise RuntimeError(f"Insufficient matched quarterly observations: {len(observations)}")

    payload = {
        "schema_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "series": {
            "gdp": "FRED:A191RO1Q156NBEA (BEA real GDP percent change from year ago)",
            "cpi": "FRED:CPIAUCSL (BLS CPI-U all items, seasonally adjusted)",
        },
        "sources": {
            "gdp": FRED_GDP_URL,
            "cpi": FRED_CPI_URL,
            "gdp_origin": "https://www.bea.gov/data/gdp/gross-domestic-product",
            "cpi_origin": "https://www.bls.gov/cpi/factsheets/cpi-series-ids.htm",
            "gdp_series_metadata": "https://fred.stlouisfed.org/series/A191RO1Q156NBEA",
            "cpi_series_metadata": "https://fred.stlouisfed.org/series/CPIAUCSL",
        },
        "method": "Quarterly real GDP percent change from the same quarter a year earlier using FRED series A191RO1Q156NBEA, sourced from BEA. CPI is calculated as the arithmetic mean of the three monthly year-over-year rates from seasonally adjusted CPI-U all-items series CPIAUCSL, sourced from BLS. Only complete CPI quarters are retained. FRED CSV observations are validated against exact series IDs.",
        "observations": observations,
        "latest_quarter": observations[-1]["quarter"],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    latest = observations[-1]
    print(f"Wrote {OUT}: {len(observations)} quarterly observations, latest {latest['quarter']}", flush=True)
    print(f"Latest GDP YoY={latest['gdp']:.2f}%; CPI YoY quarterly mean={latest['cpi']:.2f}%", flush=True)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
