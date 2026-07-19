"""Download OSM/Overpass ski-resort evidence: named ski areas and aerialway lift locations.

Source: OpenStreetMap via the Overpass API. This is a community-maintained source, not an
official government dataset, so it flows through the pipeline as lower source-quality evidence
(see docs/data-sources.md "Ski Data" and docs/scoring-methodology.md "Confidence" source-quality
anchors). Two queries against the public Overpass mirror:

- landuse=winter_sports ways/relations/nodes with a name tag (ski-area locations);
- aerialway=* lift features (chair lifts, gondolas, cable cars, drag lifts, magic carpets, rope
  tows), used downstream as a lift-count capacity proxy -- not skier-visit or revenue data.

Raw JSON responses are retained under data/raw/osm_ski/ with manifests. OSM tagging of U.S. ski
areas is inconsistent (many large resorts are mapped without a `sport=skiing` tag, some named
features are sub-areas rather than whole resorts), so coverage is inherently partial; this is
disclosed downstream rather than papered over.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import requests

OVERPASS_URL = "https://lz4.overpass-api.de/api/interpreter"

SKI_AREA_QUERY = """
[out:json][timeout:120];
area["ISO3166-1"="US"][admin_level=2]->.us;
nwr(area.us)[landuse=winter_sports][name];
out center tags;
"""

AERIALWAY_QUERY = """
[out:json][timeout:120];
area["ISO3166-1"="US"][admin_level=2]->.us;
nwr(area.us)[aerialway~"^(chair_lift|gondola|cable_car|drag_lift|t-bar|j-bar|platter|magic_carpet|rope_tow)$"]["sport"!~"water_ski|wakeboard"];
out center tags;
"""
# The sport exclusion matters: OSM tags cable wakeboard-park tow lines (common at warm-climate
# parks, e.g. "Ski Rixen" operators) with the same aerialway=drag_lift value as a snow drag lift,
# distinguished only by sport=water_ski/wakeboarding -- without this filter, warm-climate airports
# near a cable wakeboard park would incorrectly show ski-lift evidence.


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
    session.headers.update({"User-Agent": "airport-investment-agent/1.0 (dataset build script)"})
    output_dir.mkdir(parents=True, exist_ok=True)

    ski_areas_target = output_dir / "osm_ski_areas.json"
    if force or not ski_areas_target.exists():
        response = session.post(OVERPASS_URL, data={"data": SKI_AREA_QUERY}, timeout=180)
        response.raise_for_status()
        payload = response.json()
        elements = payload.get("elements", [])
        if len(elements) < 50:
            raise RuntimeError(f"OSM ski-area response looks incomplete: {len(elements)} elements")
        _write(ski_areas_target, response.content, "OpenStreetMap Overpass API: landuse=winter_sports areas (US)", response.url)
    else:
        print(f"Kept existing {ski_areas_target}")

    lifts_target = output_dir / "osm_aerialways.json"
    if force or not lifts_target.exists():
        response = session.post(OVERPASS_URL, data={"data": AERIALWAY_QUERY}, timeout=180)
        response.raise_for_status()
        payload = response.json()
        elements = payload.get("elements", [])
        if len(elements) < 500:
            raise RuntimeError(f"OSM aerialway response looks incomplete: {len(elements)} elements")
        _write(lifts_target, response.content, "OpenStreetMap Overpass API: aerialway lift features (US)", response.url)
    else:
        print(f"Kept existing {lifts_target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=Path("data/raw/osm_ski"))
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    fetch(args.output_dir, force=args.force)
