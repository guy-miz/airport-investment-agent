import pytest

from airport_agent.models import ScenarioChange
from airport_agent.repository import AirportRepository
from airport_agent.scenario_engine import InvalidScenario, RawScenarioEngine
from airport_agent.tools import AirportTools, ScenarioToolInput


@pytest.fixture(scope="module")
def engine():
    return RawScenarioEngine(AirportRepository())


def simulate(engine, code, metric, operation, value):
    return engine.simulate(code, [ScenarioChange(metric=metric, operation=operation, value=value)])


def test_passenger_growth_raises_demand_and_terminal_pressure(engine):
    result = simulate(engine, "SFO", "annual_passengers", "increase_pct", 15)
    assert result.scenario.pillars.demand_momentum >= result.baseline.pillars.demand_momentum
    assert result.scenario.pillars.terminal_pressure >= result.baseline.pillars.terminal_pressure
    assert result.scenario.pillars.operational_friction == result.baseline.pillars.operational_friction
    assert result.scenario.pillars.market_potential == result.baseline.pillars.market_potential
    assert "operational_friction" not in result.changed_pillars
    assert result.scenario.existing_unmet_demand_index >= result.baseline.existing_unmet_demand_index


def test_seat_capacity_growth_relieves_terminal_pressure(engine):
    result = simulate(engine, "SFO", "seat_capacity", "increase_pct", 20)
    assert result.scenario.pillars.terminal_pressure <= result.baseline.pillars.terminal_pressure
    assert result.scenario.pillars.demand_momentum == result.baseline.pillars.demand_momentum


def test_delay_reduction_lowers_operational_friction(engine):
    result = simulate(engine, "LAX", "delays", "decrease_pct", 20)
    assert result.scenario.pillars.operational_friction <= result.baseline.pillars.operational_friction
    assert any("delayed-flight rate" in item for item in result.assumption_log)


def test_long_haul_increase_raises_international_potential(engine):
    result = simulate(engine, "ANC", "long_haul_share_pct", "increase_pct", 50)
    assert result.scenario.pillars.international_potential >= result.baseline.pillars.international_potential


def test_baseline_is_immutable_across_runs(engine):
    first = simulate(engine, "SFO", "annual_passengers", "increase_pct", 15)
    second = simulate(engine, "SFO", "annual_passengers", "increase_pct", 15)
    assert first.baseline.model_dump() == second.baseline.model_dump()
    assert first.scenario.model_dump()["pillars"] == second.scenario.model_dump()["pillars"]


def test_gate_scenarios_are_refused_with_reason(engine):
    with pytest.raises(InvalidScenario, match="verified active-gate"):
        simulate(engine, "SFO", "active_gates", "add", 5)


def test_tourism_scenarios_are_refused(engine):
    with pytest.raises(InvalidScenario, match="tourism layer|tourism"):
        simulate(engine, "SFO", "tourism_demand", "increase_pct", 10)


def test_unsupported_metric_and_invalid_values(engine):
    with pytest.raises(InvalidScenario, match="Unsupported scenario metric"):
        simulate(engine, "SFO", "coffee_quality", "set", 100)
    with pytest.raises(InvalidScenario, match="negative"):
        simulate(engine, "SFO", "annual_passengers", "decrease_pct", 150)
    with pytest.raises(InvalidScenario, match="exceed 100"):
        simulate(engine, "ANC", "long_haul_share_pct", "set", 120)


def test_tool_wraps_engine_and_reports_errors():
    tools = AirportTools(AirportRepository())
    ok = tools.simulate_investment_scenario(
        ScenarioToolInput(airport_code="SFO", changes=[{"metric": "annual_passengers", "operation": "increase_pct", "value": 15}])
    )
    assert ok["status"] == "success"
    assert ok["result"]["score_delta"] is not None
    assert ok["result"]["changed_pillars"]
    bad = tools.simulate_investment_scenario(
        ScenarioToolInput(airport_code="SFO", changes=[{"metric": "active_gates", "operation": "add", "value": 5}])
    )
    assert bad["status"] == "error"
    assert bad["error"] == "INVALID_SCENARIO"
