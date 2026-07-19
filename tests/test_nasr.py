import duckdb
import pandas as pd

from airport_agent.repository import AirportRepository
from airport_agent.tools import AirportTools, MetricsInput
from scripts.build_snapshot import summarize_runways


def test_summarize_runways_counts_water_lanes_separately():
    runways = pd.DataFrame(
        [
            {"airport_code": "TST", "rwy_id": "09/27", "length_ft": 8000, "width_ft": 150, "surface_type": "ASPH"},
            {"airport_code": "TST", "rwy_id": "18/36", "length_ft": 6000, "width_ft": 100, "surface_type": "ASPH"},
            {"airport_code": "TST", "rwy_id": "07W/25W", "length_ft": 5000, "width_ft": 200, "surface_type": "WATER"},
            {"airport_code": "SEA1", "rwy_id": "01W/19W", "length_ft": 4000, "width_ft": 200, "surface_type": "WATER"},
        ]
    )
    summary = summarize_runways(runways, effective_date="2026-07-09", dataset_version="test-v1").set_index("airport_code")
    tst = summary.loc["TST"]
    assert tst["runway_count"] == 2
    assert tst["water_runway_count"] == 1
    assert tst["longest_runway_ft"] == 8000
    seaplane_base = summary.loc["SEA1"]
    assert seaplane_base["runway_count"] == 0  # water-only site has no land runways, not zero-by-fabrication
    assert seaplane_base["water_runway_count"] == 1


def test_packaged_snapshot_runway_counts_match_reality():
    repo = AirportRepository()
    assert repo.runway_profile("ANC")["runway_count"] == 3
    assert repo.runway_profile("LAX")["runway_count"] == 4
    assert repo.runway_profile("SNA")["runway_count"] == 2
    assert repo.runway_profile("LAX")["longest_runway_ft"] > 12000


def test_runway_metric_is_observed_with_as_of_date():
    tools = AirportTools(AirportRepository())
    output = tools.get_airport_metrics(MetricsInput(airport_codes=["ANC"], metrics=["runway_count", "longest_runway_ft"]))
    metrics = output["result"]["airports"][0]["metrics"]
    assert metrics["runway_count"]["value"] == 3
    assert metrics["runway_count"]["status"] == "observed"
    assert metrics["runway_count"]["as_of_date"] == "2026-07-09"
    assert metrics["longest_runway_ft"]["value"] == 12400
    assert metrics["runway_count"]["source_id"] == "FAA_NASR_APT"


def test_runway_profile_unavailable_without_layer(tmp_path):
    db_path = tmp_path / "faa_only.duckdb"
    duckdb.connect(str(db_path)).close()
    assert AirportRepository(db_path).runway_profile("ANC") is None
