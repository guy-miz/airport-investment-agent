"""Deterministic bridge between packaged pillar features and the scoring engine.

Free of Streamlit and LLM dependencies. All numbers come from the snapshot and
airport_agent.scoring; missing pillars carry documented reasons, never zeros.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from .models import AirportPillars, AirportScoringResult, RecommendationType
from .scoring import evidence_adjusted_score, score_airport

PILLAR_MISSING_REASONS = {
    "gate_pressure": "Gate Pressure requires a verified active-gate count with an as-of date; none is curated for this airport.",
    "market_potential": "Market Potential has no usable Census/BEA catchment evidence for this airport (territories are outside the county reference).",
    "tourism_access_gap": "Tourism Access Gap has insufficient NPS/hospitality/air-access evidence for this airport.",
    "external_demand": "External Demand has no usable population-growth evidence for this airport.",
    "demand_momentum": "Demand Momentum needs FAA passenger growth plus T-100 departure growth for this airport.",
    "terminal_pressure": "Terminal Pressure needs the T-100 seat/capacity evidence for this airport.",
    "airfield_pressure": "Airfield Pressure needs NASR runways plus On-Time taxi-out/NAS evidence for this airport.",
    "operational_friction": "Operational Friction needs BTS On-Time coverage for this airport.",
    "international_potential": "International Potential needs T-100 route evidence for this airport.",
}

INVESTMENT_TYPE_ALIASES = {
    "terminal_expansion": RecommendationType.TERMINAL_EXPANSION,
    "gate_expansion": RecommendationType.GATE_EXPANSION,
    "airfield_expansion": RecommendationType.AIRFIELD_EXPANSION,
    "runway_expansion": RecommendationType.AIRFIELD_EXPANSION,
    "international_facilities": RecommendationType.INTERNATIONAL_FACILITIES,
    "regional_access": RecommendationType.REGIONAL_ACCESS,
    "operational_optimization": RecommendationType.OPERATIONAL_OPTIMIZATION,
}

PILLAR_FIELDS = (
    "demand_momentum",
    "terminal_pressure",
    "gate_pressure",
    "airfield_pressure",
    "operational_friction",
    "market_potential",
    "tourism_access_gap",
    "international_potential",
    "external_demand",
    "traffic_scale",
)


def _clean(value: Any) -> float | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    return float(value)


def score_pillar_row(row: dict[str, Any]) -> AirportScoringResult:
    pillar_values = {name: _clean(row.get(name)) for name in PILLAR_FIELDS}
    pillars = AirportPillars(
        airport_code=row["airport_code"],
        airport_name=row.get("airport_name"),
        peer_group=row.get("peer_group") or row.get("hub_category"),
        **pillar_values,
    )
    missing = [
        f"{name}: {PILLAR_MISSING_REASONS[name]}"
        for name in PILLAR_FIELDS
        if name != "traffic_scale" and pillar_values.get(name) is None and name in PILLAR_MISSING_REASONS
    ]
    available = int(row.get("available_pillars") or 0)
    # docs/scoring-methodology.md "Confidence" source-quality anchors: 90 for a calculation from
    # official government values, 60 for a public community source. OSM/Overpass ski evidence is
    # community-maintained, so any airport whose Tourism Access Gap score it actually influenced
    # gets the lower anchor for the whole airport (confidence has no per-pillar granularity here).
    ski_evidence_used = bool(row.get("ski_evidence_used"))
    source_quality_score = 60.0 if ski_evidence_used else 90.0
    confidence_reasons = [
        f"{available} of 8 scorable pillars have packaged evidence.",
        "Freshness reflects preliminary 2025 FAA data and a trailing-12-month On-Time window.",
        "Rank-stability sensitivity analysis is not yet implemented; a fixed conservative value is used.",
    ]
    if ski_evidence_used:
        confidence_reasons.append(
            "Includes community-maintained OpenStreetMap ski-resort evidence, which carries the public-community-source quality anchor (60) rather than 90."
        )
    return score_airport(
        pillars,
        coverage_score=float(row.get("coverage_score") or 0.0),
        freshness_score=90,
        source_quality_score=source_quality_score,
        stability_score=80,
        confidence_reasons=confidence_reasons,
        dataset_version=row.get("dataset_version"),
        assumptions=["Peer normalization is national within FAA hub categories, computed before any regional filtering."],
        warnings=[],
        missing_data=missing,
    )


def rank_scored_airports(
    results: list[AirportScoringResult],
    *,
    investment_type: str = "best_overall",
    minimum_confidence: float = 0.0,
    top_k: int = 5,
) -> dict[str, Any]:
    """Deterministic ranking by Evidence-Adjusted Score for one investment type or best overall."""
    requested = investment_type.strip().lower()
    target_type = INVESTMENT_TYPE_ALIASES.get(requested)
    eligible: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for result in results:
        if result.confidence.score < minimum_confidence:
            excluded.append(
                {
                    "airport_code": result.airport_code,
                    "reason": f"Confidence {result.confidence.score:.1f} is below the requested minimum {minimum_confidence:g}.",
                }
            )
            continue
        if target_type is None:
            raw = result.raw_opportunity_score
            adjusted = result.evidence_adjusted_score
            type_label = result.recommendation.primary.value
            missing_requirements: list[str] = []
        else:
            type_score = next(s for s in result.investment_scores if s.investment_type == target_type)
            raw = type_score.score if type_score.eligible else None
            adjusted = evidence_adjusted_score(raw, result.confidence.score)
            type_label = target_type.value
            missing_requirements = type_score.missing_requirements
        if raw is None:
            reason = (
                "No investment type has all required pillar evidence."
                if target_type is None
                else f"Missing required pillars: {', '.join(missing_requirements)}."
            )
            excluded.append({"airport_code": result.airport_code, "reason": reason})
            continue
        top_driver = result.top_positive_drivers[0] if result.top_positive_drivers else None
        eligible.append(
            {
                "airport_code": result.airport_code,
                "airport_name": result.airport_name,
                "peer_group": result.peer_group,
                "raw_score": raw,
                "evidence_adjusted_score": adjusted,
                "confidence": result.confidence.score,
                "confidence_label": result.confidence.label.value,
                "recommendation": result.recommendation.primary.value,
                "ranked_investment_type": type_label,
                "classification": result.recommendation.classification,
                "existing_unmet_demand_index": result.existing_unmet_demand_index,
                "top_driver": top_driver,
            }
        )
    eligible.sort(key=lambda item: (item["evidence_adjusted_score"], item["raw_score"]), reverse=True)
    for position, item in enumerate(eligible, start=1):
        item["rank"] = position
    return {"eligible": eligible[:top_k], "excluded": excluded, "requested_investment_type": requested}
