from airport_agent.pillars import PillarSpec, calculate_pillar_score


def test_missing_optional_metric_renormalizes_weights():
    spec = PillarSpec("x", {"a": 0.5, "b": 0.3, "c": 0.2}, frozenset({"a"}), 0.7)
    result = calculate_pillar_score(spec, {"a": 80, "b": 40, "c": None})
    assert result.status == "calculated"
    assert result.coverage == 0.8
    assert round(sum(result.effective_weights.values()), 8) == 1
    assert result.score == 65


def test_missing_core_metric_blocks_pillar():
    spec = PillarSpec("x", {"core": 0.4, "other": 0.6}, frozenset({"core"}), 0.6)
    result = calculate_pillar_score(spec, {"core": None, "other": 90})
    assert result.score is None
    assert result.status == "unavailable"
