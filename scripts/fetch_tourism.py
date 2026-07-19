"""Download tourism evidence layers: NPS visitation, NPS unit centroids and Census CBP hospitality.

Sources (all official, keyless):
- NPS IRMA visitation statistics service (monthly recreation visitors per unit).
- NPS Land Resources Division boundary centroids (unit locations).
- Census County Business Patterns county files for NAICS 721 (accommodation) establishments,
  2020 and 2023, used as a hospitality concentration proxy (not rooms or occupancy).

Raw responses are retained under data/raw/tourism/ with manifests. Failures are surfaced loudly.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import requests

IRMA_URL = "https://irmaservices.nps.gov/v3/rest/stats/visitation"
CENTROID_URL = (
    "https://services1.arcgis.com/fBc8EJBxQRMcHlei/arcgis/rest/services/"
    "NPS_Land_Resources_Division_Boundary_and_Tract_Data_Service/FeatureServer/0/query"
)
CBP_URLS = {
    "cbp20co.zip": "https://www2.census.gov/programs-surveys/cbp/datasets/2020/cbp20co.zip",
    "cbp23co.zip": "https://www2.census.gov/programs-surveys/cbp/datasets/2023/cbp23co.zip",
}
START_YEAR, END_YEAR = 2022, 2025


def _write(target: Path, content: bytes, source: str, url: str) -> None:
    target.write_bytes(content)
    manifest = {
        "source": source,
        "url": url,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }
    target.with_suffix(target.suffix + ".meta.json").write_text(json.dumps(manifest, indent=2))
    print(f"Wrote {len(content):,} bytes to {target}")


def fetch(output_dir: Path, *, force: bool = False) -> None:
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    output_dir.mkdir(parents=True, exist_ok=True)

    visitation_target = output_dir / "nps_visitation.json"
    if force or not visitation_target.exists():
        response = session.get(
            IRMA_URL,
            params={"startMonth": 1, "startYear": START_YEAR, "endMonth": 12, "endYear": END_YEAR},
            headers={"Accept": "application/json"},
            timeout=300,
        )
        response.raise_for_status()
        records = response.json()
        if not isinstance(records, list) or len(records) < 5000:
            raise RuntimeError(f"NPS visitation response looks incomplete: {len(records) if isinstance(records, list) else type(records)}")
        _write(visitation_target, response.content, "NPS IRMA visitation statistics", response.url)
    else:
        print(f"Kept existing {visitation_target}")

    centroid_target = output_dir / "nps_unit_centroids.json"
    if force or not centroid_target.exists():
        response = session.get(
            CENTROID_URL,
            params={
                "where": "1=1",
                "outFields": "UNIT_CODE,UNIT_NAME,UNIT_TYPE,STATE",
                "returnGeometry": "true",
                "outSR": 4326,
                "f": "json",
            },
            timeout=300,
        )
        response.raise_for_status()
        payload = response.json()
        if "error" in payload or len(payload.get("features", [])) < 300:
            raise RuntimeError(f"NPS centroid response looks incomplete: {str(payload)[:200]}")
        _write(centroid_target, response.content, "NPS Land Resources Division boundary centroids", response.url)
    else:
        print(f"Kept existing {centroid_target}")

    for filename, url in CBP_URLS.items():
        target = output_dir / filename
        if target.exists() and not force:
            print(f"Kept existing {target}")
            continue
        response = session.get(url, timeout=600)
        response.raise_for_status()
        if not response.content.startswith(b"PK"):
            raise RuntimeError(f"CBP response was not a ZIP file: {url}")
        _write(target, response.content, f"Census County Business Patterns {filename[3:5]} county file", url)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=Path("data/raw/tourism"))
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    fetch(args.output_dir, force=args.force)
