"""The versioned scoring config must be the single source of truth for its constants."""
import json

import pytest

from airport_agent import config as cfg
from airport_agent.normalization import winsorize
from airport_agent.scoring import MODEL_VERSION, calculate_confidence, classify_score
from airport_agent.tools import MetricsInput


def test_config_file_is_valid_and_loaded():
    raw = json.loads(cfg.CONFIG_PATH.read_text())
    assert cfg.scoring_config() == raw
    assert abs(sum(cfg.confidence_weights().values()) - 1.0) < 1e-9
    lower, upper = cfg.winsorization_bounds()
    assert 0.0 <= lower < upper <= 1.0


def test_scoring_uses_config_values():
    assert MODEL_VERSION == cfg.model_version()

    thresholds = cfg.classification_thresholds()
    assert classify_score(thresholds["strong_candidate"]) == "strong_candidate"
    assert classify_score(thresholds["strong_candidate"] - 0.01) == "promising_candidate"
    assert classify_score(thresholds["watchlist"]) == "watchlist"
    assert classify_score(thresholds["weak_evidence"] - 0.01) == "low_priority"

    weights = cfg.confidence_weights()
    expected = (
        weights["coverage"] * 80
        + weights["freshness"] * 60
        + weights["source_quality"] * 90
        + weights["rank_stability"] * 40
    )
    result = calculate_confidence(coverage_score=80, freshness_score=60, source_quality_score=90, stability_score=40)
    assert abs(result.score - round(expected, 2)) < 0.01


def test_long_haul_default_comes_from_config():
    assert MetricsInput(airport_codes=["ANC"], metrics=["long_haul_departure_share"]).long_haul_threshold_miles == cfg.long_haul_threshold_miles()


def test_winsorize_defaults_come_from_config():
    values = list(range(101))
    lower, upper = cfg.winsorization_bounds()
    assert winsorize(1000, values) == pytest.approx(float(int(upper * 100)))
    assert winsorize(-1000, values) == pytest.approx(float(int(lower * 100)))


def test_invalid_config_is_rejected(monkeypatch, tmp_path):
    bad = tmp_path / "scoring.json"
    bad.write_text(json.dumps({"model_version": "1.0", "long_haul_threshold_miles": 2500,
                               "winsorization": {"lower": 0.05, "upper": 0.95},
                               "classification_thresholds": {}, "confidence_weights": {"coverage": 0.5}}))
    monkeypatch.setattr(cfg, "CONFIG_PATH", bad)
    cfg.scoring_config.cache_clear()
    with pytest.raises(ValueError, match="must sum to 1.0"):
        cfg.scoring_config()
    cfg.scoring_config.cache_clear()
