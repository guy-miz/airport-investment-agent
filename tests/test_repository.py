from airport_agent.repository import AirportRepository
from airport_agent.tools import AirportTools, RankInput


def test_nationwide_snapshot_has_broad_coverage():
    repo = AirportRepository()
    airports = repo.list_airports()
    assert len(airports) >= 500
    assert {"SFO", "LAX", "SNA", "ANC", "BOS"}.issubset(set(airports.airport_code))


def test_new_england_ranking_is_real_and_peer_normalized():
    tools = AirportTools(AirportRepository())
    output = tools.rank_airports(
        RankInput(
            region="New England",
            state_codes=[],
            airport_codes=[],
            investment_type="terminal_expansion",
            top_k=5,
            minimum_confidence=0,
        )
    )
    assert output["status"] == "success"
    assert len(output["result"]["ranking"]) == 5
    assert output["result"]["ranking_type"].startswith("capacity-investment")
    assert any("not yet ingested" in warning for warning in output["warnings"])


def test_unsupported_metric_is_unavailable_not_zero():
    tools = AirportTools(AirportRepository())
    schema = tools.registry()["get_airport_metrics"][0]
    output = tools.get_airport_metrics(schema(airport_codes=["ANC"], metrics=["hotel_concentration"]))
    metric = output["result"]["airports"][0]["metrics"]["hotel_concentration"]
    assert metric["value"] is None
    assert metric["status"] == "unavailable"
    assert output["missing_data"]
