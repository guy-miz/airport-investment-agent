from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class MetricStatus(str, Enum):
    OBSERVED = "observed"
    CALCULATED = "calculated"
    ESTIMATED = "estimated"
    SCENARIO = "scenario"
    UNAVAILABLE = "unavailable"


class ConfidenceLabel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class RecommendationType(str, Enum):
    TERMINAL_EXPANSION = "terminal_expansion"
    GATE_EXPANSION = "gate_expansion"
    AIRFIELD_EXPANSION = "airfield_expansion"
    INTERNATIONAL_FACILITIES = "international_facilities"
    REGIONAL_ACCESS = "regional_access"
    OPERATIONAL_OPTIMIZATION = "operational_optimization"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    WATCHLIST = "watchlist"


class MetricValue(BaseModel):
    value: float | None = None
    status: MetricStatus = MetricStatus.UNAVAILABLE
    source_id: str | None = None
    source_quality: float = Field(default=0.0, ge=0, le=100)
    as_of_date: date | None = None
    notes: list[str] = Field(default_factory=list)

    @field_validator("value")
    @classmethod
    def unavailable_has_no_value(cls, value: float | None, info: Any) -> float | None:
        return value


class PillarScore(BaseModel):
    name: str
    score: float | None = Field(default=None, ge=0, le=100)
    coverage: float = Field(default=0.0, ge=0, le=1)
    status: str = "unavailable"
    missing_metrics: list[str] = Field(default_factory=list)
    effective_weights: dict[str, float] = Field(default_factory=dict)
    contributions: dict[str, float] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


class AirportPillars(BaseModel):
    airport_code: str
    airport_name: str | None = None
    peer_group: str | None = None
    demand_momentum: float | None = Field(default=None, ge=0, le=100)
    terminal_pressure: float | None = Field(default=None, ge=0, le=100)
    gate_pressure: float | None = Field(default=None, ge=0, le=100)
    airfield_pressure: float | None = Field(default=None, ge=0, le=100)
    operational_friction: float | None = Field(default=None, ge=0, le=100)
    market_potential: float | None = Field(default=None, ge=0, le=100)
    tourism_access_gap: float | None = Field(default=None, ge=0, le=100)
    international_potential: float | None = Field(default=None, ge=0, le=100)
    external_demand: float | None = Field(default=None, ge=0, le=100)
    traffic_scale: float | None = Field(default=None, ge=0, le=100)


class InvestmentTypeScore(BaseModel):
    investment_type: RecommendationType
    score: float | None = Field(default=None, ge=0, le=100)
    eligible: bool = False
    formula_components: dict[str, float] = Field(default_factory=dict)
    missing_requirements: list[str] = Field(default_factory=list)


class Recommendation(BaseModel):
    primary: RecommendationType
    secondary: RecommendationType | None = None
    is_hybrid: bool = False
    classification: str
    decision_reason: str


class ConfidenceBreakdown(BaseModel):
    score: float = Field(ge=0, le=100)
    label: ConfidenceLabel
    coverage_score: float = Field(ge=0, le=100)
    freshness_score: float = Field(ge=0, le=100)
    source_quality_score: float = Field(ge=0, le=100)
    stability_score: float = Field(ge=0, le=100)
    reasons: list[str] = Field(default_factory=list)


class AirportScoringResult(BaseModel):
    airport_code: str
    airport_name: str | None = None
    peer_group: str | None = None
    raw_opportunity_score: float | None = Field(default=None, ge=0, le=100)
    evidence_adjusted_score: float | None = Field(default=None, ge=0, le=100)
    existing_unmet_demand_index: float | None = Field(default=None, ge=0, le=100)
    regional_access_demand_index: float | None = Field(default=None, ge=0, le=100)
    confidence: ConfidenceBreakdown
    recommendation: Recommendation
    pillars: AirportPillars
    investment_scores: list[InvestmentTypeScore]
    top_positive_drivers: list[str] = Field(default_factory=list)
    limiting_factors: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    missing_data: list[str] = Field(default_factory=list)
    scoring_model_version: str = "1.0"
    dataset_version: str | None = None


class ScenarioChange(BaseModel):
    metric: str
    operation: str
    value: float


class ScenarioInput(BaseModel):
    airport_code: str
    changes: list[ScenarioChange]
    assumptions: list[str] = Field(default_factory=list)


class ScenarioResult(BaseModel):
    baseline: AirportScoringResult
    scenario: AirportScoringResult
    score_delta: float | None
    recommendation_changed: bool
    changed_pillars: dict[str, float]
    assumption_log: list[str]
