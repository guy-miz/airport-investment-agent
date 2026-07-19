"""Regression test for the multi-round online tool-calling loop.

Live validation against a real OpenAI account (2026-07-19) surfaced a 400
BadRequestError ("Unknown parameter: 'input[1].status'") on the second
round of any question needing more than one tool call: the previous
implementation re-sent `response.output` verbatim via `model_dump()`, and
reasoning-model output items carry a `status` field the input schema
rejects on round-trip. The fix chains rounds with `previous_response_id`
and only sends the new `function_call_output` items each round.
"""
from types import SimpleNamespace

import pytest

from airport_agent.agent import AgentOrchestrator
from airport_agent.repository import AirportRepository
from airport_agent.tools import AirportTools


def _function_call(name, arguments, call_id):
    return SimpleNamespace(type="function_call", name=name, arguments=arguments, call_id=call_id)


def _reasoning_item():
    # Mirrors a real reasoning-model output item: has a "status" field that
    # is not a valid *input* field, so it must never be replayed as input.
    return SimpleNamespace(type="reasoning", status="completed", model_dump=lambda: {"type": "reasoning", "status": "completed"})


class _RecordingResponses:
    def __init__(self, turns):
        self._turns = list(turns)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self._turns.pop(0)


class _RecordingClient:
    def __init__(self, turns):
        self.responses = _RecordingResponses(turns)


@pytest.fixture()
def tools():
    return AirportTools(AirportRepository())


def test_second_round_only_sends_function_call_output_and_chains_response_id(tools):
    round_one = SimpleNamespace(
        id="resp_1",
        output=[_reasoning_item(), _function_call("resolve_airport_scope", '{"airport_mentions": ["SFO"], "region": null}', "call_1")],
        output_text="",
    )
    round_two = SimpleNamespace(id="resp_2", output=[], output_text="SFO resolved.")
    client = _RecordingClient([round_one, round_two])

    agent = AgentOrchestrator(tools, client=client)
    response = agent.handle_message("Tell me about SFO")

    assert response["mode"] == "online"
    assert response["text"] == "SFO resolved."
    assert [t["name"] for t in response["tool_results"]] == ["resolve_airport_scope"]

    first_call, second_call = client.responses.calls
    assert first_call["previous_response_id"] is None
    assert second_call["previous_response_id"] == "resp_1"

    # The bug: previously this re-sent the reasoning item's model_dump() (with
    # its "status" field) as input, which the API rejects. Only the fresh
    # function_call_output belongs here.
    assert len(second_call["input"]) == 1
    assert second_call["input"][0]["type"] == "function_call_output"
    assert second_call["input"][0]["call_id"] == "call_1"


def test_exhausting_all_three_tool_rounds_still_forces_a_synthesized_answer(tools):
    """A question needing exactly three sequential tool calls (e.g. resolve ->
    rank -> diagnose) used to spend the entire three-round budget on tool
    calls, leaving no round to write the answer, so the user only ever saw
    the generic "stopped after three rounds" message even though every tool
    result needed to answer was already gathered. Now a fourth call is made
    with no tool schema attached to force synthesis instead of another tool call.
    """
    round_one = SimpleNamespace(
        id="resp_1",
        output=[_function_call("resolve_airport_scope", '{"airport_mentions": ["New York"], "region": null}', "call_1")],
        output_text="",
    )
    round_two = SimpleNamespace(
        id="resp_2",
        output=[_function_call("rank_airports", '{"region": "New York", "state_codes": [], "airport_codes": [], "investment_type": "any", "top_k": 5, "minimum_confidence": 0}', "call_2")],
        output_text="",
    )
    round_three = SimpleNamespace(
        id="resp_3",
        output=[_function_call("diagnose_airport_opportunity", '{"airport_code": "JFK", "focus": "any"}', "call_3")],
        output_text="",
    )
    synthesis = SimpleNamespace(id="resp_4", output=[], output_text="JFK is the strongest candidate in New York.")
    client = _RecordingClient([round_one, round_two, round_three, synthesis])

    agent = AgentOrchestrator(tools, client=client)
    response = agent.handle_message("Which New York airport should we invest in?")

    assert response["mode"] == "online"
    assert response["text"] == "JFK is the strongest candidate in New York."
    assert [t["name"] for t in response["tool_results"]] == [
        "resolve_airport_scope",
        "rank_airports",
        "diagnose_airport_opportunity",
    ]

    calls = client.responses.calls
    assert len(calls) == 4
    assert "tools" not in calls[3]
    assert "tool_choice" not in calls[3]
    assert calls[3]["max_output_tokens"] == 2048
    assert calls[3]["previous_response_id"] == "resp_3"


def test_forced_synthesis_falls_back_to_generic_message_if_still_empty(tools):
    round_one = SimpleNamespace(
        id="resp_1",
        output=[_function_call("resolve_airport_scope", '{"airport_mentions": ["New York"], "region": null}', "call_1")],
        output_text="",
    )
    round_two = SimpleNamespace(
        id="resp_2",
        output=[_function_call("rank_airports", '{"region": "New York", "state_codes": [], "airport_codes": [], "investment_type": "any", "top_k": 5, "minimum_confidence": 0}', "call_2")],
        output_text="",
    )
    round_three = SimpleNamespace(
        id="resp_3",
        output=[_function_call("diagnose_airport_opportunity", '{"airport_code": "JFK", "focus": "any"}', "call_3")],
        output_text="",
    )
    empty_synthesis = SimpleNamespace(id="resp_4", output=[], output_text="", incomplete_details=None)
    client = _RecordingClient([round_one, round_two, round_three, empty_synthesis])

    agent = AgentOrchestrator(tools, client=client)
    response = agent.handle_message("Which New York airport should we invest in?")

    assert response["mode"] == "online"
    assert "maximum of three tool rounds" in response["text"]
    assert len(response["tool_results"]) == 3


def test_forced_synthesis_surfaces_incomplete_reason_when_available(tools):
    round_one = SimpleNamespace(
        id="resp_1",
        output=[_function_call("resolve_airport_scope", '{"airport_mentions": ["New York"], "region": null}', "call_1")],
        output_text="",
    )
    round_two = SimpleNamespace(
        id="resp_2",
        output=[_function_call("rank_airports", '{"region": "New York", "state_codes": [], "airport_codes": [], "investment_type": "any", "top_k": 5, "minimum_confidence": 0}', "call_2")],
        output_text="",
    )
    round_three = SimpleNamespace(
        id="resp_3",
        output=[_function_call("diagnose_airport_opportunity", '{"airport_code": "JFK", "focus": "any"}', "call_3")],
        output_text="",
    )
    incomplete_synthesis = SimpleNamespace(
        id="resp_4",
        output=[],
        output_text="",
        incomplete_details=SimpleNamespace(reason="max_output_tokens"),
    )
    client = _RecordingClient([round_one, round_two, round_three, incomplete_synthesis])

    agent = AgentOrchestrator(tools, client=client)
    response = agent.handle_message("Which New York airport should we invest in?")

    assert response["mode"] == "online"
    assert "max_output_tokens" in response["text"]
