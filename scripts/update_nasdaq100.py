"""
Nasdaq-100 historical volatility data updater.

Primary constituent source:
    Nasdaq official API endpoint on api.nasdaq.com
    https://api.nasdaq.com/api/quote/list-type/nasdaq100

Reference:
    Nasdaq Global Indexes - NDX Weighting
    https://indexes.nasdaq.com/Index/Weighting/NDX

Price source:
    Yahoo Finance historical daily data

Calculation:
    HV_N = std(log(Pt / Pt-1)) * sqrt(252)

Output:
    data/nasdaq100_volatility.json

Important:
- This script does NOT modify the existing S&P 500 pipeline.
- If Nasdaq's official constituent page cannot be parsed, the script FAILS
  rather than silently using a stale or guessed constituent list.
- Missing price history is recorded as null / valid=False; no estimates.
"""

import json
import math
import os
import re
import time
from datetime import datetime, timezone
from datetime import date, datetime, timezone

import pandas as pd
import requests
import yfinance as yf


CONSTITUENTS_URL = "https://api.nasdaq.com/api/quote/list-type/nasdaq100"
OFFICIAL_WEIGHTING_URL = "https://indexes.nasdaq.com/Index/Weighting/NDX"
OUTPUT_FILE = "data/nasdaq100_volatility.json"

# Canonical 11 GICS sectors. Prefer the already-validated S&P 500 dataset
# for constituents shared by both indexes; use reviewed overrides only for
# Nasdaq-100 constituents outside the S&P 500.
VALID_GICS_SECTORS = {
    "Communication Services", "Consumer Discretionary", "Consumer Staples",
    "Energy", "Financials", "Health Care", "Industrials",
    "Information Technology", "Materials", "Real Estate", "Utilities",
}
NON_SP500_SECTOR_OVERRIDES = {
    "ASML": "Information Technology",
    "MSTR": "Information Technology",
    "ALNY": "Health Care",
    "MELI": "Consumer Discretionary",
    "NBIS": "Information Technology",
    "SHOP": "Information Technology",
    "CCEP": "Consumer Staples",
    "PDD": "Consumer Discretionary",
    "RKLB": "Industrials",
    "ARM": "Information Technology",
    "TRI": "Industrials",
    "FER": "Industrials",
    "ALAB": "Information Technology",
    "CRWV": "Information Technology",
    "SPCX": "Industrials",
    # Added in the 2026 annual reconstitution (effective 2026-12-21).
    # GM / HLT / KMB also joined but are in the S&P 500 dataset, so their
    # sectors come from load_sector_map() and need no override here.
    "ANT": "Information Technology",
    "MDLN": "Health Care",
}

# Yahoo Finance sector names -> canonical GICS sector names. Used only as a
# fallback for a newly added constituent that is in neither the S&P 500
# dataset nor the reviewed overrides above, so an index reconstitution
# cannot silently freeze the whole update until someone edits this file.
YAHOO_SECTOR_TO_GICS = {
    "Basic Materials": "Materials",
    "Communication Services": "Communication Services",
    "Consumer Cyclical": "Consumer Discretionary",
    "Consumer Defensive": "Consumer Staples",
    "Energy": "Energy",
    "Financial Services": "Financials",
    "Healthcare": "Health Care",
    "Industrials": "Industrials",
    "Real Estate": "Real Estate",
    "Technology": "Information Technology",
    "Utilities": "Utilities",
}


def fetch_sector_fallback(ticker):
    """Best-effort GICS sector for a constituent missing from every map."""
    try:
        info = yf.Ticker(ticker).info or {}
    except Exception as exc:
        print(f"  sector fallback lookup failed for {ticker}: {exc}")
        return None
    sector = YAHOO_SECTOR_TO_GICS.get(str(info.get("sector", "")).strip())
    if sector in VALID_GICS_SECTORS:
        print(f"  sector fallback: {ticker} -> {sector} (Yahoo Finance)")
        return sector
    return None


def load_sector_map():
    """Load validated S&P 500 GICS classifications and add reviewed exceptions."""
    sectors = {}
    try:
        with open("data/sp500_volatility.json", encoding="utf-8") as f:
            sp = json.load(f)
        for stock in sp.get("stocks", []):
            ticker = str(stock.get("ticker", "")).strip().upper()
            sector = stock.get("sector")
            if ticker and sector in VALID_GICS_SECTORS:
                sectors[ticker] = sector
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            "Cannot load data/sp500_volatility.json for sector fallback; "
            "refusing to write Nasdaq data with missing sectors."
        ) from exc

    sectors.update(NON_SP500_SECTOR_OVERRIDES)
    return sectors

MIN_REQUIRED_DAYS = 95
DOWNLOAD_PERIOD = "1y"
BATCH_SIZE = 50

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/140.0 Safari/537.36"
)


def yahoo_symbol(symbol):
    """Yahoo Finance ticker conversion for common share-class notation."""
    return str(symbol).strip().replace(".", "-")


def annualized_volatility(prices, window):
    if len(prices) < window + 1:
        return None

    p = pd.Series(prices).dropna().tail(window + 1)
    if len(p) < window + 1:
        return None

    returns = (p / p.shift(1)).apply(math.log).dropna()
    if len(returns) < window:
        return None

    return float(returns.std(ddof=1) * math.sqrt(252))


def period_return(prices, window):
    if len(prices) < window + 1:
        return None

    p = pd.Series(prices).dropna()
    if len(p) < window + 1:
        return None

    start = float(p.iloc[-window - 1])
    end = float(p.iloc[-1])

    if start <= 0:
        return None

    return float(end / start - 1)


def max_drawdown(prices):
    if len(prices) < 2:
        return None

    p = pd.Series(prices).dropna()
    if len(p) < 2:
        return None

    running_max = p.cummax()
    drawdown = p / running_max - 1
    return float(drawdown.min())


def clean_company_name(value):
    name = str(value).strip()
    # Keep the official Nasdaq name, but remove the generic security suffix
    # so the Dashboard displays a cleaner company name.
    name = re.sub(
        r"\\s+(Common Stock|Class A Common Stock|Class B Common Stock|"
        r"Class C Capital Stock|Ordinary Shares|American Depositary Shares)$",
        "",
        name,
        flags=re.IGNORECASE,
    )
    return name.strip()


# Announced constituent changes, applied on top of whichever list we get.
# The Nasdaq API (api.nasdaq.com) hangs / times out from datacenter IPs
# (GitHub Actions and other cloud runners), which froze this update for
# three consecutive runs in Dec 2026 even though the script itself was
# fine. When the API is unreachable we fall back to the previous output's
# constituent list and apply these announced changes, so prices keep
# updating instead of the whole pool freezing. Each entry:
# (effective_date, removals, additions[(ticker, company), ...])
ANNOUNCED_CHANGES = [
    (date(2026, 10, 9), ["WBD"], [("MRNA", "Moderna, Inc.")]),
    (
        date(2026, 12, 21),
        ["ALNY", "CRWV", "DXCM", "MCHP", "ODFL"],
        [
            ("ANT", "Anthropic"),
            ("GM", "General Motors"),
            ("HLT", "Hilton Worldwide"),
            ("KMB", "Kimberly-Clark"),
            ("MDLN", "Medline"),
        ],
    ),
]

CONSTITUENT_SOURCE = "Nasdaq Global Indexes - NDX Weighting"


def apply_announced_changes(constituents):
    """Apply effective announced additions/removals to a constituent list."""
    today = date.today()
    result = list(constituents)
    for effective, removals, additions in ANNOUNCED_CHANGES:
        if today < effective:
            continue
        result = [x for x in result if x["ticker"] not in removals]
        have = {x["ticker"] for x in result}
        for ticker, company in additions:
            if ticker not in have:
                result.append(
                    {
                        "ticker": ticker,
                        "yahoo_ticker": yahoo_symbol(ticker),
                        "company": company,
                    }
                )
    return result


def fallback_previous_constituents():
    """Previous output's constituents, or None if unavailable/unusable."""
    try:
        with open(OUTPUT_FILE, encoding="utf-8") as f:
            prev = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"  fallback list unavailable: {exc}")
        return None
    constituents = []
    seen = set()
    for stock in prev.get("stocks", []):
        ticker = str(stock.get("ticker", "")).strip().upper()
        company = str(stock.get("company", "")).strip()
        if not ticker or not company or ticker in seen:
            continue
        seen.add(ticker)
        constituents.append(
            {
                "ticker": ticker,
                "yahoo_ticker": yahoo_symbol(ticker),
                "company": company,
            }
        )
    if not (95 <= len(constituents) <= 110):
        print(f"  fallback list count implausible: {len(constituents)}")
        return None
    print(
        "  using previous constituent list "
        f"({len(constituents)} securities, prev updated "
        f"{prev.get('meta', {}).get('updated_at')})"
    )
    return constituents


def download_official_constituents():
    """
    Retrieve the Nasdaq-100 security list from Nasdaq's own API endpoint,
    retrying transient failures. If the API stays unreachable (it hangs
    from datacenter IPs), fall back to the previous output's list with
    announced changes applied, rather than freezing the whole update.
    Only fail if neither source yields a plausible list.
    """
    global CONSTITUENT_SOURCE
    print("Loading Nasdaq-100 constituents from Nasdaq...")

    payload = None
    last_exc = None
    for attempt in range(1, 4):
        try:
            response = requests.get(
                CONSTITUENTS_URL,
                headers={
                    "User-Agent": UA,
                    "Accept": "application/json, text/plain, */*",
                    "Referer": OFFICIAL_WEIGHTING_URL,
                },
                timeout=20,
            )
            response.raise_for_status()
            payload = response.json()
            break
        except Exception as exc:  # timeout, HTTP error, bad JSON
            last_exc = exc
            print(f"  Nasdaq API attempt {attempt}/3 failed: {exc}")
            if attempt < 3:
                time.sleep(5 * attempt)

    constituents = []
    if payload is not None:
        rows = (
            payload.get("data", {})
            .get("data", {})
            .get("rows", [])
        )
        seen = set()
        for row in rows:
            symbol = str(row.get("symbol", "")).strip().upper()
            company = clean_company_name(row.get("companyName", ""))
            if not symbol or not company:
                continue
            yahoo_ticker = yahoo_symbol(symbol)
            if yahoo_ticker in seen:
                continue
            seen.add(yahoo_ticker)
            constituents.append(
                {
                    "ticker": symbol,
                    "yahoo_ticker": yahoo_ticker,
                    "company": company,
                }
            )
        print(f"Nasdaq API snapshot date: {payload.get('data', {}).get('date')}")

    if not (95 <= len(constituents) <= 110):
        print(
            f"Nasdaq API list unusable ({len(constituents)} rows"
            + (f", last error: {last_exc}" if last_exc else "")
            + "); trying previous list fallback."
        )
        fallback = fallback_previous_constituents()
        if fallback is None:
            raise RuntimeError(
                "Nasdaq API unreachable and no usable previous "
                "constituent list; refusing to guess."
            ) from last_exc
        constituents = fallback
        CONSTITUENT_SOURCE = (
            "Previous output constituent list + announced changes "
            "(Nasdaq API unreachable)"
        )

    constituents = apply_announced_changes(constituents)

    if not (95 <= len(constituents) <= 110):
        raise RuntimeError(
            f"Unexpected Nasdaq-100 constituent count: {len(constituents)}. "
            "Refusing to write potentially incorrect data."
        )

    print(f"Constituent securities: {len(constituents)}")
    return constituents


def download_prices(tickers):
    print(f"Downloading {len(tickers)} tickers from Yahoo Finance...")

    all_data = {}

    for start in range(0, len(tickers), BATCH_SIZE):
        batch = tickers[start:start + BATCH_SIZE]

        print(
            f"Batch {start + 1}-"
            f"{min(start + BATCH_SIZE, len(tickers))}"
        )

        try:
            data = yf.download(
                tickers=batch,
                period=DOWNLOAD_PERIOD,
                interval="1d",
                auto_adjust=True,
                progress=False,
                threads=True,
                group_by="ticker",
                timeout=30,
            )

            if data is None or data.empty:
                print("  No data returned")
                continue

            if isinstance(data.columns, pd.MultiIndex):
                for ticker in batch:
                    try:
                        if ticker not in data.columns.get_level_values(0):
                            continue

                        df = data[ticker]

                        if "Close" not in df.columns:
                            continue

                        close = (
                            pd.to_numeric(
                                df["Close"],
                                errors="coerce",
                            )
                            .dropna()
                        )

                        if len(close) >= MIN_REQUIRED_DAYS:
                            all_data[ticker] = close.tolist()

                    except Exception as exc:
                        print(f"  {ticker}: {exc}")

            else:
                ticker = batch[0]

                if "Close" in data.columns:
                    close = (
                        pd.to_numeric(
                            data["Close"],
                            errors="coerce",
                        )
                        .dropna()
                    )

                    if len(close) >= MIN_REQUIRED_DAYS:
                        all_data[ticker] = close.tolist()

        except Exception as exc:
            print(f"  Batch error: {exc}")

        time.sleep(2)

    return all_data


def main():
    print("=" * 60)
    print("Nasdaq-100 90D Volatility Update")
    print("=" * 60)

    constituents = download_official_constituents()
    sector_map = load_sector_map()

    # Resolve sectors for newly added constituents (e.g. after an index
    # reconstitution) from Yahoo Finance before giving up, so one unmapped
    # ticker cannot freeze the entire update. Still fail rather than
    # publish null/unknown sector values if the fallback also misses.
    for row in constituents:
        ticker = row["ticker"]
        if sector_map.get(ticker) not in VALID_GICS_SECTORS:
            fallback = fetch_sector_fallback(row["yahoo_ticker"])
            if fallback:
                sector_map[ticker] = fallback
    # A single constituent with no verifiable sector must not freeze the
    # whole pool, and its sector must not be guessed: exclude just that
    # name, log it, and record it in meta. Only fail if so many are
    # missing that the list itself is suspect.
    missing_sector = [
        row["ticker"] for row in constituents
        if sector_map.get(row["ticker"]) not in VALID_GICS_SECTORS
    ]
    if missing_sector:
        print(
            "WARNING: excluding constituents with no verifiable GICS "
            "sector (add to NON_SP500_SECTOR_OVERRIDES): "
            + ", ".join(missing_sector)
        )
        constituents = [
            row for row in constituents
            if row["ticker"] not in missing_sector
        ]
        if len(constituents) < 95:
            raise RuntimeError(
                "Too many constituents missing sector mapping: "
                + ", ".join(missing_sector)
            )

    tickers = [row["yahoo_ticker"] for row in constituents]

    price_data = download_prices(tickers)

    print(f"Successful price series: {len(price_data)}")

    results = []

    for row in constituents:
        original_symbol = str(row["ticker"])
        ticker = str(row["yahoo_ticker"])
        prices = price_data.get(ticker)

        record = {
            "ticker": original_symbol,
            "yahoo_ticker": ticker,
            "company": str(row["company"]),
            "sector": sector_map[original_symbol],
            "price": None,
            "vol_90d": None,
            "vol_60d": None,
            "vol_30d": None,
            "vol_20d": None,
            "return_90d": None,
            "max_drawdown_90d": None,
            "vol_ratio_20d_90d": None,
            "valid": False,
            "price_days": 0,
        }

        if prices is None:
            results.append(record)
            continue

        prices = [
            float(x)
            for x in prices
            if x is not None and float(x) > 0
        ]

        record["price_days"] = len(prices)

        if len(prices) < MIN_REQUIRED_DAYS:
            results.append(record)
            continue

        record["price"] = prices[-1]

        record["vol_90d"] = annualized_volatility(prices, 90)
        record["vol_60d"] = annualized_volatility(prices, 60)
        record["vol_30d"] = annualized_volatility(prices, 30)
        record["vol_20d"] = annualized_volatility(prices, 20)

        record["return_90d"] = period_return(prices, 90)

        recent_90 = prices[-91:]
        record["max_drawdown_90d"] = max_drawdown(recent_90)

        if (
            record["vol_20d"] is not None
            and record["vol_90d"] is not None
            and record["vol_90d"] > 0
        ):
            record["vol_ratio_20d_90d"] = (
                record["vol_20d"] / record["vol_90d"]
            )

        if record["vol_90d"] is not None:
            record["valid"] = True

        results.append(record)

    invalid_sectors = [
        r["ticker"] for r in results
        if r.get("sector") not in VALID_GICS_SECTORS
    ]
    if invalid_sectors:
        raise RuntimeError(
            "Invalid GICS sector values remain: " + ", ".join(invalid_sectors)
        )

    valid_records = [r for r in results if r["valid"]]

    vols = [
        r["vol_90d"]
        for r in valid_records
        if r["vol_90d"] is not None
    ]

    returns = [
        r["return_90d"]
        for r in valid_records
        if r["return_90d"] is not None
    ]

    if vols:
        average_vol = float(sum(vols) / len(vols))
        median_vol = float(pd.Series(vols).median())
        max_vol = float(max(vols))
        min_vol = float(min(vols))
    else:
        average_vol = None
        median_vol = None
        max_vol = None
        min_vol = None

    if returns:
        median_return = float(pd.Series(returns).median())
        positive = sum(1 for x in returns if x > 0)
        negative = sum(1 for x in returns if x < 0)
    else:
        median_return = None
        positive = 0
        negative = 0

    valid_count = len(valid_records)

    # Never overwrite good data with a mostly-empty file (e.g. Yahoo
    # outage): a handful of invalid names is normal, half the pool is not.
    if results and valid_count < len(results) * 0.5:
        raise RuntimeError(
            f"Only {valid_count}/{len(results)} valid price series; "
            "refusing to overwrite previous data."
        )

    data_quality = {
        "constituent_count": len(results),
        "valid_count": valid_count,
        "missing_count": len(results) - valid_count,
        "coverage": (
            valid_count / len(results)
            if results
            else 0
        ),
    }

    output = {
        "meta": {
            "title": "Nasdaq-100 90D Historical Volatility",
            "index": "NDX",
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "calculation": "std(log(Pt/Pt-1)) * sqrt(252)",
            "windows": [90, 60, 30, 20],
            "price_source": "Yahoo Finance historical daily data",
            "constituent_source": CONSTITUENT_SOURCE,
            "excluded_missing_sector": missing_sector,
            "constituent_url": CONSTITUENTS_URL,
            "official_weighting_page": OFFICIAL_WEIGHTING_URL,
            "data_type": "actual",
            "demo_data": False,
        },
        "summary": {
            "constituents": len(results),
            "valid": valid_count,
            "average_vol_90d": average_vol,
            "median_vol_90d": median_vol,
            "max_vol_90d": max_vol,
            "min_vol_90d": min_vol,
            "median_return_90d": median_return,
            "positive_90d": positive,
            "negative_90d": negative,
        },
        "data_quality": data_quality,
        "stocks": results,
    }

    os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(
            output,
            f,
            ensure_ascii=False,
            indent=2,
        )

    print("=" * 60)
    print(f"Saved: {OUTPUT_FILE}")
    print(f"Valid stocks: {valid_count}/{len(results)}")
    print("=" * 60)


if __name__ == "__main__":
    main()
