"""Loader for config/scoring.json — the versioned source of truth for tunable scoring constants.

Values defined here must not be duplicated as literals elsewhere. The investment-type formula
weights deliberately remain in `scoring.py` as the reference implementation (they encode formula
structure, not just tunable constants); `sensitivity.py` mirrors them and is test-locked to the
engine so the two cannot diverge.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "scoring.json"

_REQUIRED_KEYS = (
    "model_version",
    "long_haul_threshold_miles",
    "winsorization",
    "classification_thresholds",
    "confidence_weights",
)


@lru_cache(maxsize=1)
def scoring_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(f"Scoring config not found: {CONFIG_PATH}")
    config = json.loads(CONFIG_PATH.read_text())
    missing = [key for key in _REQUIRED_KEYS if key not in config]
    if missing:
        raise ValueError(f"config/scoring.json is missing required keys: {missing}")
    weights = config["confidence_weights"]
    total = sum(weights.values())
    if abs(total - 1.0) > 1e-9:
        raise ValueError(f"confidence_weights must sum to 1.0, got {total}")
    lower, upper = config["winsorization"]["lower"], config["winsorization"]["upper"]
    if not 0.0 <= lower < upper <= 1.0:
        raise ValueError(f"Invalid winsorization bounds: {lower}, {upper}")
    return config


def model_version() -> str:
    return str(scoring_config()["model_version"])


def long_haul_threshold_miles() -> int:
    return int(scoring_config()["long_haul_threshold_miles"])


def winsorization_bounds() -> tuple[float, float]:
    w = scoring_config()["winsorization"]
    return float(w["lower"]), float(w["upper"])


def classification_thresholds() -> dict[str, float]:
    return {k: float(v) for k, v in scoring_config()["classification_thresholds"].items()}


def confidence_weights() -> dict[str, float]:
    return {k: float(v) for k, v in scoring_config()["confidence_weights"].items()}
