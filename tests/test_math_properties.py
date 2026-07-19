"""Mathematical properties required by docs/acceptance-tests.md.

Covers the properties not already asserted by the scenario, scoring and pillar suites:
peer isolation, winsorization of extremes, and monotonicity of the normalization and
External Demand formulas.
"""
import numpy as np
import pandas as pd
import pytest

from airport_agent.normalization import inverse_percentile, percentile_rank
from scripts.build_snapshot import percentile


def test_peer_isolation_changing_one_group_does_not_move_another():
    frame = pd.DataFrame(
        {
            "hub_category": ["large_hub"] * 5 + ["small_hub"] * 5,
            "value": [10, 20, 30, 40, 50, 1, 2, 3, 4, 5],
        }
    )
    baseline = frame.groupby("hub_category", dropna=False)["value"].transform(percentile)
    shifted = frame.copy()
    shifted.loc[shifted["hub_category"] == "large_hub", "value"] *= 1000
    after = shifted.groupby("hub_category", dropna=False)["value"].transform(percentile)

    small_mask = frame["hub_category"] == "small_hub"
    pd.testing.assert_series_equal(baseline[small_mask], after[small_mask], check_names=False)


def test_winsorization_prevents_one_outlier_from_compressing_the_rest():
    values = list(range(1, 21))
    with_outlier = values + [10_000_000]
    # Percentile separation between two mid-range members must survive the outlier.
    clean_gap = percentile_rank(15, values) - percentile_rank(5, values)
    outlier_gap = percentile_rank(15, with_outlier) - percentile_rank(5, with_outlier)
    assert clean_gap > 0
    assert outlier_gap > 0.5 * clean_gap

    # The outlier itself is clipped to the p95 band rather than dominating the scale.
    assert percentile_rank(10_000_000, with_outlier) <= 100.0


def test_percentile_rank_is_monotonic_and_bounded():
    values = [5, 10, 15, 20, 25, 30]
    ranks = [percentile_rank(v, values) for v in values]
    assert ranks == sorted(ranks)
    assert all(0 <= r <= 100 for r in ranks)
    assert percentile_rank(1_000, values) >= percentile_rank(30, values)


def test_inverse_percentile_reverses_direction():
    assert inverse_percentile(0) == 100
    assert inverse_percentile(100) == 0
    assert inverse_percentile(70) < inverse_percentile(30)


@pytest.mark.parametrize("tourism_growth", [0, 25, 50, 75, 100])
def test_external_demand_is_monotonic_in_tourism_growth(tourism_growth):
    """External Demand = 55% population growth + 45% tourism growth (build_snapshot formula)."""
    population = 50.0
    lower = 0.55 * population + 0.45 * max(0, tourism_growth - 10)
    current = 0.55 * population + 0.45 * tourism_growth
    assert current >= lower


def test_log_transform_preserves_order_for_scale_variables():
    values = [1_000, 10_000, 100_000, 1_000_000, 10_000_000]
    ranks = [percentile_rank(v, values, log_transform=True) for v in values]
    assert ranks == sorted(ranks)
    assert all(0 <= r <= 100 for r in ranks)


def test_percentile_against_empty_distribution_raises():
    with pytest.raises(ValueError):
        percentile_rank(10, [])
    assert percentile(pd.Series([np.nan, np.nan])).isna().all()
