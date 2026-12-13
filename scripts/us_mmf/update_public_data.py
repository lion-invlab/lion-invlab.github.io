#!/usr/bin/env python3
"""Download and normalize free public U.S. MMF data from Federal Reserve Z.1.

The Z.1 S123.s table is the common source for total AUM and fund-type split.
Raw source snapshots are archived separately; normalized files are reproducible.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
import re
from html.parser import HTMLParser
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data" / "us-mmf"
RAW_DIR = DATA_DIR / "raw"
FRED_URL = "https://fred.stlouisfed.org/data/MMMFFAQ027S"
Z1_CSV_URL = "https://www.federalreserve.gov/releases/z1/current/z1_csv_files.zip"
OFR_URL = "https://data.financialresearch.gov/v1/series/dataset?dataset=mmf"
ICI_MMF_URL = "https://www.ici.org/mm_summary_data_2026.xls"
FED_EFA_URLS = {
    "total": "https://www.federalreserve.gov/releases/efa/total-money-market-funds-investment-holdings-historical.csv",
    "prime": "https://www.federalreserve.gov/releases/efa/prime-money-market-funds-investment-holdings-historical.csv",
    "government": "https://www.federalreserve.gov/releases/efa/government-money-market-funds-investment-holdings-historical.csv",
    "tax_exempt": "https://www.federalreserve.gov/releases/efa/exempt-money-market-funds-investment-holdings-historical.csv",
}
USER_AGENT = "TAC-US-MMF-Research/1.0 (public-data archival)"


def fetch(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": USER_AGENT})
    print(f"Fetching public source: {url}", flush=True)
    with urlopen(req, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status} for {url}")
        return response.read()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def parse_quarter(label: str) -> tuple[int, int, str]:
    year_text, quarter_text = label.split(":Q")
    year, quarter = int(year_text), int(quarter_text)
    if quarter not in (1, 2, 3, 4):
        raise ValueError(f"Invalid Z.1 quarter label: {label}")
    month = (quarter - 1) * 3 + 1
    return year, quarter, f"{year}-{month:02d}-01"


def normalize_z1_s123(raw_csv: bytes) -> tuple[bytes, bytes, dict]:
    reader = csv.DictReader(io.StringIO(raw_csv.decode("utf-8-sig")))
    required = {
        "date", "FL634090005.Q", "FL634090033.Q",
        "FL634090043.Q", "FL634090053.Q",
    }
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        raise ValueError(f"Unexpected Z.1 S123.s columns: {reader.fieldnames}")

    total_out = io.StringIO()
    total_writer = csv.writer(total_out, lineterminator="\n")
    total_writer.writerow([
        "fred_observation_date", "value_raw_millions_usd",
        "value_usd_trillion", "quarter_label",
    ])

    type_out = io.StringIO()
    type_writer = csv.writer(type_out, lineterminator="\n")
    type_writer.writerow([
        "date", "quarter_label", "total_aum_millions_usd",
        "government_millions_usd", "prime_millions_usd",
        "tax_exempt_millions_usd", "category_sum_millions_usd",
        "difference_millions_usd",
    ])

    total_rows, type_rows, max_abs_diff = 0, 0, 0
    first_total, last_total, first_types, last_types = None, None, None, None

    for row in reader:
        label = (row.get("date") or "").strip()
        if not label or ":Q" not in label:
            continue
        year, quarter, iso_date = parse_quarter(label)
        total_raw = (row.get("FL634090005.Q") or "").strip()
        if total_raw not in ("", ".", "ND"):
            total = int(float(total_raw))
            if total > 0:
                total_writer.writerow([
                    iso_date, total, f"{total / 1_000_000:.6f}",
                    f"{year} Q{quarter}",
                ])
                total_rows += 1
                first_total = first_total or iso_date
                last_total = iso_date

        if (year, quarter) >= (2010, 4):
            vals = [
                int(float((row.get(code) or "0").strip() or "0"))
                for code in (
                    "FL634090033.Q", "FL634090043.Q", "FL634090053.Q",
                )
            ]
            gov, prime, tax_exempt = vals
            if total_raw in ("", ".", "ND"):
                raise ValueError(f"Missing total AUM for fund-type row {label}")
            total = int(float(total_raw))
            category_sum = gov + prime + tax_exempt
            diff = category_sum - total
            if abs(diff) > 1:
                raise ValueError(
                    f"Z.1 category split fails reconciliation at {label}: {diff}m"
                )
            type_writer.writerow([
                iso_date, f"{year} Q{quarter}", total, gov, prime,
                tax_exempt, category_sum, diff,
            ])
            type_rows += 1
            first_types = first_types or iso_date
            last_types = iso_date
            max_abs_diff = max(max_abs_diff, abs(diff))

    if total_rows < 200 or not last_total:
        raise ValueError(f"Unexpectedly short Z.1 total history: {total_rows} rows, last={last_total}")
    if type_rows < 55 or not last_types:
        raise ValueError(f"Unexpectedly short Z.1 category history: {type_rows} rows, last={last_types}")

    return total_out.getvalue().encode(), type_out.getvalue().encode(), {
        "total_observations": total_rows,
        "total_first_observation": first_total,
        "total_latest_observation": last_total,
        "category_observations": type_rows,
        "category_first_observation": first_types,
        "category_latest_observation": last_types,
        "max_category_reconciliation_difference_millions_usd": max_abs_diff,
    }



def normalize_ofr_mmf_portfolio(ofr_obj: dict) -> tuple[bytes, dict]:
    """Normalize OFR's mutually exclusive broad asset classes and total."""
    selected = {
        "MMF-MMF_TOT-M": "Total",
        "MMF-MMF_T_TOT-M": "U.S. Treasury securities",
        "MMF-MMF_AG_TOT-M": "Federal Agency and GSE securities",
        "MMF-MMF_BRA_TOT-M": "Bank-related assets",
        "MMF-MMF_OA_TOT-M": "Other assets",
        "MMF-MMF_RP_TOT-M": "Repurchase agreements",
    }
    series = ofr_obj.get("timeseries", {})
    missing = set(selected) - set(series)
    if missing:
        raise ValueError(f"OFR MMF dataset missing required portfolio series: {sorted(missing)}")

    data = {}
    names = {}
    for mnemonic, label in selected.items():
        obj = series[mnemonic]
        observations = obj.get("timeseries", {}).get("aggregation")
        if not isinstance(observations, list) or not observations:
            raise ValueError(f"OFR series has no aggregation observations: {mnemonic}")
        names[mnemonic] = obj.get("metadata", {}).get("description", {}).get("name", label)
        data[mnemonic] = {str(d): float(v) for d, v in observations if d and v is not None}

    dates = sorted(set.intersection(*(set(v) for v in data.values())))
    if len(dates) < 180 or dates[0] > "2011-01-31":
        raise ValueError(f"Unexpectedly short OFR MMF portfolio coverage: {len(dates)} months, {dates[:1]} to {dates[-1:]}")
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["date", "asset_class", "mnemonic", "series_name", "value_usd", "value_usd_trillion", "share_of_total"])
    max_diff = 0.0
    for d in dates:
        total = data["MMF-MMF_TOT-M"][d]
        components = [data[m][d] for m in selected if m != "MMF-MMF_TOT-M"]
        diff = sum(components) - total
        max_diff = max(max_diff, abs(diff))
        if abs(diff) > 1.0:
            raise ValueError(f"OFR broad asset class reconciliation failed at {d}: {diff} USD")
        for mnemonic, label in selected.items():
            value = data[mnemonic][d]
            writer.writerow([d, label, mnemonic, names[mnemonic], f"{value:.2f}", f"{value/1e12:.9f}", f"{value/total:.9f}" if total else "0"])
    return out.getvalue().encode(), {
        "status": "downloaded_normalized_and_reconciled",
        "series_count": len(selected),
        "observations_per_series": len(dates),
        "first_observation": dates[0],
        "latest_observation": dates[-1],
        "latest_total_usd_trillion": round(data["MMF-MMF_TOT-M"][dates[-1]] / 1e12, 9),
        "max_broad_asset_class_reconciliation_difference_usd": max_diff,
        "note": "OFR month-end holdings by five mutually exclusive broad asset classes; category components reconcile to total.",
    }


def normalize_efa_holdings(efa_raw: dict[str, bytes]) -> tuple[bytes, dict]:
    """Normalize Fed EFA monthly instrument holdings to long-form USD millions."""
    expected = {"total", "prime", "government", "tax_exempt"}
    if set(efa_raw) != expected:
        raise ValueError(f"EFA files incomplete: {sorted(efa_raw)}")

    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow([
        "date", "fund_type", "instrument", "value_millions_usd",
        "value_usd_trillion", "share_of_fund_type",
    ])
    all_dates: dict[str, dict[str, list[tuple[str, float]]]] = {}
    totals_by_date: dict[str, float] = {}
    for category, payload in efa_raw.items():
        reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig")))
        if not reader.fieldnames or "Date" not in reader.fieldnames:
            raise ValueError(f"EFA {category} file has no Date column")
        instruments = [x for x in reader.fieldnames if x != "Date"]
        if not instruments:
            raise ValueError(f"EFA {category} file has no instrument columns")
        for row in reader:
            date_text = (row.get("Date") or "").strip()
            if not date_text:
                continue
            dt = datetime.strptime(date_text, "%b %d, %Y").date()
            iso = dt.isoformat()
            vals = []
            for instrument in instruments:
                raw = (row.get(instrument) or "").strip()
                if raw in ("", ".", "ND"):
                    raise ValueError(f"EFA missing value: {category} {iso} {instrument}")
                value = float(raw)
                if value < 0:
                    raise ValueError(f"EFA negative holding: {category} {iso} {instrument}")
                vals.append((instrument.removesuffix(" (millions)"), value))
            if iso not in all_dates:
                all_dates[iso] = {}
            all_dates[iso][category] = vals
            if category == "total":
                totals_by_date[iso] = sum(v for _, v in vals)

    dates = sorted(all_dates)
    if len(dates) < 180 or dates[0] > "2011-01-31":
        raise ValueError(f"Unexpectedly short EFA coverage: {len(dates)} months, {dates[:1]} to {dates[-1:]}")
    if any(set(all_dates[d]) != expected for d in dates):
        raise ValueError("EFA fund-type files do not share identical monthly coverage")

    max_recon = 0.0
    for d in dates:
        type_sum = sum(sum(v for _, v in all_dates[d][cat]) for cat in ("prime", "government", "tax_exempt"))
        diff = type_sum - totals_by_date[d]
        max_recon = max(max_recon, abs(diff))
        if abs(diff) > 5.0:
            raise ValueError(f"EFA fund-type reconciliation failed at {d}: {diff} million USD")

        for category in ("total", "government", "prime", "tax_exempt"):
            vals = all_dates[d][category]
            denom = sum(v for _, v in vals)
            label = {"total": "Total", "government": "Government", "prime": "Prime", "tax_exempt": "Tax-exempt"}[category]
            for instrument, value in vals:
                writer.writerow([
                    d, label, instrument, f"{value:.3f}",
                    f"{value / 1_000_000:.9f}",
                    f"{value / denom:.9f}" if denom else "0",
                ])

    return out.getvalue().encode(), {
        "status": "downloaded_normalized_and_reconciled",
        "observations_per_fund_type": len(dates),
        "first_observation": dates[0],
        "latest_observation": dates[-1],
        "fund_types": ["Total", "Government", "Prime", "Tax-exempt"],
        "max_fund_type_to_total_reconciliation_difference_millions_usd": round(max_recon, 6),
        "normalized_units": "USD millions and USD trillions",
        "note": "Monthly security-level portfolio holdings; differs slightly from Z.1 total financial assets and is not a flow measure.",
    }


def normalize_z1_s123_transactions(raw_csv: bytes) -> tuple[bytes, dict]:
    """Normalize S123.t net acquisition transactions; retain SAAR units."""
    reader = csv.DictReader(io.StringIO(raw_csv.decode("utf-8-sig")))
    required = {"date", "FA634090005.Q"}
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        raise ValueError(f"Unexpected Z.1 S123.t columns: {reader.fieldnames}")

    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["date", "quarter_label", "net_acquisition_millions_usd_saar", "net_acquisition_usd_trillion_saar"])
    rows, first_date, last_date = 0, None, None
    for row in reader:
        label = (row.get("date") or "").strip()
        if not label or ":Q" not in label:
            continue
        year, quarter, iso_date = parse_quarter(label)
        raw = (row.get("FA634090005.Q") or "").strip()
        if raw in ("", ".", "ND"):
            continue
        value = int(float(raw))
        writer.writerow([iso_date, f"{year} Q{quarter}", value, f"{value / 1_000_000:.6f}"])
        rows += 1
        first_date = first_date or iso_date
        last_date = iso_date

    if rows < 4 or not last_date:
        raise ValueError(f"Unexpectedly short S123.t transaction history: {rows}")
    return out.getvalue().encode(), {
        "observations": rows, "first_observation": first_date, "latest_observation": last_date,
        "series_id": "MMMFTAQ027S", "series_code": "FA634090005",
        "units": "Millions of U.S. dollars, seasonally adjusted annual rate",
        "interpretation": "Net acquisition of financial assets by money market funds; financial-account transactions, not investor net subscriptions/redemptions.",
    }



class _ICITableParser(HTMLParser):
    """Extract HTML table rows without third-party parsing dependencies."""
    def __init__(self):
        super().__init__()
        self.rows = []
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            self._row.append(" ".join(" ".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None


def normalize_ici_weekly_mmf(raw_html: bytes) -> tuple[bytes, dict]:
    """Parse ICI's official weekly XLS export, with HTML release-page fallback."""
    if raw_html.startswith(bytes.fromhex("D0CF11E0")):
        try:
            import xlrd
        except ImportError as exc:
            raise RuntimeError("xlrd is required to parse ICI .xls downloads") from exc
        book = xlrd.open_workbook(file_contents=raw_html)
        date_re = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")
        def as_date(cell):
            value = cell.value
            if cell.ctype == xlrd.XL_CELL_DATE:
                return xlrd.xldate_as_datetime(value, book.datemode).date()
            if isinstance(value, str):
                try:
                    return datetime.strptime(value.strip(), "%m/%d/%Y").date()
                except ValueError:
                    return None
            return None
        found = None
        for sheet in book.sheets():
            for ridx in range(sheet.nrows):
                cells = [sheet.cell(ridx, c) for c in range(sheet.ncols)]
                date_cols = [(i, as_date(cell)) for i, cell in enumerate(cells)]
                date_cols = [(i, d) for i, d in date_cols if d is not None]
                change_col = next((i for i, cell in enumerate(cells)
                                   if "change" in str(cell.value).lower()), None)
                if len(date_cols) >= 2 and change_col is not None:
                    found = (sheet, ridx, date_cols, change_col)
                    break
            if found:
                break
        if not found:
            raise ValueError("ICI XLS export has no header row with two dates and a Change column")
        sheet, header_row, date_cols, change_col = found
        current_idx, current_date = date_cols[0]
        previous_idx, previous_date = date_cols[1]
        parsed = {}
        for ridx in range(header_row + 1, sheet.nrows):
            row = [sheet.cell(ridx, c) for c in range(sheet.ncols)]
            label = str(row[0].value).strip().lower().replace("‑", "-")
            label = re.sub(r"[²³¹\d*]+$", "", label).strip()
            key = {"government": "government", "prime": "prime",
                   "tax-exempt": "tax_exempt", "total": "total"}.get(label)
            if not key:
                continue
            try:
                parsed[key] = {
                    "current": float(row[current_idx].value),
                    "previous": float(row[previous_idx].value),
                    "change": float(row[change_col].value),
                }
            except (IndexError, TypeError, ValueError):
                continue
        required = {"government", "prime", "tax_exempt", "total"}
        if set(parsed) != required:
            raise ValueError(f"ICI XLS export missing categories: {sorted(required - set(parsed))}")
        current_sum = sum(parsed[k]["current"] for k in ("government", "prime", "tax_exempt"))
        change_sum = sum(parsed[k]["change"] for k in ("government", "prime", "tax_exempt"))
        if abs(current_sum - parsed["total"]["current"]) > 0.03:
            raise ValueError(f"ICI current categories do not reconcile: {current_sum} vs {parsed['total']['current']}")
        if abs(change_sum - parsed["total"]["change"]) > 0.03:
            raise ValueError(f"ICI weekly changes do not reconcile: {change_sum} vs {parsed['total']['change']}")
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["report_date", "previous_report_date", "government_usd_billion",
                         "government_change_usd_billion", "prime_usd_billion",
                         "prime_change_usd_billion", "tax_exempt_usd_billion",
                         "tax_exempt_change_usd_billion", "total_usd_billion",
                         "total_change_usd_billion"])
        writer.writerow([current_date.isoformat(), previous_date.isoformat(),
                         parsed["government"]["current"], parsed["government"]["change"],
                         parsed["prime"]["current"], parsed["prime"]["change"],
                         parsed["tax_exempt"]["current"], parsed["tax_exempt"]["change"],
                         parsed["total"]["current"], parsed["total"]["change"]])
        return out.getvalue().encode(), {
            "status": "downloaded_parsed_and_reconciled",
            "source_url": ICI_MMF_URL,
            "report_date": current_date.isoformat(),
            "previous_report_date": previous_date.isoformat(),
            "total_usd_billion": parsed["total"]["current"],
            "weekly_change_usd_billion": parsed["total"]["change"],
            "source_format": "official_xls",
            "note": "ICI weekly asset snapshot; kept separate from Federal Reserve quarterly Z.1 and monthly EFA/OFR series. Historical weeks are subject to revision.",
        }

    parser = _ICITableParser()
    parser.feed(raw_html.decode("utf-8", errors="replace"))
    date_pattern = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")
    header = None
    for row in parser.rows:
        if any(date_pattern.match(cell.strip()) for cell in row) and any("change" in cell.lower() for cell in row):
            header = row
            break
    if not header:
        raise ValueError("ICI weekly MMF table header with report dates was not found")
    date_cells = [(i, cell.strip()) for i, cell in enumerate(header) if date_pattern.match(cell.strip())]
    if len(date_cells) < 2:
        raise ValueError(f"ICI weekly MMF table has fewer than two dated columns: {header}")
    current_idx, current_text = date_cells[0]
    previous_idx, previous_text = date_cells[1]
    change_idx = next((i for i, cell in enumerate(header) if "change" in cell.lower()), None)
    if change_idx is None:
        raise ValueError("ICI weekly MMF table has no weekly change column")
    parsed = {}
    for row in parser.rows:
        if not row:
            continue
        label = re.sub(r"\s*\d+$", "", row[0].strip().lower().replace("‑", "-"))
        key = {"government": "government", "prime": "prime", "tax-exempt": "tax_exempt", "total": "total"}.get(label)
        if not key:
            continue
        try:
            def number_at(index):
                return float(row[index].replace(",", "").replace("$", "").strip())
            parsed[key] = {"current": number_at(current_idx), "previous": number_at(previous_idx), "change": number_at(change_idx)}
        except (IndexError, ValueError):
            continue
    required = {"government", "prime", "tax_exempt", "total"}
    if set(parsed) != required:
        raise ValueError(f"ICI weekly MMF table missing required categories: {sorted(required - set(parsed))}")
    current_date = datetime.strptime(current_text, "%m/%d/%Y").date().isoformat()
    previous_date = datetime.strptime(previous_text, "%m/%d/%Y").date().isoformat()
    current_sum = sum(parsed[k]["current"] for k in ("government", "prime", "tax_exempt"))
    change_sum = sum(parsed[k]["change"] for k in ("government", "prime", "tax_exempt"))
    if abs(current_sum - parsed["total"]["current"]) > 0.03:
        raise ValueError(f"ICI current category sum does not reconcile: {current_sum} vs {parsed['total']['current']}")
    if abs(change_sum - parsed["total"]["change"]) > 0.03:
        raise ValueError(f"ICI weekly changes do not reconcile: {change_sum} vs {parsed['total']['change']}")
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["report_date", "previous_report_date", "government_usd_billion", "government_change_usd_billion", "prime_usd_billion", "prime_change_usd_billion", "tax_exempt_usd_billion", "tax_exempt_change_usd_billion", "total_usd_billion", "total_change_usd_billion"])
    writer.writerow([current_date, previous_date, parsed["government"]["current"], parsed["government"]["change"], parsed["prime"]["current"], parsed["prime"]["change"], parsed["tax_exempt"]["current"], parsed["tax_exempt"]["change"], parsed["total"]["current"], parsed["total"]["change"]])
    return out.getvalue().encode(), {
        "status": "downloaded_parsed_and_reconciled", "source_url": ICI_MMF_URL,
        "report_date": current_date, "previous_report_date": previous_date,
        "total_usd_billion": parsed["total"]["current"],
        "weekly_change_usd_billion": parsed["total"]["change"],
        "source_format": "html_release",
        "note": "ICI weekly asset snapshot; kept separate from Federal Reserve quarterly Z.1 and monthly EFA/OFR series. Historical weeks are subject to revision.",
    }




def main() -> None:
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    # ICI latest weekly MMF asset snapshot; keep last verified data if ICI blocks automation.
    ici_csv_path = DATA_DIR / "ici_weekly_mmf_latest.csv"
    ici_info = {"status": "source_access_not_yet_checked", "source_url": ICI_MMF_URL}
    try:
        ici_raw = fetch(ICI_MMF_URL)
        ici_raw_path = RAW_DIR / f"ici_weekly_mmf_release_{stamp}.html"
        write_bytes(ici_raw_path, ici_raw)
        ici_csv, ici_stats = normalize_ici_weekly_mmf(ici_raw)
        write_bytes(ici_csv_path, ici_csv)
        ici_info = {**ici_stats, "raw_snapshot": str(ici_raw_path.relative_to(ROOT)), "raw_sha256": sha256(ici_raw), "normalized_file": str(ici_csv_path.relative_to(ROOT)), "normalized_sha256": sha256(ici_csv)}
    except Exception as exc:
        if not ici_csv_path.exists():
            raise
        with ici_csv_path.open(newline="", encoding="utf-8") as f:
            last_ici = next(csv.DictReader(f))
        ici_info = {
            "status": "source_access_blocked_preserved_last_verified_snapshot",
            "source_url": ICI_MMF_URL,
            "error": repr(exc),
            "report_date": last_ici["report_date"],
            "previous_report_date": last_ici["previous_report_date"],
            "total_usd_billion": float(last_ici["total_usd_billion"]),
            "weekly_change_usd_billion": float(last_ici["total_change_usd_billion"]),
            "normalized_file": str(ici_csv_path.relative_to(ROOT)),
            "normalized_sha256": sha256(ici_csv_path.read_bytes()),
            "note": "ICI access was blocked during this run; the last verified weekly snapshot is retained and its report date remains visible in the chart.",
        }

    # Federal Reserve Z.1 official release CSV package.
    z1_raw = fetch(Z1_CSV_URL)
    z1_path = RAW_DIR / f"fed_z1_csv_package_{stamp}.zip"
    write_bytes(z1_path, z1_raw)
    with zipfile.ZipFile(io.BytesIO(z1_raw)) as archive:
        z1_names = archive.namelist()
        s123_name = next(
            (n for n in z1_names if n.lower().endswith("/s123_s.csv")),
            None,
        )
        s123_t_name = next(
            (n for n in z1_names if n.lower().endswith("/s123_t.csv")),
            None,
        )
        if not s123_name or not s123_t_name:
            raise ValueError("Z.1 CSV package must contain both S123_s.csv and S123_t.csv")
        s123_raw = archive.read(s123_name)
        s123_t_raw = archive.read(s123_t_name)

    s123_path = RAW_DIR / f"fed_z1_S123_s_{stamp}.csv"
    s123_t_path = RAW_DIR / f"fed_z1_S123_t_{stamp}.csv"
    write_bytes(s123_path, s123_raw)
    write_bytes(s123_t_path, s123_t_raw)
    total_csv, types_csv, z1_stats = normalize_z1_s123(s123_raw)
    transactions_csv, transaction_stats = normalize_z1_s123_transactions(s123_t_raw)
    transactions_path = DATA_DIR / "fed_mmf_transactions_latest.csv"
    write_bytes(transactions_path, transactions_csv)

    total_path = DATA_DIR / "fed_mmmffaq027s_latest.csv"
    types_path = DATA_DIR / "fed_mmf_aum_by_fund_type_latest.csv"
    write_bytes(total_path, total_csv)
    write_bytes(types_path, types_csv)

    z1_info = {
        "status": "downloaded_and_normalized",
        "source_url": Z1_CSV_URL,
        "table": "S123.s",
        "table_member": s123_name,
        "raw_zip_snapshot": str(z1_path.relative_to(ROOT)),
        "raw_zip_sha256": sha256(z1_raw),
        "raw_table_snapshot": str(s123_path.relative_to(ROOT)),
        "raw_table_sha256": sha256(s123_raw),
        "normalized_total_file": str(total_path.relative_to(ROOT)),
        "normalized_total_sha256": sha256(total_csv),
        "normalized_fund_type_file": str(types_path.relative_to(ROOT)),
        "normalized_fund_type_sha256": sha256(types_csv),
        "archive_member_count": len(z1_names),
        **z1_stats,
    }
    z1_transactions_info = {
        "status": "downloaded_and_normalized",
        "source_url": Z1_CSV_URL,
        "table": "S123.t",
        "table_member": s123_t_name,
        "raw_table_snapshot": str(s123_t_path.relative_to(ROOT)),
        "raw_table_sha256": sha256(s123_t_raw),
        "normalized_file": str(transactions_path.relative_to(ROOT)),
        "normalized_sha256": sha256(transactions_csv),
        **transaction_stats,
    }

    fed_efa_info = {}
    fed_efa_raw = {}
    for category, url in FED_EFA_URLS.items():
        try:
            payload = fetch(url)
            path = RAW_DIR / f"fed_efa_{category}_{stamp}.csv"
            write_bytes(path, payload)
            fed_efa_raw[category] = payload
            fed_efa_info[category] = {
                "status": "downloaded",
                "source_url": url,
                "raw_snapshot": str(path.relative_to(ROOT)),
                "raw_sha256": sha256(payload),
                "size_bytes": len(payload),
            }
        except Exception as exc:
            fed_efa_info[category] = {
                "status": "download_failed",
                "source_url": url,
                "error": repr(exc),
            }

    efa_normalized_info = {"status": "not_available"}
    if len(fed_efa_raw) == len(FED_EFA_URLS):
        efa_csv, efa_stats = normalize_efa_holdings(fed_efa_raw)
        efa_path = DATA_DIR / "fed_mmf_holdings_by_type_latest.csv"
        write_bytes(efa_path, efa_csv)
        efa_normalized_info = {
            "normalized_file": str(efa_path.relative_to(ROOT)),
            "normalized_sha256": sha256(efa_csv),
            **efa_stats,
        }

    ofr_info = {"dataset_key": "mmf", "source_url": OFR_URL}
    try:
        ofr_raw = fetch(OFR_URL)
        ofr_json_bytes = (
            gzip.decompress(ofr_raw)
            if ofr_raw.startswith(bytes([31, 139]))
            else ofr_raw
        )
        ofr_obj = json.loads(ofr_json_bytes.decode("utf-8"))
        if not isinstance(ofr_obj, dict) or "timeseries" not in ofr_obj:
            raise ValueError("OFR API response does not contain dataset timeseries")
        ofr_path = RAW_DIR / f"ofr_mmf_dataset_{stamp}.json.gz"
        write_bytes(ofr_path, ofr_raw)
        ofr_info.update({
            "status": "downloaded",
            "raw_snapshot": str(ofr_path.relative_to(ROOT)),
            "raw_sha256": sha256(ofr_raw),
            "decompressed_sha256": sha256(ofr_json_bytes),
            "top_level_keys": sorted(ofr_obj.keys()),
            "series_count": len(ofr_obj.get("timeseries", {})),
        })
        ofr_csv, ofr_stats = normalize_ofr_mmf_portfolio(ofr_obj)
        ofr_path_normalized = DATA_DIR / "fed_mmf_ofr_portfolio_latest.csv"
        write_bytes(ofr_path_normalized, ofr_csv)
        ofr_info["normalized_portfolio"] = {
            "file": str(ofr_path_normalized.relative_to(ROOT)),
            "sha256": sha256(ofr_csv),
            **ofr_stats,
        }
    except Exception as exc:
        ofr_info.update({"status": "download_failed", "error": repr(exc)})

    manifest = {
        "retrieved_at_utc": fetched_at,
        "github_actions_run_id": os.environ.get("GITHUB_RUN_ID"),
        "github_actions_run_url": (
            f"https://github.com/lion-invlab/lion-invlab.github.io/actions/runs/{os.environ.get('GITHUB_RUN_ID')}"
            if os.environ.get("GITHUB_RUN_ID") else None
        ),
        "policy": "free_public_sources_only",
        "ici_weekly_mmf": ici_info,
        "fed_z1_release": z1_info,
        "fed_z1_transactions": z1_transactions_info,
        "fred_crosscheck_reference": {
            "series_id": "MMMFFAQ027S",
            "url": FRED_URL,
            "note": "The normalized primary data are parsed from the Federal Reserve Z.1 S123.s CSV package; FRED is a cross-check reference.",
        },
        "fed_efa_monthly_holdings_by_type": {
            "source_page": "https://www.federalreserve.gov/releases/efa/efa-project-money-market-funds-investment-holdings-detail.htm",
            "coverage_expected_from": "2010-12",
            "files": fed_efa_info,
            "normalized": efa_normalized_info,
            "note": "Portfolio investment holdings by fund type; separate from Z.1 total financial assets.",
        },
        "ofr": ofr_info,
    }
    manifest_path = DATA_DIR / "latest_manifest.json"
    write_bytes(
        manifest_path,
        (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
    )
    print(json.dumps(manifest, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
