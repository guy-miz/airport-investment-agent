"""Fetch the FAA NASR 28-day-cycle airport/runway CSV bundle (APT_CSV.zip).

Discovers the current cycle from the FAA NASR subscription page, downloads the APT CSV
bundle (airport base + runway inventory) and writes a retrieval manifest. The raw ZIP is
retained; scripts/build_snapshot.py validates and aggregates it. Failures are surfaced
loudly and never replaced with synthetic data.

Example:
  python scripts/fetch_faa_nasr.py
  python scripts/fetch_faa_nasr.py --effective-date 2026-07-09
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import requests

SUBSCRIPTION_URL = "https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/"
APT_TEMPLATE = "https://nfdc.faa.gov/webContent/28DaySub/extra/{dd}_{mon}_{yyyy}_APT_CSV.zip"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}


def current_cycle_dates(session: requests.Session) -> list[str]:
    page = session.get(SUBSCRIPTION_URL, timeout=60)
    page.raise_for_status()
    dates = re.findall(r"NASR_Subscription/(\d{4}-\d{2}-\d{2})", page.text)
    if not dates:
        raise RuntimeError("Could not discover NASR cycle dates from the subscription page")
    return sorted(set(dates))


def apt_csv_url(effective_date: str) -> str:
    stamp = datetime.strptime(effective_date, "%Y-%m-%d")
    return APT_TEMPLATE.format(dd=f"{stamp.day:02d}", mon=stamp.strftime("%b"), yyyy=stamp.year)


def fetch(effective_date: str | None, output_dir: Path) -> Path:
    session = requests.Session()
    session.headers.update(HEADERS)
    if effective_date is None:
        cycles = current_cycle_dates(session)
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        active = [d for d in cycles if d <= today]
        if not active:
            raise RuntimeError(f"No active NASR cycle found among {cycles}")
        effective_date = active[-1]
    url = apt_csv_url(effective_date)
    response = session.get(url, timeout=600)
    response.raise_for_status()
    if not response.content.startswith(b"PK"):
        raise RuntimeError(f"NASR response was not a ZIP file: {url}")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / "nasr_apt_csv.zip"
    target.write_bytes(response.content)
    manifest = {
        "source": "FAA NASR 28-day subscription, APT CSV bundle",
        "url": url,
        "effective_date": effective_date,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "bytes": len(response.content),
        "sha256": hashlib.sha256(response.content).hexdigest(),
    }
    target.with_suffix(".meta.json").write_text(json.dumps(manifest, indent=2))
    print(f"Wrote {len(response.content):,} bytes to {target} (effective {effective_date})")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--effective-date", type=str, default=None, help="Cycle date YYYY-MM-DD; default: latest active cycle")
    parser.add_argument("--output-dir", type=Path, default=Path("data/raw/faa_nasr"))
    args = parser.parse_args()
    fetch(args.effective_date, args.output_dir)
