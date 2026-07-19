"""Download county-level Census population, county centroids and BEA economic files.

Sources (all official bulk files, no API key required):
- Census Vintage 2025 county population estimates (2020-2025 totals).
- Census 2025 Gazetteer county internal points (centroids for catchment geometry).
- BEA CAGDP1 (county real GDP) and CAINC1 (county personal income and per-capita income).

Raw files are retained under data/raw/census_bea/ with manifests; scripts/build_snapshot.py
validates and aggregates them into 50 km airport catchments. Failures are surfaced loudly.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import requests

FILES = {
    "co-est2025-alldata.csv": (
        "https://www2.census.gov/programs-surveys/popest/datasets/2020-2025/counties/totals/co-est2025-alldata.csv",
        "Census Bureau Vintage 2025 county population estimates",
    ),
    "gaz_counties_national.zip": (
        "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/2025_Gaz_counties_national.zip",
        "Census Bureau 2025 Gazetteer county internal points",
    ),
    "CAGDP1.zip": (
        "https://apps.bea.gov/regional/zip/CAGDP1.zip",
        "BEA Regional CAGDP1 county real GDP",
    ),
    "CAINC1.zip": (
        "https://apps.bea.gov/regional/zip/CAINC1.zip",
        "BEA Regional CAINC1 county personal income summary",
    ),
}


def fetch(output_dir: Path, *, force: bool = False) -> None:
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    output_dir.mkdir(parents=True, exist_ok=True)
    for filename, (url, description) in FILES.items():
        target = output_dir / filename
        if target.exists() and not force:
            print(f"Kept existing {target}")
            continue
        response = session.get(url, timeout=600)
        response.raise_for_status()
        if filename.endswith(".zip") and not response.content.startswith(b"PK"):
            raise RuntimeError(f"{description}: response was not a ZIP file ({url})")
        if filename.endswith(".csv") and response.content[:1] not in (b"S", b"s"):  # SUMLEV header
            raise RuntimeError(f"{description}: response does not look like the expected CSV ({url})")
        target.write_bytes(response.content)
        manifest = {
            "source": description,
            "url": url,
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "bytes": len(response.content),
            "sha256": hashlib.sha256(response.content).hexdigest(),
        }
        target.with_suffix(target.suffix + ".meta.json").write_text(json.dumps(manifest, indent=2))
        print(f"Wrote {len(response.content):,} bytes to {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=Path("data/raw/census_bea"))
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    fetch(args.output_dir, force=args.force)
