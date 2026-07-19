from __future__ import annotations

import math
from dataclasses import dataclass

from .config import classification_thresholds, confidence_weights, model_version
from .models import (
    AirportPillars,
    AirportScoringResult,
    ConfidenceBreakdown,
    ConfidenceLabel,
    InvestmentTypeScore,
    Recommendation,
    RecommendationType,
)


MODEL_VERSION = model_version()


def geometric_mean(a: float, b: float) -> float:
    return math.sqrt(max(a, 0.0) * max(b, 0.0))


def clamp(value: float) -> float:
    return round(max(0.0, min(100.0, value)), 2)


def _score(
    investment_type: RecommendationType,
    components: dict[str, float | None],
    formula,
    required: tuple[str, ...],
) -> InvestmentTypeScore:
    missing = [name for name in required if components.get(name) is None]
    if missing:
        return InvestmentTypeScore(
            investment_type=investment_type,
            score=None,
            eligible=False,
            missing_requirements=missing,
        )
    numeric = {k: float(v) for k, v in components.items() if v is not None}
    return InvestmentTypeScore(
        investment_type=investment_type,
        score=clamp(formula(numeric)),
        eligible=True,
        formula_components=numeric,
    )


def calculate_investment_scores(p: AirportPillars) -> list[InvestmentTypeScore]:
    terminal = _score(
        RecommendationType.TERMINAL_EXPANSION,
        {
            "demand_momentum": p.demand_momentum,
            "terminal_pressure": p.terminal_pressure,
            "market_potential": p.market_potential,
            "operational_friction": p.operational_friction,
        },
        lambda c: 0.65 * geometric_mean(c["demand_momentum"], c["terminal_pressure"])
        + 0.20 * c["market_potential"]
        + 0.15 * c["operational_friction"],
        ("demand_momentum", "terminal_pressure", "market_potential", "operational_friction"),
    )
    gate = _score(
        RecommendationType.GATE_EXPANSION,
        {
            "demand_momentum": p.demand_momentum,
            "gate_pressure": p.gate_pressure,
            "market_potential": p.market_potential,
            "operational_friction": p.operational_friction,
        },
        lambda c: 0.70 * geometric_mean(c["demand_momentum"], c["gate_pressure"])
        + 0.15 * c["operational_friction"]
        + 0.15 * c["market_potential"],
        ("demand_momentum", "gate_pressure", "market_potential", "operational_friction"),
    )
    airfield = _score(
        RecommendationType.AIRFIELD_EXPANSION,
        {
            "demand_momentum": p.demand_momentum,
            "airfield_pressure": p.airfield_pressure,
            "market_potential": p.market_potential,
            "operational_friction": p.operational_friction,
        },
        lambda c: 0.65 * geometric_mean(c["demand_momentum"], c["airfield_pressure"])
        + 0.25 * c["operational_friction"]
        + 0.10 * c["market_potential"],
        ("demand_momentum", "airfield_pressure", "market_potential", "operational_friction"),
    )
    international = _score(
        RecommendationType.INTERNATIONAL_FACILITIES,
        {
            "demand_momentum": p.demand_momentum,
            "international_potential": p.international_potential,
            "market_potential": p.market_potential,
            "terminal_pressure": p.terminal_pressure,
        },
        lambda c: 0.60 * geometric_mean(c["demand_momentum"], c["international_potential"])
        + 0.25 * c["market_potential"]
        + 0.15 * c["terminal_pressure"],
        ("demand_momentum", "international_potential", "market_potential", "terminal_pressure"),
    )
    regional = _score(
        RecommendationType.REGIONAL_ACCESS,
        {
            "external_demand": p.external_demand,
            "tourism_access_gap": p.tourism_access_gap,
            "market_potential": p.market_potential,
        },
        lambda c: 0.60 * geometric_mean(c["external_demand"], c["tourism_access_gap"])
        + 0.40 * c["market_potential"],
        ("external_demand", "tourism_access_gap", "market_potential"),
    )
    infrastructure_candidates = [
        value for value in (p.terminal_pressure, p.gate_pressure, p.airfield_pressure) if value is not None
    ]
    infrastructure_pressure = max(infrastructure_candidates) if infrastructure_candidates else None
    optimization = _score(
        RecommendationType.OPERATIONAL_OPTIMIZATION,
        {
            "operational_friction": p.operational_friction,
            "traffic_scale": p.traffic_scale,
            "infrastructure_pressure": infrastructure_pressure,
        },
        lambda c: 0.70 * c["operational_friction"]
        + 0.20 * c["traffic_scale"]
        + 0.10 * (100.0 - c["infrastructure_pressure"]),
        ("operational_friction", "traffic_scale", "infrastructure_pressure"),
    )
    return [terminal, gate, airfield, international, regional, optimization]


def calculate_existing_unmet_demand(p: AirportPillars) -> float | None:
    pressures = sorted(
        [x for x in (p.terminal_pressure, p.gate_pressure, p.airfield_pressure) if x is not None],
        reverse=True,
    )
    if p.demand_momentum is None or not pressures:
        return None
    structural = pressures[0] if len(pressures) == 1 else 0.70 * pressures[0] + 0.30 * pressures[1]
    core = geometric_mean(p.demand_momentum, structural)
    if p.operational_friction is None:
        return clamp(core)
    return clamp(0.75 * core + 0.25 * p.operational_friction)


def calculate_regional_access_demand(p: AirportPillars) -> float | None:
    if p.external_demand is None or p.tourism_access_gap is None or p.market_potential is None:
        return None
    return clamp(0.60 * geometric_mean(p.external_demand, p.tourism_access_gap) + 0.40 * p.market_potential)


def confidence_label(score: float) -> ConfidenceLabel:
    if score >= 80:
        return ConfidenceLabel.HIGH
    if score >= 60:
        return ConfidenceLabel.MEDIUM
    return ConfidenceLabel.LOW


def calculate_confidence(
    *,
    coverage_score: float,
    freshness_score: float,
    source_quality_score: float,
    stability_score: float,
    reasons: list[str] | None = None,
) -> ConfidenceBreakdown:
    weights = confidence_weights()
    score = clamp(
        weights["coverage"] * coverage_score
        + weights["freshness"] * freshness_score
        + weights["source_quality"] * source_quality_score
        + weights["rank_stability"] * stability_score
    )
    return ConfidenceBreakdown(
        score=score,
        label=confidence_label(score),
        coverage_score=clamp(coverage_score),
        freshness_score=clamp(freshness_score),
        source_quality_score=clamp(source_quality_score),
        stability_score=clamp(stability_score),
        reasons=reasons or [],
    )


def evidence_adjusted_score(raw_score: float | None, confidence: float) -> float | None:
    if raw_score is None:
        return None
    return clamp(50.0 + (raw_score - 50.0) * confidence / 100.0)


def classify_score(score: float | None) -> str:
    if score is None:
        return "insufficient_evidence"
    thresholds = classification_thresholds()
    if score >= thresholds["strong_candidate"]:
        return "strong_candidate"
    if score >= thresholds["promising_candidate"]:
        return "promising_candidate"
    if score >= thresholds["watchlist"]:
        return "watchlist"
    if score >= thresholds["weak_evidence"]:
        return "weak_evidence"
    return "low_priority"


def select_recommendation(scores: list[InvestmentTypeScore]) -> Recommendation:
    eligible = sorted(
        [s for s in scores if s.eligible and s.score is not None],
        key=lambda s: s.score or -1,
        reverse=True,
    )
    if not eligible:
        return Recommendation(
            primary=RecommendationType.INSUFFICIENT_EVIDENCE,
            classification="insufficient_evidence",
            decision_reason="No investment type had all required pillars.",
        )
    first = eligible[0]
    second = eligible[1] if len(eligible) > 1 else None
    if first.score is None or first.score < 50:
        return Recommendation(
            primary=RecommendationType.WATCHLIST,
            secondary=first.investment_type,
            classification=classify_score(first.score),
            decision_reason="No eligible investment type exceeded the watchlist threshold.",
        )
    is_hybrid = bool(
        second
        and second.score is not None
        and first.score >= 60
        and second.score >= 60
        and abs(first.score - second.score) < 5
    )
    reason = f"{first.investment_type.value} produced the highest eligible score ({first.score:.1f})."
    if is_hybrid and second is not None:
        reason += f" {second.investment_type.value} was within five points ({second.score:.1f})."
    return Recommendation(
        primary=first.investment_type,
        secondary=second.investment_type if second else None,
        is_hybrid=is_hybrid,
        classification=classify_score(first.score),
        decision_reason=reason,
    )


def score_airport(
    pillars: AirportPillars,
    *,
    coverage_score: float = 100,
    freshness_score: float = 100,
    source_quality_score: float = 90,
    stability_score: float = 80,
    confidence_reasons: list[str] | None = None,
    dataset_version: str | None = None,
    assumptions: list[str] | None = None,
    warnings: list[str] | None = None,
    missing_data: list[str] | None = None,
) -> AirportScoringResult:
    investment_scores = calculate_investment_scores(pillars)
    recommendation = select_recommendation(investment_scores)
    raw = max((s.score for s in investment_scores if s.eligible and s.score is not None), default=None)
    confidence = calculate_confidence(
        coverage_score=coverage_score,
        freshness_score=freshness_score,
        source_quality_score=source_quality_score,
        stability_score=stability_score,
        reasons=confidence_reasons,
    )
    adjusted = evidence_adjusted_score(raw, confidence.score)
    available_pillars = {
        name: value
        for name, value in pillars.model_dump().items()
        if name not in {"airport_code", "airport_name", "peer_group"} and isinstance(value, (int, float))
    }
    drivers = [name for name, _ in sorted(available_pillars.items(), key=lambda kv: kv[1], reverse=True)[:3]]
    limiters = [name for name, _ in sorted(available_pillars.items(), key=lambda kv: kv[1])[:2]]
    return AirportScoringResult(
        airport_code=pillars.airport_code,
        airport_name=pillars.airport_name,
        peer_group=pillars.peer_group,
        raw_opportunity_score=raw,
        evidence_adjusted_score=adjusted,
        existing_unmet_demand_index=calculate_existing_unmet_demand(pillars),
        regional_access_demand_index=calculate_regional_access_demand(pillars),
        confidence=confidence,
        recommendation=recommendation,
        pillars=pillars,
        investment_scores=investment_scores,
        top_positive_drivers=drivers,
        limiting_factors=limiters,
        assumptions=assumptions or [],
        warnings=warnings or [],
        missing_data=missing_data or [],
        scoring_model_version=MODEL_VERSION,
        dataset_version=dataset_version,
    )
