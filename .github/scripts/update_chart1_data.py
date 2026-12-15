#!/usr/bin/env python3
from __future__ import annotations
import csv, json, re, sys, tempfile
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "tac-chart1" / "chart1_quarterly.json"
BEA_URL = "https://apps.bea.gov/national/Release/XLS/Survey/Section1All_xls.xlsx"
BLS_URL = "https://download.bls.gov/pub/time.series/cu/cu.data.1.AllItems"
GDP_SERIES = "A191RO"
CPI_SERIES = "CUSR0000SA0"

def download(url: str, destination: Path) -> None:
    req = Request(url, headers={"User-Agent": "TAC-Investment-Research/1.0 (Chart 1 official data refresh)"})
    with urlopen(req, timeout=90) as response, destination.open("wb") as out:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
    if not destination.is_file() or destination.stat().st_size < 1000:
        raise RuntimeError(f"Downloaded source file is unexpectedly small: {url}")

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

def parse_bea_gdp(path: Path) -> list[dict]:
    wb = load_workbook(path, read_only=True, data_only=True)
    if "T10111-Q" not in wb.sheetnames:
        raise RuntimeError("BEA workbook missing required NIPA table T10111-Q")
    ws = wb["T10111-Q"]
    header_row = None
    headers = None
    for row_idx, row in enumerate(ws.iter_rows(min_row=1, max_row=20, values_only=True), start=1):
        vals = [str(v).strip() if v is not None else "" for v in row]
        if "SeriesCode" in vals and "LineDescription" in vals:
            header_row, headers = row_idx, vals
            break
    if not headers:
        raise RuntimeError("BEA T10111-Q workbook header schema not recognized")
    series_idx = headers.index("SeriesCode")
    line_idx = headers.index("LineNumber") if "LineNumber" in headers else None
    desc_idx = headers.index("LineDescription")
    period_cols = {}
    for idx, name in enumerate(headers):
        match = re.search(r"(?:DataValue_)?(\d{4})Q([1-4])$", name)
        if match:
            period_cols[(int(match.group(1)), int(match.group(2)))] = idx
    if len(period_cols) < 100:
        raise RuntimeError(f"BEA T10111-Q quarterly columns incomplete: {len(period_cols)}")
    gdp_row = None
    for row in ws.iter_rows(min_row=header_row + 1, values_only=True):
        series = str(row[series_idx]).strip() if row[series_idx] is not None else ""
        desc = str(row[desc_idx]).strip().lower() if row[desc_idx] is not None else ""
        line = str(row[line_idx]).strip() if line_idx is not None and row[line_idx] is not None else ""
        if series == GDP_SERIES or (line == "1" and "gross domestic product" in desc):
            gdp_row = row
            break
    if gdp_row is None:
        raise RuntimeError("BEA T10111-Q GDP line A191RO not found")
    out = []
    for (year, q), col in sorted(period_cols.items()):
        value = parse_number(gdp_row[col])
        if value is None:
            continue
        month = (q - 1) * 3 + 1
        out.append({"quarter": f"{year}-Q{q}", "date": f"{year}-{month:02d}-01", "year": year, "gdp": value})
    if len(out) < 100:
        raise RuntimeError(f"BEA GDP series has insufficient valid quarterly observations: {len(out)}")
    return out

def parse_bls_cpi(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8-sig")
    reader = csv.DictReader(text.splitlines(), delimiter="\t")
    out = []
    for row in reader:
        clean = {str(k).strip(): str(v).strip() if v is not None else "" for k, v in row.items()}
        if clean.get("series_id") != CPI_SERIES:
            continue
        year = int(clean["year"])
        period = clean["period"]
        if not re.fullmatch(r"M(?:0[1-9]|1[0-2])", period):
            continue
        month = int(period[1:])
        value = parse_number(clean.get("value"))
        if value is not None:
            out.append({"date": f"{year}-{month:02d}-01", "value": value})
    if len(out) < 500:
        raise RuntimeError(f"BLS CPI series has insufficient monthly observations: {len(out)}")
    return out

def quarter(date_text: str) -> str:
    d = date.fromisoformat(date_text)
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"

def main() -> None:
    with tempfile.TemporaryDirectory() as temp:
        bea_file = Path(temp) / "Section1All_xls.xlsx"
        bls_file = Path(temp) / "cu.data.1.AllItems"
        download(BEA_URL, bea_file)
        download(BLS_URL, bls_file)
        gdp = parse_bea_gdp(bea_file)
        cpi = parse_bls_cpi(bls_file)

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
    for item in gdp:
        values = monthly.get(item["quarter"], [])
        if len(values) != 3:
            continue
        observations.append({
            "quarter": item["quarter"],
            "date": item["date"],
            "year": item["year"],
            "gdp": round(item["gdp"], 6),
            "cpi": round(sum(values) / 3, 6),
        })
    observations.sort(key=lambda x: x["date"])
    if len(observations) < 100:
        raise RuntimeError(f"Insufficient matched quarterly observations: {len(observations)}")
    payload = {
        "schema_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "series": {"gdp": "BEA:T10111-Q:A191RO", "cpi": "BLS:CUSR0000SA0"},
        "sources": {
            "gdp": BEA_URL,
            "cpi": BLS_URL,
            "gdp_metadata": "https://www.bea.gov/data/gdp/gross-domestic-product",
            "cpi_metadata": "https://www.bls.gov/cpi/factsheets/cpi-series-ids.htm",
        },
        "method": "BEA NIPA Table 1.1.11 quarterly real GDP percent change from the same quarter a year earlier, paired with the arithmetic mean of the three monthly BLS seasonally adjusted CPI-U all-items year-over-year rates in the same quarter. Only complete CPI quarters are retained.",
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
