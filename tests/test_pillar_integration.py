from airport_agent.models import RecommendationType
from airport_agent.repository import AirportRepository
from airport_agent.scoring_service import rank_scored_airports, score_pillar_row
from airport_agent.tools import AirportTools, DiagnoseInput, RankInput


def make_tools() -> AirportTools:
    return AirportTools(AirportRepository())


def test_score_pillar_row_documents_missing_layers_and_blocks_types():
    row = {
        "airport_code": "TST",
        "airport_name": "Test Field",
        "peer_group": "medium_hub",
        "demand_momentum": 80.0,
        "terminal_pressure": 75.0,
        "gate_pressure": None,
        "airfield_pressure": 60.0,
        "operational_friction": 55.0,
        "market_potential": None,
        "tourism_access_gap": None,
        "international_potential": 40.0,
        "external_demand": None,
        "traffic_scale": 70.0,
        "available_pillars": 5,
        "coverage_score": 62.5,
        "dataset_version": "test-v1",
    }
    result = score_pillar_row(row)
    gate = next(s for s in result.investment_scores if s.investment_type == RecommendationType.GATE_EXPANSION)
    terminal = next(s for s in result.investment_scores if s.investment_type == RecommendationType.TERMINAL_EXPANSION)
    assert gate.eligible is False and gate.score is None
    assert terminal.eligible is False  # market_potential is a required component
    assert any("Census/BEA" in item for item in result.missing_data)
    assert any("verified active-gate" in item for item in result.missing_data)
    assert result.existing_unmet_demand_index is not None  # demand + two pressures exist
    assert result.confidence.score < 85  # partial coverage must depress confidence


def test_score_pillar_row_lowers_source_quality_for_ski_evidence():
    base_row = {
        "airport_code": "TST",
        "airport_name": "Test Field",
        "peer_group": "medium_hub",
        "demand_momentum": 80.0,
        "terminal_pressure": 75.0,
        "gate_pressure": None,
        "airfield_pressure": 60.0,
        "operational_friction": 55.0,
        "market_potential": 65.0,
        "tourism_access_gap": 70.0,
        "international_potential": 40.0,
        "external_demand": 50.0,
        "traffic_scale": 70.0,
        "available_pillars": 6,
        "coverage_score": 75.0,
        "dataset_version": "test-v1",
    }
    without_ski = score_pillar_row({**base_row, "ski_evidence_used": False})
    with_ski = score_pillar_row({**base_row, "ski_evidence_used": True})
    assert without_ski.confidence.source_quality_score == 90.0
    assert with_ski.confidence.source_quality_score == 60.0
    assert with_ski.confidence.score < without_ski.confidence.score
    assert any("OpenStreetMap" in reason for reason in with_ski.confidence.reasons)


def test_diagnose_sfo_returns_real_unmet_demand_proxy():
    tools = make_tools()
    output = tools.diagnose_airport_opportunity(DiagnoseInput(airport_code="SFO", focus="all"))
    result = output["result"]
    assert result["unmet_demand_index"] is not None
    assert 0 <= result["unmet_demand_index"] <= 100
    assert result["primary_constraint"] in {"terminal_pressure", "airfield_pressure", "gate_pressure"}
    assert result["pillars"]["gate_pressure"] is None
    assert result["pillars"]["market_potential"] is not None  # Census/BEA catchment layer is packaged
    assert result["pillars"]["tourism_access_gap"] is not None  # NPS/CBP tourism layer is packaged
    assert result["recommendation_type"] in {r.value for r in RecommendationType}
    assert 0 <= output["confidence"] <= 100
    assert any("proxy index" in warning for warning in output["warnings"])


def test_diagnose_is_deterministic():
    tools = make_tools()
    first = tools.diagnose_airport_opportunity(DiagnoseInput(airport_code="SFO", focus="all"))
    second = tools.diagnose_airport_opportunity(DiagnoseInput(airport_code="SFO", focus="all"))
    assert first["result"] == second["result"]


def test_terminal_ranking_is_real_with_catchment_layer():
    tools = make_tools()
    output = tools.rank_airports(RankInput(region="New England", investment_type="terminal_expansion", top_k=5))
    result = output["result"]
    assert result["ranking_type"].startswith("capacity-investment")
    ranking = result["ranking"]
    assert len(ranking) == 5
    scores = [row["evidence_adjusted_score"] for row in ranking]
    assert scores == sorted(scores, reverse=True)
    assert all(row["ranked_investment_type"] == "terminal_expansion" for row in ranking)
    # Airports lacking required pillar evidence must still be listed with reasons.
    assert result["excluded_airports"]
    assert all(item["reason"] for item in result["excluded_airports"])


def test_best_overall_ranking_is_real_and_sorted():
    tools = make_tools()
    output = tools.rank_airports(RankInput(region="New England", investment_type="best_overall", top_k=5))
    result = output["result"]
    assert result["ranking_type"].startswith("capacity-investment")
    ranking = result["ranking"]
    assert ranking
    scores = [row["evidence_adjusted_score"] for row in ranking]
    assert scores == sorted(scores, reverse=True)
    assert [row["rank"] for row in ranking] == list(range(1, len(ranking) + 1))
    for row in ranking:
        assert row["recommendation"] in {r.value for r in RecommendationType}
        assert 0 <= row["confidence"] <= 100


def test_minimum_confidence_excludes_everything_when_too_high():
    tools = make_tools()
    output = tools.rank_airports(
        RankInput(region="New England", investment_type="best_overall", top_k=5, minimum_confidence=99)
    )
    assert output["result"]["ranking"] == []


def test_rank_scored_airports_orders_by_adjusted_score():
    tools = make_tools()
    rows = tools.repo.pillar_features(state_codes=["MA", "CT"]).to_dict("records")
    results = [score_pillar_row(row) for row in rows]
    ranked = rank_scored_airports(results, investment_type="operational_optimization", top_k=3)
    assert ranked["requested_investment_type"] == "operational_optimization"
    if ranked["eligible"]:
        adjusted = [row["evidence_adjusted_score"] for row in ranked["eligible"]]
        assert adjusted == sorted(adjusted, reverse=True)
        assert all(row["ranked_investment_type"] == "operational_optimization" for row in ranked["eligible"])
