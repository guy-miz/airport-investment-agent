from __future__ import annotations

import math
from collections.abc import Iterable

import numpy as np

from .config import winsorization_bounds

_LOWER, _UPPER = winsorization_bounds()


def winsorize(value: float, values: Iterable[float], lower: float = _LOWER, upper: float = _UPPER) -> float:
    arr = np.asarray([v for v in values if v is not None and not math.isnan(v)], dtype=float)
    if arr.size == 0:
        raise ValueError("Cannot winsorize against an empty peer distribution")
    lo, hi = np.quantile(arr, [lower, upper])
    return float(np.clip(value, lo, hi))


def percentile_rank(value: float, values: Iterable[float], *, log_transform: bool = False) -> float:
    arr = np.asarray([v for v in values if v is not None and not math.isnan(v)], dtype=float)
    if arr.size == 0:
        raise ValueError("Cannot calculate percentile against an empty peer distribution")
    x = float(value)
    if log_transform:
        arr = np.log1p(np.clip(arr, a_min=0, a_max=None))
        x = math.log1p(max(x, 0.0))
    x = winsorize(x, arr)
    # Mid-rank ECDF: stable for ties and always bounded.
    less = float(np.sum(arr < x))
    equal = float(np.sum(arr == x))
    pct = (less + 0.5 * equal) / arr.size * 100.0
    return round(float(np.clip(pct, 0, 100)), 4)


def inverse_percentile(score: float) -> float:
    return round(100.0 - score, 4)
