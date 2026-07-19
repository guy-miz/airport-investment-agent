import pytest

from airport_agent.agent import AgentOrchestrator
from airport_agent.repository import AirportRepository
from airport_agent.tools import AirportTools


@pytest.fixture()
def offline_agent(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    return AgentOrchestrator(AirportTools(AirportRepository()))


def test_new_england_ranking_returns_results_offline(offline_agent):
    response = offline_agent.handle_message("Rank New England airports for terminal expansion")
    assert response["mode"] == "offline"
    output = response["tool_results"][0]["output"]
    ranking = output["result"]["ranking"]
    assert len(ranking) == 5
    assert all(row["state_code"] in {"CT", "ME", "MA", "NH", "RI", "VT"} for row in ranking)


def test_compare_uses_only_verified_airport_codes(offline_agent):
    response = offline_agent.handle_message("Compare LAX and SNA congestion")
    output = response["tool_results"][0]["output"]
    compared = {airport["airport_code"] for airport in output["result"]["airports"]}
    assert compared == {"LAX", "SNA"}


def test_metrics_question_ignores_ordinary_words(offline_agent):
    response = offline_agent.handle_message("Show the passenger growth for SFO and explain the trend")
    output = response["tool_results"][0]["output"]
    airports = output["result"]["airports"]
    assert [airport["airport_code"] for airport in airports] == ["SFO"]
    assert "error" not in airports[0]


def test_unmet_demand_question_routes_to_diagnosis(offline_agent):
    response = offline_agent.handle_message("What is the unmet demand in SFO and why?")
    tool_call = response["tool_results"][0]
    assert tool_call["name"] == "diagnose_airport_opportunity"
    result = tool_call["output"]["result"]
    assert result["airport_code"] == "SFO"
    assert result["unmet_demand_index"] is not None
    assert "proxy" in response["text"]


def test_explicit_codes_still_filter_ranking_without_region(offline_agent):
    response = offline_agent.handle_message("Rank BOS and PVD as candidates")
    output = response["tool_results"][0]["output"]
    ranked = {row["airport_code"] for row in output["result"]["ranking"]}
    assert ranked == {"BOS", "PVD"}
