"""Fetch official BTS T-100 Segment (All Carriers) data, including international segments.

The BTS ArcGIS "T100_Domestic_Market_and_Segment_Data" layer is only an annual origin-airport
summary (no destination, distance or seats), so it cannot support long-haul or route metrics.
This script instead drives the official TranStats DL_SelectFields.aspx download form and saves
one reproducible raw ZIP per calendar year plus a retrieval manifest.

The script is intentionally separate from app runtime: it writes raw snapshots that
scripts/build_snapshot.py validates and aggregates before the application uses them.
Failures are surfaced loudly and never replaced with synthetic data.

Example:
  python scripts/fetch_bts_t100.py --years 2022 2023 2024 2025
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import requests

FORM_URL = "https://www.transtats.bts.gov/DL_SelectFields.aspx?gnoyr_VQ=FMG&QO_fu146_anzr=Nv4+Pn44vr45"
FIELDS = [
    "YEAR",
    "QUARTER",
    "MONTH",
    "ORIGIN",
    "ORIGIN_COUNTRY",
    "DEST",
    "DEST_COUNTRY",
    "DISTANCE",
    "DEPARTURES_PERFORMED",
    "DEPARTURES_SCHEDULED",
    "SEATS",
    "PASSENGERS",
    "CLASS",
    "UNIQUE_CARRIER",
]


def _hidden_field(html: str, name: str) -> str:
    match = re.search(rf'id="{name}" value="([^"]*)"', html)
    if not match:
        raise RuntimeError(f"TranStats form did not contain expected hidden field {name}")
    return match.group(1)


def fetch_year(year: int, output_dir: Path, *, timeout: int = 600) -> Path:
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    form = session.get(FORM_URL, timeout=120)
    form.raise_for_status()
    html = form.text
    year_options = re.findall(r'value="(\d{4})"', re.search(r"<select[^>]*cboYear.*?</select>", html, re.S).group(0))
    if str(year) not in year_options:
        raise RuntimeError(f"TranStats does not offer year {year}; offered range is {year_options[0]}–{year_options[-1]}")

    payload = {
        "__EVENTTARGET": "",
        "__EVENTARGUMENT": "",
        "__VIEWSTATE": _hidden_field(html, "__VIEWSTATE"),
        "__VIEWSTATEGENERATOR": _hidden_field(html, "__VIEWSTATEGENERATOR"),
        "__EVENTVALIDATION": _hidden_field(html, "__EVENTVALIDATION"),
        "chkDownloadZip": "on",
        "cboGeography": "All",
        "cboYear": str(year),
        "cboPeriod": "All",
        "btnDownload": "Download",
    }
    for field in FIELDS:
        payload[field] = "on"

    response = session.post(FORM_URL, data=payload, timeout=timeout)
    response.raise_for_status()
    if not response.content.startswith(b"PK"):
        raise RuntimeError(f"TranStats response for {year} was not a ZIP file (got {response.headers.get('Content-Type')})")

    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / f"t100_segment_all_carrier_{year}.zip"
    target.write_bytes(response.content)
    manifest = {
        "source": "BTS TranStats T-100 Segment (All Carriers), table 293",
        "form_url": FORM_URL,
        "year": year,
        "fields": FIELDS,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "bytes": len(response.content),
        "sha256": hashlib.sha256(response.content).hexdigest(),
        "server_filename": (response.headers.get("Content-Disposition") or "").split("filename=")[-1],
    }
    target.with_suffix(".meta.json").write_text(json.dumps(manifest, indent=2))
    print(f"Wrote {len(response.content):,} bytes to {target}")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--years", type=int, nargs="+", default=[2022, 2023, 2024, 2025])
    parser.add_argument("--output-dir", type=Path, default=Path("data/raw/bts/t100"))
    args = parser.parse_args()
    for fetch_target in args.years:
        fetch_year(fetch_target, args.output_dir)
