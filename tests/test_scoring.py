from __future__ import annotations

import pytest

from airport_agent.models import AirportPillars, RecommendationType, ScenarioChange, ScenarioInput
from airport_agent.scenario import simulate_pillar_scenario
from airport_agent.scoring import score_airport


def result_for(code: str, **kwargs):
    defaults = dict(
        airport_code=code,
        airport_name=code,
        peer_group="medium_hub",
        demand_momentum=50,
        terminal_pressure=50,
        gate_pressure=50,
        airfield_pressure=50,
        operational_friction=50,
        market_potential=50,
        tourism_access_gap=50,
        international_potential=50,
        external_demand=50,
        traffic_scale=50,
    )
    defaults.update(kwargs)
    return score_airport(AirportPillars(**defaults), coverage_score=88, freshness_score=90, source_quality_score=90, stability_score=85)


def get_type(result, investment_type):
    return next(s for s in result.investment_scores if s.investment_type == investment_type)


def test_terminal_and_gate_hybrid():
    result = result_for(
        "MGI",
        demand_momentum=88,
        terminal_pressure=90,
        gate_pressure=86,
        airfield_pressure=55,
        operational_friction=65,
        market_potential=82,
        international_potential=70,
        tourism_access_gap=25,
    )
    assert 83 <= get_type(result, RecommendationType.TERMINAL_EXPANSION).score <= 85
    assert 82 <= get_type(result, RecommendationType.GATE_EXPANSION).score <= 84
    assert result.recommendation.is_hybrid is True
    assert result.existing_unmet_demand_index > 80


def test_operational_optimization_without_demand_growth():
    result = result_for(
        "LCA",
        demand_momentum=35,
        terminal_pressure=30,
        gate_pressure=25,
        airfield_pressure=88,
        operational_friction=92,
        market_potential=65,
        international_potential=30,
        traffic_scale=85,
    )
    optimization = get_type(result, RecommendationType.OPERATIONAL_OPTIMIZATION)
    terminal = get_type(result, RecommendationType.TERMINAL_EXPANSION)
    assert optimization.score > 80
    assert terminal.score < 50
    assert result.recommendation.primary == RecommendationType.OPERATIONAL_OPTIMIZATION


def test_tourism_access_market():
    result = result_for(
        "MGR",
        demand_momentum=58,
        terminal_pressure=25,
        gate_pressure=None,
        airfield_pressure=30,
        operational_friction=20,
        market_potential=72,
        external_demand=90,
        tourism_access_gap=92,
        international_potential=25,
        traffic_scale=20,
    )
    regional = get_type(result, RecommendationType.REGIONAL_ACCESS)
    gate = get_type(result, RecommendationType.GATE_EXPANSION)
    assert regional.score > 80
    assert gate.eligible is False
    assert result.recommendation.primary == RecommendationType.REGIONAL_ACCESS
    assert result.regional_access_demand_index > 80


def test_growth_with_matching_capacity_is_only_watchlist():
    result = result_for(
        "BEA",
        demand_momentum=90,
        terminal_pressure=35,
        gate_pressure=30,
        airfield_pressure=40,
        operational_friction=25,
        market_potential=78,
        international_potential=30,
        tourism_access_gap=20,
        external_demand=40,
    )
    assert get_type(result, RecommendationType.TERMINAL_EXPANSION).score < 60
    assert result.raw_opportunity_score < 60
    assert result.recommendation.classification == "watchlist"


def test_missing_gate_data_does_not_become_zero():
    result = result_for(
        "IDA",
        demand_momentum=76,
        terminal_pressure=78,
        gate_pressure=None,
        airfield_pressure=50,
        operational_friction=58,
        market_potential=70,
        international_potential=60,
    )
    gate = get_type(result, RecommendationType.GATE_EXPANSION)
    assert gate.score is None
    assert gate.eligible is False
    assert get_type(result, RecommendationType.TERMINAL_EXPANSION).score > 65


def test_international_facilities_wins():
    result = result_for(
        "GGA",
        demand_momentum=82,
        terminal_pressure=70,
        gate_pressure=68,
        airfield_pressure=55,
        operational_friction=60,
        market_potential=88,
        international_potential=92,
        tourism_access_gap=25,
    )
    assert result.recommendation.primary == RecommendationType.INTERNATIONAL_FACILITIES
    assert get_type(result, RecommendationType.INTERNATIONAL_FACILITIES).score > 80


def test_scenario_changes_do_not_mutate_baseline():
    pillars = AirportPillars(
        airport_code="MGI",
        demand_momentum=88,
        terminal_pressure=90,
        gate_pressure=86,
        airfield_pressure=55,
        operational_friction=65,
        market_potential=82,
        international_potential=70,
        tourism_access_gap=25,
        external_demand=50,
        traffic_scale=80,
    )
    scenario = simulate_pillar_scenario(
        pillars,
        ScenarioInput(
            airport_code="MGI",
            changes=[
                ScenarioChange(metric="terminal_pressure", operation="set", value=70),
                ScenarioChange(metric="gate_pressure", operation="set", value=60),
                ScenarioChange(metric="operational_friction", operation="set", value=50),
            ],
        ),
    )
    assert pillars.gate_pressure == 86
    assert scenario.scenario.pillars.gate_pressure == 60
    assert scenario.scenario.raw_opportunity_score < scenario.baseline.raw_opportunity_score
    assert scenario.changed_pillars["gate_pressure"] == -26


def test_evidence_adjustment_penalizes_low_confidence():
    pillars = AirportPillars(
        airport_code="X",
        demand_momentum=90,
        terminal_pressure=90,
        gate_pressure=90,
        airfield_pressure=50,
        operational_friction=60,
        market_potential=80,
        international_potential=60,
        external_demand=50,
        tourism_access_gap=40,
        traffic_scale=80,
    )
    high = score_airport(pillars, coverage_score=100, freshness_score=100, source_quality_score=100, stability_score=100)
    low = score_airport(pillars, coverage_score=25, freshness_score=40, source_quality_score=50, stability_score=30)
    assert high.raw_opportunity_score == low.raw_opportunity_score
    assert high.evidence_adjusted_score > low.evidence_adjusted_score
