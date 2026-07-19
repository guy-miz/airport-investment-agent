from airport_agent.normalization import inverse_percentile, percentile_rank


def test_percentile_is_bounded_and_monotonic():
    values = [1, 2, 3, 4, 5, 1000]
    assert 0 <= percentile_rank(1, values) <= 100
    assert percentile_rank(4, values) > percentile_rank(2, values)
    assert percentile_rank(1000000, values) <= 100


def test_inverse_percentile():
    assert inverse_percentile(80) == 20
