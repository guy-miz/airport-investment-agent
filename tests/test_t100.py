import duckdb
import pytest

from airport_agent.repository import AirportRepository
from airport_agent.tools import AirportTools, MetricsInput


@pytest.fixture()
def fixture_repo(tmp_path):
    """Repository over a minimal snapshot with hand-computed T-100 route rows."""
    db_path = tmp_path / "fixture.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE airport_route_annual (
            airport_code VARCHAR, dest_code VARCHAR, dest_country VARCHAR, year INTEGER,
            distance_miles DOUBLE, departures_total DOUBLE, departures_passenger DOUBLE,
            seats_passenger DOUBLE, passengers_passenger DOUBLE,
            is_international BOOLEAN, dataset_version VARCHAR
        )
        """
    )
    rows = [
        # 2024: 10 long-haul (3000mi) + 10 boundary (2500mi) + 30 short (1000mi) passenger departures,
        # plus an all-cargo route that must never enter passenger denominators.
        ("TST", "AAA", "US", 2024, 3000.0, 10.0, 10.0, 1500.0, 1200.0, False, "fixture-v1"),
        ("TST", "BBB", "US", 2024, 2500.0, 10.0, 10.0, 1500.0, 1100.0, False, "fixture-v1"),
        ("TST", "CCC", "US", 2024, 1000.0, 30.0, 30.0, 4500.0, 4000.0, False, "fixture-v1"),
        ("TST", "DDD", "JP", 2024, 4000.0, 25.0, 0.0, 0.0, 0.0, True, "fixture-v1"),
        # 2023: everything short-haul.
        ("TST", "CCC", "US", 2023, 1000.0, 20.0, 20.0, 3000.0, 2500.0, False, "fixture-v1"),
    ]
    con.executemany("INSERT INTO airport_route_annual VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    con.close()
    return AirportRepository(db_path)


def test_long_haul_share_matches_hand_computation(fixture_repo):
    share = fixture_repo.long_haul_share("TST")
    assert share is not None
    assert share["year"] == 2024
    assert share["numerator_departures"] == 20  # 3000mi + boundary 2500mi routes
    assert share["denominator_departures"] == 50
    assert share["share_pct"] == 40.0
    assert share["available_years"] == [2023, 2024]


def test_long_haul_threshold_override_is_deterministic(fixture_repo):
    assert fixture_repo.long_haul_share("TST", threshold_miles=3500)["share_pct"] == 0.0
    assert fixture_repo.long_haul_share("TST", threshold_miles=2600)["share_pct"] == 20.0
    assert fixture_repo.long_haul_share("TST", threshold_miles=900)["share_pct"] == 100.0


def test_long_haul_prior_year_and_unknown_airport(fixture_repo):
    prior = fixture_repo.long_haul_share("TST", year=2023)
    assert prior["share_pct"] == 0.0
    assert prior["denominator_departures"] == 20
    assert fixture_repo.long_haul_share("TST", year=2020) is None
    assert fixture_repo.long_haul_share("XXX") is None


def test_cargo_only_departures_never_enter_the_denominator(fixture_repo):
    share = fixture_repo.long_haul_share("TST")
    # 25 all-cargo departures to JP exist in departures_total but not the passenger basis.
    assert share["denominator_departures"] == 50


def test_faa_only_snapshot_reports_unavailable(tmp_path):
    db_path = tmp_path / "faa_only.duckdb"
    duckdb.connect(str(db_path)).close()
    repo = AirportRepository(db_path)
    assert repo.long_haul_share("ANC") is None
    assert repo.traffic_profile("ANC").empty


def test_packaged_snapshot_answers_anchorage_long_haul():
    tools = AirportTools(AirportRepository())
    output = tools.get_airport_metrics(
        MetricsInput(airport_codes=["ANC"], metrics=["long_haul_departure_share"], long_haul_threshold_miles=2500)
    )
    metric = output["result"]["airports"][0]["metrics"]["long_haul_departure_share"]
    assert metric["status"] == "calculated"
    assert 0 < metric["value"] < 100
    assert metric["numerator_departures"] <= metric["denominator_departures"]
    assert metric["threshold_miles"] == 2500
    assert metric["source_id"] == "BTS_T100_SEGMENT_2022_2025"

    lower_threshold = tools.get_airport_metrics(
        MetricsInput(airport_codes=["ANC"], metrics=["long_haul_departure_share"], long_haul_threshold_miles=1500)
    )["result"]["airports"][0]["metrics"]["long_haul_departure_share"]
    assert lower_threshold["value"] >= metric["value"]


def test_packaged_snapshot_international_share():
    tools = AirportTools(AirportRepository())
    output = tools.get_airport_metrics(
        MetricsInput(airport_codes=["SFO"], metrics=["international_departure_share"])
    )
    metric = output["result"]["airports"][0]["metrics"]["international_departure_share"]
    assert metric["status"] == "calculated"
    assert 0 < metric["value"] < 100
