import pytest

from airport_agent.models import AirportPillars, RecommendationType
from airport_agent.repository import AirportRepository
from airport_agent.scoring import calculate_investment_scores
from airport_agent.scoring_service import score_pillar_row
from airport_agent.sensitivity import analyze_sensitivity, parameterized_investment_scores
from airport_agent.tools import AirportTools, DiagnoseInput, ExplainInput


def _pillars(**kw):
    defaults = dict(
        airport_code="TST", peer_group="medium_hub", demand_momentum=70, terminal_pressure=65,
        gate_pressure=60, airfield_pressure=55, operational_friction=50, market_potential=60,
        tourism_access_gap=45, international_potential=50, external_demand=55, traffic_scale=60,
    )
    defaults.update(kw)
    return AirportPillars(**defaults)


def test_parameterized_scorer_matches_engine_at_baseline():
    for pillars in [
        _pillars(),
        _pillars(demand_momentum=90, terminal_pressure=90, gate_pressure=None),
        _pillars(operational_friction=92, airfield_pressure=88, demand_momentum=35),
        _pillars(market_potential=None, tourism_access_gap=None),
    ]:
        engine = {s.investment_type: s for s in calculate_investment_scores(pillars)}
        param = {s.investment_type: s for s in parameterized_investment_scores(pillars)}
        for inv_type in engine:
            assert engine[inv_type].eligible == param[inv_type].eligible
            if engine[inv_type].score is None:
                assert param[inv_type].score is None
            else:
                assert abs(engine[inv_type].score - param[inv_type].score) < 1e-9


def test_sensitivity_is_deterministic():
    pillars = _pillars()
    first = analyze_sensitivity(pillars).to_dict()
    second = analyze_sensitivity(pillars).to_dict()
    assert first == second


def test_sensitivity_reports_range_and_stability():
    result = analyze_sensitivity(_pillars(), iterations=200).to_dict()
    assert result["iterations"] == 200
    assert 0.0 <= result["recommendation_stability"] <= 1.0
    assert result["score_range"]["min"] <= result["score_range"]["max"]
    assert isinstance(result["is_sensitive"], bool)


def test_close_scores_are_flagged_sensitive():
    # Terminal and gate pillars near-equal produce a hybrid-prone, weight-sensitive recommendation.
    close = _pillars(demand_momentum=80, terminal_pressure=80, gate_pressure=80, market_potential=70, operational_friction=60)
    stable = _pillars(demand_momentum=30, terminal_pressure=20, gate_pressure=20, airfield_pressure=90, operational_friction=95, traffic_scale=85)
    assert analyze_sensitivity(stable).recommendation_stability >= analyze_sensitivity(close).recommendation_stability


def test_diagnose_includes_sensitivity_and_explain_reads_it():
    tools = AirportTools(AirportRepository())
    diag = tools.diagnose_airport_opportunity(DiagnoseInput(airport_code="SFO", focus="all"))
    sens = diag["result"]["sensitivity"]
    assert sens["iterations"] == 200
    assert "recommendation_stability" in sens

    explanation = tools.explain_analysis(
        ExplainInput(analysis_id=diag["analysis_id"], explanation_type="sensitivity")
    )["result"]["explanation"]
    assert explanation["explanation_type"] == "sensitivity"
    assert any(f["label"] == "recommendation_stability" for f in explanation["findings"])
