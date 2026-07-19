"""Deterministic weight-perturbation sensitivity analysis.

Per docs/scoring-methodology.md: run ~200 perturbations, vary each investment-type formula's
top-level weights by up to +/-20%, renormalize per formula, and record the raw-score range,
recommendation stability and top-K stability. A highly sensitive recommendation is disclosed.

The formula weights here mirror airport_agent.scoring.calculate_investment_scores exactly; a test
(test_sensitivity.py) asserts the baseline parameterized scores equal the engine's, so the two
cannot silently diverge.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from .models import AirportPillars, InvestmentTypeScore, RecommendationType
from .scoring import clamp, geometric_mean, select_recommendation

# Each term: (kind, args, baseline_weight). kind in {"gm","pillar","inv_infra"}.
_FORMULAS: dict[RecommendationType, dict[str, Any]] = {
    RecommendationType.TERMINAL_EXPANSION: {
        "terms": [("gm", ("demand_momentum", "terminal_pressure"), 0.65), ("pillar", "market_potential", 0.20), ("pillar", "operational_friction", 0.15)],
        "required": ("demand_momentum", "terminal_pressure", "market_potential", "operational_friction"),
    },
    RecommendationType.GATE_EXPANSION: {
        "terms": [("gm", ("demand_momentum", "gate_pressure"), 0.70), ("pillar", "operational_friction", 0.15), ("pillar", "market_potential", 0.15)],
        "required": ("demand_momentum", "gate_pressure", "market_potential", "operational_friction"),
    },
    RecommendationType.AIRFIELD_EXPANSION: {
        "terms": [("gm", ("demand_momentum", "airfield_pressure"), 0.65), ("pillar", "operational_friction", 0.25), ("pillar", "market_potential", 0.10)],
        "required": ("demand_momentum", "airfield_pressure", "market_potential", "operational_friction"),
    },
    RecommendationType.INTERNATIONAL_FACILITIES: {
        "terms": [("gm", ("demand_momentum", "international_potential"), 0.60), ("pillar", "market_potential", 0.25), ("pillar", "terminal_pressure", 0.15)],
        "required": ("demand_momentum", "international_potential", "market_potential", "terminal_pressure"),
    },
    RecommendationType.REGIONAL_ACCESS: {
        "terms": [("gm", ("external_demand", "tourism_access_gap"), 0.60), ("pillar", "market_potential", 0.40)],
        "required": ("external_demand", "tourism_access_gap", "market_potential"),
    },
    RecommendationType.OPERATIONAL_OPTIMIZATION: {
        "terms": [("pillar", "operational_friction", 0.70), ("pillar", "traffic_scale", 0.20), ("inv_infra", None, 0.10)],
        "required": ("operational_friction", "traffic_scale", "infrastructure_pressure"),
    },
}


def _components(pillars: AirportPillars) -> dict[str, float | None]:
    values = {name: getattr(pillars, name) for name in AirportPillars.model_fields if name not in {"airport_code", "airport_name", "peer_group"}}
    infra = [v for v in (pillars.terminal_pressure, pillars.gate_pressure, pillars.airfield_pressure) if v is not None]
    values["infrastructure_pressure"] = max(infra) if infra else None
    return values


def _term_pillars(term: tuple[str, Any, float]) -> tuple[str, ...]:
    kind, args, _ = term
    if kind == "gm":
        return args
    if kind == "pillar":
        return (args,)
    return ("infrastructure_pressure",)


def parameterized_investment_scores(
    pillars: AirportPillars,
    weight_overrides: dict[RecommendationType, list[float]] | None = None,
) -> list[InvestmentTypeScore]:
    comp = _components(pillars)
    results: list[InvestmentTypeScore] = []
    for inv_type, spec in _FORMULAS.items():
        required = spec["required"]
        missing = [name for name in required if comp.get(name) is None]
        if missing:
            results.append(InvestmentTypeScore(investment_type=inv_type, score=None, eligible=False, missing_requirements=missing))
            continue
        weights = weight_overrides[inv_type] if weight_overrides and inv_type in weight_overrides else [w for _, _, w in spec["terms"]]
        total = sum(weights)
        score = 0.0
        for (kind, args, _), weight in zip(spec["terms"], weights):
            share = weight / total
            if kind == "gm":
                value = geometric_mean(comp[args[0]], comp[args[1]])
            elif kind == "pillar":
                value = comp[args]
            else:  # inv_infra
                value = 100.0 - comp["infrastructure_pressure"]
            score += share * value
        results.append(InvestmentTypeScore(investment_type=inv_type, score=clamp(score), eligible=True))
    return results


def _raw_and_primary(scores: list[InvestmentTypeScore]) -> tuple[float | None, RecommendationType]:
    raw = max((s.score for s in scores if s.eligible and s.score is not None), default=None)
    return raw, select_recommendation(scores).primary


@dataclass
class SensitivityResult:
    baseline_score: float | None
    baseline_recommendation: str
    iterations: int
    score_min: float | None
    score_max: float | None
    score_mean: float | None
    score_std: float | None
    recommendation_stability: float
    alternate_recommendations: dict[str, int]
    is_sensitive: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "baseline_score": self.baseline_score,
            "baseline_recommendation": self.baseline_recommendation,
            "iterations": self.iterations,
            "score_range": {"min": self.score_min, "max": self.score_max, "mean": self.score_mean, "std": self.score_std},
            "recommendation_stability": self.recommendation_stability,
            "alternate_recommendations": self.alternate_recommendations,
            "is_sensitive": self.is_sensitive,
            "note": (
                "Recommendation is sensitive to weight choices within +/-20%; treat the primary type as one of a close set."
                if self.is_sensitive
                else "Recommendation is stable under +/-20% weight perturbation."
            ),
        }


def analyze_sensitivity(
    pillars: AirportPillars,
    *,
    iterations: int = 200,
    max_perturbation: float = 0.20,
    seed: int = 20260719,
) -> SensitivityResult:
    baseline_scores = parameterized_investment_scores(pillars)
    baseline_raw, baseline_primary = _raw_and_primary(baseline_scores)
    rng = np.random.default_rng(seed)
    raw_scores: list[float] = []
    recommendations: list[str] = []
    for _ in range(iterations):
        overrides: dict[RecommendationType, list[float]] = {}
        for inv_type, spec in _FORMULAS.items():
            factors = 1.0 + rng.uniform(-max_perturbation, max_perturbation, size=len(spec["terms"]))
            overrides[inv_type] = [max(1e-6, w * f) for (_, _, w), f in zip(spec["terms"], factors)]
        scores = parameterized_investment_scores(pillars, overrides)
        raw, primary = _raw_and_primary(scores)
        if raw is not None:
            raw_scores.append(raw)
        recommendations.append(primary.value)
    stability = recommendations.count(baseline_primary.value) / len(recommendations) if recommendations else 1.0
    alternates: dict[str, int] = {}
    for rec in recommendations:
        if rec != baseline_primary.value:
            alternates[rec] = alternates.get(rec, 0) + 1
    arr = np.array(raw_scores, dtype=float) if raw_scores else np.array([])
    score_range = float(arr.max() - arr.min()) if arr.size else 0.0
    return SensitivityResult(
        baseline_score=baseline_raw,
        baseline_recommendation=baseline_primary.value,
        iterations=iterations,
        score_min=None if not arr.size else round(float(arr.min()), 2),
        score_max=None if not arr.size else round(float(arr.max()), 2),
        score_mean=None if not arr.size else round(float(arr.mean()), 2),
        score_std=None if not arr.size else round(float(arr.std()), 2),
        recommendation_stability=round(stability, 3),
        alternate_recommendations=dict(sorted(alternates.items(), key=lambda kv: kv[1], reverse=True)),
        is_sensitive=stability < 0.80 or score_range > 15.0,
    )
