from __future__ import annotations

from dataclasses import dataclass

from .models import PillarScore


@dataclass(frozen=True)
class PillarSpec:
    name: str
    weights: dict[str, float]
    core_metrics: frozenset[str] = frozenset()
    minimum_coverage: float = 0.60


PILLAR_SPECS = {
    "demand_momentum": PillarSpec(
        "demand_momentum",
        {
            "passenger_growth_score": 0.45,
            "departure_growth_score": 0.20,
            "population_growth_score": 0.20,
            "tourism_growth_score": 0.15,
        },
        frozenset({"passenger_growth_score"}),
        0.65,
    ),
    "terminal_pressure": PillarSpec(
        "terminal_pressure",
        {
            "terminal_throughput_scale": 0.25,
            "passengers_per_terminal": 0.25,
            "capacity_growth_gap": 0.30,
            "load_factor_score": 0.20,
        },
        frozenset({"capacity_growth_gap"}),
        0.60,
    ),
    "gate_pressure": PillarSpec(
        "gate_pressure",
        {
            "passengers_per_gate": 0.45,
            "departures_per_gate": 0.35,
            "passengers_per_gate_growth": 0.20,
        },
        frozenset({"passengers_per_gate", "departures_per_gate"}),
        0.80,
    ),
    "airfield_pressure": PillarSpec(
        "airfield_pressure",
        {
            "operations_per_runway": 0.45,
            "taxi_out_pressure": 0.30,
            "nas_delay_pressure": 0.25,
        },
        frozenset({"operations_per_runway"}),
        0.70,
    ),
    "operational_friction": PillarSpec(
        "operational_friction",
        {
            "delayed_flight_rate": 0.40,
            "avg_departure_delay": 0.30,
            "cancellation_rate": 0.20,
            "diversion_rate": 0.10,
        },
        frozenset({"delayed_flight_rate"}),
        0.60,
    ),
    "market_potential": PillarSpec(
        "market_potential",
        {
            "catchment_population": 0.25,
            "catchment_gdp": 0.20,
            "personal_income_per_capita": 0.30,
            "real_gdp_growth": 0.15,
            "employment_growth": 0.10,
        },
        frozenset({"catchment_population"}),
        0.60,
    ),
    "tourism_access_gap": PillarSpec(
        "tourism_access_gap",
        {
            "visits_per_available_seat": 0.35,
            "major_hub_distance": 0.25,
            "destination_scarcity": 0.20,
            "hospitality_ski_capacity_gap": 0.20,
        },
        frozenset(),
        0.60,
    ),
    "international_potential": PillarSpec(
        "international_potential",
        {
            "international_departure_share": 0.35,
            "long_haul_departure_share": 0.25,
            "international_passenger_growth": 0.25,
            "direct_international_destinations": 0.15,
        },
        frozenset({"international_departure_share"}),
        0.60,
    ),
}


def calculate_pillar_score(spec: PillarSpec, metric_scores: dict[str, float | None]) -> PillarScore:
    missing_core = [name for name in spec.core_metrics if metric_scores.get(name) is None]
    available = {
        name: value
        for name, value in metric_scores.items()
        if name in spec.weights and value is not None
    }
    available_weight = sum(spec.weights[name] for name in available)
    missing = [name for name in spec.weights if metric_scores.get(name) is None]
    if missing_core or available_weight < spec.minimum_coverage:
        notes = []
        if missing_core:
            notes.append(f"Missing core metrics: {', '.join(sorted(missing_core))}")
        if available_weight < spec.minimum_coverage:
            notes.append(
                f"Available planned weight {available_weight:.0%} is below the {spec.minimum_coverage:.0%} minimum."
            )
        return PillarScore(
            name=spec.name,
            score=None,
            coverage=available_weight,
            status="unavailable",
            missing_metrics=missing,
            notes=notes,
        )
    effective_weights = {name: spec.weights[name] / available_weight for name in available}
    contributions = {name: float(available[name]) * weight for name, weight in effective_weights.items()}
    score = round(sum(contributions.values()), 2)
    return PillarScore(
        name=spec.name,
        score=max(0.0, min(100.0, score)),
        coverage=available_weight,
        status="calculated",
        missing_metrics=missing,
        effective_weights=effective_weights,
        contributions=contributions,
    )
