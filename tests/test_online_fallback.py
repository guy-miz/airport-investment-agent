"""The app must degrade to deterministic offline analysis when the model call fails."""
import pytest

from airport_agent.agent import AgentOrchestrator
from airport_agent.repository import AirportRepository
from airport_agent.tools import AirportTools


class _FailingResponses:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def create(self, **_kwargs):
        raise self._exc


class _FailingClient:
    def __init__(self, exc: Exception) -> None:
        self.responses = _FailingResponses(exc)


@pytest.fixture()
def tools():
    return AirportTools(AirportRepository())


def test_quota_error_falls_back_to_deterministic_answer(tools):
    agent = AgentOrchestrator(tools, client=_FailingClient(RuntimeError("insufficient_quota")))
    response = agent.handle_message("What percentage of flights out of Anchorage are long-haul?")

    assert response["mode"] == "offline_fallback"
    assert "insufficient_quota" in response["llm_error"]
    assert "deterministic offline router" in response["text"]

    # The deterministic tool result must still be present and correct.
    metric = response["tool_results"][0]["output"]["result"]["airports"][0]["metrics"]["long_haul_departure_share"]
    assert metric["status"] == "calculated"
    assert 0 < metric["value"] < 100


def test_fallback_still_updates_session_state(tools):
    agent = AgentOrchestrator(tools, client=_FailingClient(RuntimeError("network down")))
    agent.handle_message("Rank New England airports for terminal expansion")
    assert agent.session.last_ranking_order

    follow_up = agent.handle_message("Compare the top two")
    compared = {a["airport_code"] for a in follow_up["tool_results"][0]["output"]["result"]["airports"]}
    assert compared == set(agent.session.last_ranking_order[:2])


def test_fallback_never_fabricates_when_no_tool_matches(tools):
    agent = AgentOrchestrator(tools, client=_FailingClient(RuntimeError("boom")))
    response = agent.handle_message("Tell me a joke about airports")
    assert response["mode"] == "offline_fallback"
    assert response["tool_results"] == []
    assert "Offline mode supports" in response["text"]
