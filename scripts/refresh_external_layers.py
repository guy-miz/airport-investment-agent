"""Index of the external-data connectors and their current implementation status.

This script makes no network calls. Each connector is implemented as a separate idempotent
script that retains its raw download plus a SHA-256 manifest; scripts/build_snapshot.py then
validates and aggregates them. Run the connectors you need, then rebuild the snapshot.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CONNECTORS = {
    "faa_enplanements": {
        "description": "FAA commercial-service enplanements 2022-2025",
        "script": "packaged workbooks under data/raw/faa/ (no fetch script; retained for reproducibility)",
        "raw": "data/raw/faa",
    },
    "bts_t100": {
        "description": "BTS T-100 Segment (All Carriers), domestic and international routes",
        "script": "python scripts/fetch_bts_t100.py --years 2022 2023 2024 2025",
        "raw": "data/raw/bts/t100",
    },
    "bts_ontime": {
        "description": "BTS On-Time Reporting Carrier performance, trailing 12 complete months",
        "script": "python scripts/fetch_bts_ontime.py --latest-year 2026 --latest-month 5 --count 12",
        "raw": "data/raw/bts/on_time",
    },
    "faa_nasr": {
        "description": "FAA NASR 28-day airport and runway inventory",
        "script": "python scripts/fetch_faa_nasr.py",
        "raw": "data/raw/faa_nasr",
    },
    "census_bea": {
        "description": "Census county population + Gazetteer centroids, BEA county GDP and personal income",
        "script": "python scripts/fetch_census_bea.py",
        "raw": "data/raw/census_bea",
    },
    "tourism": {
        "description": "NPS visitation and unit centroids, Census CBP NAICS-721 hospitality establishments",
        "script": "python scripts/fetch_tourism.py",
        "raw": "data/raw/tourism",
    },
    "osm_ski": {
        "description": "OpenStreetMap/Overpass ski areas and aerialway lifts (lower source-quality weight, partial U.S. coverage)",
        "script": "python scripts/fetch_osm_ski.py",
        "raw": "data/raw/osm_ski",
    },
    "verified_gates": {
        "description": "Verified active-gate counts from official airport documents",
        "script": "NOT IMPLEMENTED - Gate Pressure and Gate Expansion stay unavailable by design",
        "raw": None,
    },
}


def main() -> None:
    print("External data connectors\n")
    for key, meta in CONNECTORS.items():
        raw_path = ROOT / meta["raw"] if meta["raw"] else None
        if meta["raw"] is None:
            status = "not implemented"
        elif raw_path.exists() and any(raw_path.iterdir()):
            status = "raw data present"
        else:
            status = "implemented, raw data missing"
        print(f"[{status:>28}]  {key}")
        print(f"{'':32}{meta['description']}")
        print(f"{'':32}{meta['script']}")
        print()
    print("After refreshing any connector, run: python scripts/build_snapshot.py")
    print("build_snapshot.py fails loudly on validation errors and skips layers whose raw files are absent,")
    print("so the last validated snapshot is never overwritten by a partial or failed refresh.")


if __name__ == "__main__":
    main()
