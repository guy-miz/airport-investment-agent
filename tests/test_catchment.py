import pandas as pd

from airport_agent.repository import AirportRepository
from airport_agent.tools import AirportTools, MetricsInput
from scripts.build_snapshot import aggregate_catchments


def test_aggregate_catchments_hand_computed():
    coords = pd.DataFrame(
        [
            {"airport_code": "CTY", "lat": 40.0, "lon": -75.0},
            {"airport_code": "RMT", "lat": 45.0, "lon": -110.0},  # no county within 50 km
        ]
    )
    counties = pd.DataFrame(
        [
            # ~0 km and ~28 km from CTY; the third is far away but nearest to RMT.
            {"geoid": "10001", "lat": 40.0, "lon": -75.0, "pop_2022": 100_000, "pop_2024": 105_000, "pop_2025": 110_000,
             "real_gdp_2021": 1_000_000, "real_gdp_2024": 1_100_000, "pcpi_2024": 60_000},
            {"geoid": "10002", "lat": 40.25, "lon": -75.0, "pop_2022": 50_000, "pop_2024": 50_000, "pop_2025": 40_000,
             "real_gdp_2021": 400_000, "real_gdp_2024": 500_000, "pcpi_2024": 40_000},
            {"geoid": "30001", "lat": 44.0, "lon": -111.0, "pop_2022": 10_000, "pop_2024": 10_000, "pop_2025": 12_000,
             "real_gdp_2021": 90_000, "real_gdp_2024": 90_000, "pcpi_2024": 50_000},
        ]
    )
    result = aggregate_catchments(coords, counties, radius_km=50.0).set_index("airport_code")

    city = result.loc["CTY"]
    assert city["counties_included"] == 2
    assert city["catchment_method"] == "counties_within_50km"
    assert city["catchment_population_2025"] == 150_000
    assert city["population_growth_abs_3y"] == 0.0  # 150k -> 150k
    expected_income = (60_000 * 105_000 + 40_000 * 50_000) / 155_000
    assert abs(city["income_per_capita_2024"] - expected_income) < 1e-6
    expected_gdp_growth = (1_600_000 / 1_400_000) ** (1 / 3) - 1
    assert abs(city["real_gdp_growth_3y_pct"] - expected_gdp_growth) < 1e-9

    remote = result.loc["RMT"]
    assert remote["catchment_method"] == "nearest_county_fallback"
    assert remote["counties_included"] == 1
    assert remote["catchment_population_2025"] == 12_000


def test_packaged_snapshot_market_potential_is_real():
    repo = AirportRepository()
    rows = repo.pillar_features(airport_codes=["BOS", "SFO", "LAX"])
    assert not rows.empty
    assert rows["market_potential"].notna().all()


def test_catchment_population_metric_is_estimated_not_observed():
    tools = AirportTools(AirportRepository())
    output = tools.get_airport_metrics(MetricsInput(airport_codes=["BOS"], metrics=["catchment_population"]))
    metric = output["result"]["airports"][0]["metrics"]["catchment_population"]
    assert metric["status"] == "estimated"
    assert metric["value"] > 1_000_000  # Boston area
    assert "50 km" in metric["definition"]
