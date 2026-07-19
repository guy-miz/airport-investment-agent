import pytest

from airport_agent.agent import AgentOrchestrator
from airport_agent.repository import AirportRepository
from airport_agent.tools import AirportTools, MarketDiscoveryInput


@pytest.fixture(scope="module")
def tools():
    return AirportTools(AirportRepository())


def test_tourism_pillar_has_broad_coverage(tools):
    rows = tools.repo.pillar_features()
    assert rows["tourism_access_gap"].notna().sum() >= 400
    assert rows["external_demand"].notna().sum() >= 400


def test_underserved_markets_are_ranked_with_signals(tools):
    output = tools.find_underserved_markets(MarketDiscoveryInput(top_k=8))
    markets = output["result"]["markets"]
    assert len(markets) == 8
    indices = [m["regional_access_demand_index"] for m in markets]
    assert indices == sorted(indices, reverse=True)
    for market in markets:
        assert 0 <= market["regional_access_demand_index"] <= 100
        assert market["nearest_hub_code"]
        assert market["nearest_hub_distance_km"] > 0
        assert market["suggested_intervention"] == "regional_access"
        assert 0 <= market["confidence"] <= 100
        assert "ski_lift_count_within_100km" in market
    # ski coverage is real but community-sourced and partial: still disclosed, either as a
    # per-market gap (some markets lack nearby mapped resorts) or, if none of the returned
    # markets have any nearby lifts, as a blanket warning -- either way "ski" must appear.
    assert any("ski" in item.lower() for item in output["warnings"])


def test_ski_layer_has_partial_national_coverage(tools):
    rows = tools.repo.pillar_features()
    assert "ski_evidence_used" in rows.columns
    ski_used = rows["ski_evidence_used"].sum()
    # Real but partial: OSM tagging of U.S. ski areas is inconsistent, so this must be neither
    # ~0 (layer not wired up) nor the full 535 (would mean the water-ski/false-positive filter
    # regressed and every airport is picking up unrelated aerialway noise).
    assert 100 <= ski_used <= 450


def test_known_ski_market_has_evidence(tools):
    row = tools.repo.pillar_features(airport_codes=["SLC"])
    assert not row.empty
    assert bool(row.iloc[0]["ski_evidence_used"]) is True


def test_warm_climate_airport_is_not_falsely_flagged_as_major_ski_market(tools):
    # Regression guard for the water-ski/wakeboard-park mistagging found during development:
    # OSM tags cable wakeboard tow lines with the same aerialway=drag_lift value as a snow drag
    # lift; without the sport=water_ski/wakeboard exclusion this airport picks up false evidence.
    tourism = tools.repo.tourism_profile("MIA") or {}
    assert (tourism.get("ski_lift_count_within_100km") or 0) < 5


def test_territories_do_not_borrow_mainland_catchments(tools):
    profile = tools.repo.catchment_profile("VQS")
    if profile is None:
        pytest.skip("VQS not in packaged universe")
    assert profile["catchment_method"] == "no_county_reference_in_range"
    assert profile["catchment_population_2025"] is None


def test_market_discovery_input_is_typed(tools):
    output = tools.invoke("find_underserved_markets", {"region": "New England", "top_k": 5})
    markets = output["result"]["markets"]
    assert len(markets) <= 5
    assert all(m["state_code"] in {"CT", "ME", "MA", "NH", "RI", "VT"} for m in markets)


def test_offline_router_answers_underserved_question(monkeypatch, tools):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    agent = AgentOrchestrator(tools)
    response = agent.handle_message("Which growing or tourism-heavy markets appear underserved by nearby airports?")
    assert response["tool_results"][0]["name"] == "find_underserved_markets"
    assert response["tool_results"][0]["output"]["result"]["markets"]
