import io
import zipfile

import duckdb
import pandas as pd
import pytest

from airport_agent.repository import AirportRepository
from airport_agent.tools import AirportTools, CompareInput, MetricsInput
from scripts.build_snapshot import ONTIME_USECOLS, load_ontime_month


def _month_zip(tmp_path, rows):
    columns = ONTIME_USECOLS
    df = pd.DataFrame(rows, columns=columns)
    buffer = io.StringIO()
    df.to_csv(buffer, index=False)
    path = tmp_path / "on_time_2026_01.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("On_Time_Reporting_Carrier_On_Time_Performance_(1987_present)_2026_1.csv", buffer.getvalue())
    return path


def test_load_ontime_month_aggregates_hand_computed_values(tmp_path):
    rows = [
        # Year, Month, Origin, DepDel15, DepDelayMinutes, TaxiOut, Cancelled, Diverted,
        # CarrierDelay, WeatherDelay, NASDelay, SecurityDelay, LateAircraftDelay
        (2026, 1, "TST", 1.0, 30.0, 20.0, 0, 0, 5.0, 0.0, 10.0, 0.0, 0.0),
        (2026, 1, "TST", 0.0, 0.0, 10.0, 0, 0, None, None, None, None, None),
        (2026, 1, "TST", None, None, None, 1, 0, None, None, None, None, None),
        (2026, 1, "OTH", 0.0, 5.0, 8.0, 0, 1, None, None, None, None, None),
    ]
    aggregated = load_ontime_month(_month_zip(tmp_path, rows)).set_index("airport_code")
    tst = aggregated.loc["TST"]
    assert tst["flights_scheduled"] == 3
    assert tst["departures"] == 2  # cancelled flight has no departure record
    assert tst["delayed_15"] == 1
    assert tst["dep_delay_minutes"] == 30.0
    assert tst["taxi_out_minutes"] == 30.0
    assert tst["taxi_out_reported"] == 2
    assert tst["cancelled"] == 1
    assert tst["nas_delay_minutes"] == 10.0
    assert tst["cause_delay_minutes"] == 15.0
    oth = aggregated.loc["OTH"]
    assert oth["diverted"] == 1


def test_load_ontime_month_rejects_mixed_months(tmp_path):
    rows = [
        (2026, 1, "TST", 0.0, 0.0, 10.0, 0, 0, None, None, None, None, None),
        (2026, 2, "TST", 0.0, 0.0, 10.0, 0, 0, None, None, None, None, None),
    ]
    with pytest.raises(ValueError, match="mixes multiple months"):
        load_ontime_month(_month_zip(tmp_path, rows))


@pytest.fixture()
def congestion_fixture_repo(tmp_path):
    db_path = tmp_path / "congestion.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE airport_congestion_ttm AS
        SELECT * FROM (VALUES
            ('BIG', 12, 100000, 98000, 24500.0, 25.0, 22.5, 1.4, 0.2, 33.0,
             90.0, 88.0, 75.0, 60.0, 70.0, 'large_hub', '2025-06-01', '2026-05-31', 'fixture-ontime-v1'),
            ('SML', 12, 20000, 19800, 2970.0, 15.0, 12.0, 2.5, 0.1, 20.0,
             40.0, 35.0, 30.0, 80.0, 45.0, 'small_hub', '2025-06-01', '2026-05-31', 'fixture-ontime-v1')
        ) AS t(airport_code, months_covered, flights_scheduled, departures, delayed_15,
               delayed_flight_rate_pct, avg_departure_delay_min, cancellation_rate_pct,
               diversion_rate_pct, nas_delay_share_pct,
               delayed_rate_percentile, avg_delay_percentile, taxi_out_percentile,
               cancellation_percentile, nas_share_percentile,
               hub_category, period_start, period_end, dataset_version)
        """
    )
    con.execute("ALTER TABLE airport_congestion_ttm ADD COLUMN avg_taxi_out_min DOUBLE")
    con.execute("UPDATE airport_congestion_ttm SET avg_taxi_out_min = CASE airport_code WHEN 'BIG' THEN 21.3 ELSE 11.1 END")
    con.close()
    return AirportRepository(db_path)


def test_congestion_profile_returns_row_or_none(congestion_fixture_repo):
    profile = congestion_fixture_repo.congestion_profile("big")
    assert profile is not None
    assert profile["delayed_flight_rate_pct"] == 25.0
    assert profile["avg_taxi_out_min"] == 21.3
    assert congestion_fixture_repo.congestion_profile("XXX") is None


def test_congestion_profile_unavailable_without_layer(tmp_path):
    db_path = tmp_path / "faa_only.duckdb"
    duckdb.connect(str(db_path)).close()
    assert AirportRepository(db_path).congestion_profile("LAX") is None


def test_packaged_snapshot_compares_lax_sna_congestion():
    tools = AirportTools(AirportRepository())
    output = tools.compare_airports(CompareInput(airport_codes=["LAX", "SNA"], comparison_focus="congestion"))
    airports = {a["airport_code"]: a for a in output["result"]["airports"]}
    assert set(airports) == {"LAX", "SNA"}
    for entry in airports.values():
        congestion = entry["congestion"]
        assert congestion is not None
        assert congestion["months_covered"] == 12
        assert congestion["raw"]["avg_taxi_out_min"] > 0
        assert 0 <= congestion["raw"]["delayed_flight_rate_pct"] <= 100
        assert 0 <= congestion["peer_percentiles"]["taxi_out_percentile"] <= 100
    # LAX (large hub) and SNA (different hub category) must trigger the peer-group warning.
    assert any("hub categor" in warning for warning in output["warnings"])
    assert output["data_period"]["start"] < output["data_period"]["end"]


def test_packaged_snapshot_taxi_out_metric():
    tools = AirportTools(AirportRepository())
    output = tools.get_airport_metrics(MetricsInput(airport_codes=["LAX"], metrics=["avg_taxi_out_minutes"]))
    metric = output["result"]["airports"][0]["metrics"]["avg_taxi_out_minutes"]
    assert metric["status"] == "calculated"
    assert metric["value"] > 5
    assert metric["months_covered"] == 12
    assert metric["source_id"] == "BTS_ONTIME_TTM"


def test_demand_focus_still_returns_fallback_warning_for_unavailable_focus():
    tools = AirportTools(AirportRepository())
    output = tools.compare_airports(CompareInput(airport_codes=["LAX", "SNA"], comparison_focus="tourism"))
    assert output["missing_data"]
    assert all("congestion" not in a or a.get("congestion") is None for a in output["result"]["airports"])
