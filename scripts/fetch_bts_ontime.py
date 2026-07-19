"""Download monthly BTS On-Time Performance ZIP files with retrieval manifests.

Default: the trailing 12 published months ending at --latest-year/--latest-month.
Explicit months are also supported:

  python scripts/fetch_bts_ontime.py --latest-year 2026 --latest-month 5
  python scripts/fetch_bts_ontime.py --year 2025 --months 1 2 3

BTS may revise file naming or publication availability; failures are surfaced and never
replaced with synthetic data. Existing files are kept unless --force is passed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import requests

TEMPLATE = (
    "https://transtats.bts.gov/PREZIP/"
    "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{year}_{month}.zip"
)


def trailing_months(latest_year: int, latest_month: int, count: int) -> list[tuple[int, int]]:
    months: list[tuple[int, int]] = []
    year, month = latest_year, latest_month
    for _ in range(count):
        months.append((year, month))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return sorted(months)


def download(year: int, month: int, output_dir: Path, *, force: bool = False) -> Path:
    url = TEMPLATE.format(year=year, month=month)
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"on_time_{year}_{month:02d}.zip"
    if target.exists() and not force:
        print(f"Kept existing {target}")
        return target
    response = requests.get(url, timeout=600)
    response.raise_for_status()
    if not response.content.startswith(b"PK"):
        raise RuntimeError(f"BTS response for {year}-{month:02d} was not a ZIP file")
    target.write_bytes(response.content)
    manifest = {
        "source": "BTS On-Time Reporting Carrier On-Time Performance (1987-present)",
        "url": url,
        "year": year,
        "month": month,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "bytes": len(response.content),
        "sha256": hashlib.sha256(response.content).hexdigest(),
    }
    target.with_suffix(".meta.json").write_text(json.dumps(manifest, indent=2))
    print(f"Wrote {len(response.content):,} bytes to {target}")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int)
    parser.add_argument("--months", type=int, nargs="+")
    parser.add_argument("--latest-year", type=int, default=2026)
    parser.add_argument("--latest-month", type=int, default=5)
    parser.add_argument("--count", type=int, default=12)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=Path("data/raw/bts/on_time"))
    args = parser.parse_args()
    if args.year and args.months:
        pairs = [(args.year, month) for month in args.months]
    else:
        pairs = trailing_months(args.latest_year, args.latest_month, args.count)
    for pair_year, pair_month in pairs:
        download(pair_year, pair_month, args.output_dir, force=args.force)
