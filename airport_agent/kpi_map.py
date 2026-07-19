"""Single source of truth mapping pillar metric names to packaged KPI score columns.

Used by scripts/build_snapshot.py when precomputing `airport_pillars` and by the
raw-feature scenario engine when recalculating dependent KPIs. A None column means
the metric has no packaged evidence layer yet and must stay unavailable.
"""
from __future__ import annotations

PILLAR_METRIC_MAP: dict[str, dict[str, str | None]] = {
    "demand_momentum": {
        "passenger_growth_score": "passenger_growth_score",
        "departure_growth_score": "departure_growth_score",
        "population_growth_score": "population_growth_score",
        "tourism_growth_score": "tourism_growth_score",
    },
    "terminal_pressure": {
        "terminal_throughput_scale": "terminal_throughput_scale",
        "passengers_per_terminal": None,
        "capacity_growth_gap": "capacity_growth_gap",
        "load_factor_score": "load_factor_score",
    },
    "gate_pressure": {
        "passengers_per_gate": None,
        "departures_per_gate": None,
        "passengers_per_gate_growth": None,
    },
    "airfield_pressure": {
        "operations_per_runway": "operations_per_runway",
        "taxi_out_pressure": "taxi_out_pressure",
        "nas_delay_pressure": "nas_delay_pressure",
    },
    "operational_friction": {
        "delayed_flight_rate": "delayed_flight_rate",
        "avg_departure_delay": "avg_departure_delay",
        "cancellation_rate": "cancellation_rate",
        "diversion_rate": "diversion_rate",
    },
    "market_potential": {
        "catchment_population": "catchment_population",
        "catchment_gdp": "catchment_gdp",
        "personal_income_per_capita": "personal_income_per_capita",
        "real_gdp_growth": "real_gdp_growth",
        "employment_growth": None,
    },
    "tourism_access_gap": {
        "visits_per_available_seat": "visits_per_available_seat",
        "major_hub_distance": "major_hub_distance",
        "destination_scarcity": "destination_scarcity",
        "hospitality_ski_capacity_gap": "hospitality_ski_capacity_gap",
    },
    "international_potential": {
        "international_departure_share": "international_departure_share",
        "long_haul_departure_share": "long_haul_departure_share",
        "international_passenger_growth": "international_passenger_growth",
        "direct_international_destinations": "direct_international_destinations",
    },
}
