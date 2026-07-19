import pytest

from airport_agent.agent import AgentOrchestrator
from airport_agent.repository import AirportRepository
from airport_agent.tools import (
    AirportTools,
    DiagnoseInput,
    ExplainInput,
    RankInput,
    ScenarioToolInput,
)


@pytest.fixture()
def tools():
    return AirportTools(AirportRepository())


def _explain(tools, analysis_id, etype, **kw):
    return tools.explain_analysis(ExplainInput(analysis_id=analysis_id, explanation_type=etype, **kw))["result"]["explanation"]


def test_explain_unknown_analysis_id(tools):
    out = tools.explain_analysis(ExplainInput(analysis_id="does_not_exist", explanation_type="summary"))
    assert out["error"] == "ANALYSIS_NOT_FOUND"


def test_diagnose_score_breakdown_and_why_not(tools):
    diag = tools.diagnose_airport_opportunity(DiagnoseInput(airport_code="SFO", focus="all"))
    aid = diag["analysis_id"]

    breakdown = _explain(tools, aid, "score_breakdown")
    assert breakdown["explanation_type"] == "score_breakdown"
    assert len(breakdown["findings"]) == 6  # six investment types

    why_recommended = _explain(tools, aid, "why_recommended")
    assert "recommended" in why_recommended["headline"].lower()
    assert any(f["label"] == "winning_type" for f in why_recommended["findings"])

    why_not = _explain(tools, aid, "why_not", target_investment_type="gate_expansion")
    assert why_not["findings"]
    assert "gate_expansion" in why_not["findings"][0]["label"]
    assert "ineligible" in why_not["findings"][0]["detail"] or "below" in why_not["findings"][0]["detail"]


def test_why_not_without_target_lists_available_types(tools):
    diag = tools.diagnose_airport_opportunity(DiagnoseInput(airport_code="SFO", focus="all"))
    out = _explain(tools, diag["analysis_id"], "why_not")
    assert "target_investment_type" in out["headline"] or any(f["label"] == "available_types" for f in out["findings"])


def test_rank_why_ranked_uses_pillar_differences(tools):
    rank = tools.rank_airports(RankInput(region="New England", investment_type="best_overall", top_k=5))
    aid = rank["analysis_id"]
    order = [r["airport_code"] for r in rank["result"]["ranking"]]

    why = _explain(tools, aid, "why_ranked", target_airport=order[1])
    assert order[0] in why["headline"] and order[1] in why["headline"]
    assert any(f["label"] == "score_gap" for f in why["findings"])
    # at least one pillar-difference finding with a numeric delta
    assert any("delta" in f.get("values", {}) for f in why["findings"][1:])


def test_scenario_change_explanation(tools):
    scenario = tools.simulate_investment_scenario(
        ScenarioToolInput(airport_code="SFO", changes=[{"metric": "annual_passengers", "operation": "increase_pct", "value": 15}])
    )
    out = _explain(tools, scenario["analysis_id"], "scenario_change")
    assert any(f["label"] == "score_change" for f in out["findings"])
    assert any(f["label"] == "recommendation" for f in out["findings"])


def test_assumptions_and_missing_data_read_from_stored_envelope(tools):
    diag = tools.diagnose_airport_opportunity(DiagnoseInput(airport_code="SFO", focus="all"))
    missing = _explain(tools, diag["analysis_id"], "missing_data")
    assert missing["explanation_type"] == "missing_data"
    # SFO has gate pressure unavailable, so there is at least one missing-data item.
    assert len(missing["findings"]) >= 1


def test_sources_explanation_lists_packaged_sources(tools):
    rank = tools.rank_airports(RankInput(region="New England", investment_type="best_overall", top_k=3))
    sources = _explain(tools, rank["analysis_id"], "sources")
    ids = {f["label"] for f in sources["findings"]}
    assert "FAA_ENPLANEMENTS_2022_2025" in ids
    assert "BTS_T100_SEGMENT_2022_2025" in ids


def test_unsupported_explanation_type_is_reported(tools):
    diag = tools.diagnose_airport_opportunity(DiagnoseInput(airport_code="SFO", focus="all"))
    out = _explain(tools, diag["analysis_id"], "haiku")
    assert "Unsupported" in out["headline"]
    assert "summary" in out["supported"]


# ---------- session-state follow-ups (offline agent) ----------


@pytest.fixture()
def agent(monkeypatch, tools):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    return AgentOrchestrator(tools)


def test_compare_the_top_two_uses_prior_ranking(agent):
    agent.handle_message("Rank New England airports for terminal expansion")
    order = agent.session.last_ranking_order[:2]
    response = agent.handle_message("Compare the top two")
    assert response["tool_results"][0]["name"] == "compare_airports"
    compared = {a["airport_code"] for a in response["tool_results"][0]["output"]["result"]["airports"]}
    assert compared == set(order)


def test_why_second_ranked_lower_uses_stored_ranking(agent):
    agent.handle_message("Rank New England airports for best overall")
    response = agent.handle_message("Why did the second airport rank lower?")
    assert response["tool_results"][0]["name"] == "explain_analysis"
    assert response["tool_results"][0]["output"]["result"]["explanation"]["explanation_type"] == "why_ranked"


def test_apply_same_scenario_to_another_airport(agent):
    agent.handle_message("What if passenger demand at SFO grows by 15%?")
    assert agent.session.last_scenario_changes
    response = agent.handle_message("Apply the same scenario to BOS")
    output = response["tool_results"][0]["output"]
    assert output["result"]["airport_code"] == "BOS"
    assert output["result"]["changes"] == agent.session.last_scenario_changes


def test_why_not_alternative_uses_last_diagnosis(agent):
    agent.handle_message("What is the unmet demand in SFO and why?")
    response = agent.handle_message("Why not runway expansion?")
    output = response["tool_results"][0]["output"]
    assert output["result"]["explanation"]["explanation_type"] == "why_not"


def test_reset_clears_session(agent):
    agent.handle_message("Rank New England airports for terminal expansion")
    assert agent.session.last_ranking_order
    agent.reset_session()
    assert agent.session.last_ranking_order == []
    assert agent.session.last_analysis_id is None
