from __future__ import annotations

from copy import deepcopy

from .models import AirportPillars, ScenarioInput, ScenarioResult
from .scoring import score_airport


SUPPORTED_PILLAR_METRICS = set(AirportPillars.model_fields) - {"airport_code", "airport_name", "peer_group"}


def _apply(value: float | None, operation: str, amount: float) -> float:
    baseline = 0.0 if value is None else float(value)
    if operation == "set":
        return amount
    if operation == "add":
        return baseline + amount
    if operation == "increase_pct":
        return baseline * (1 + amount / 100)
    if operation == "decrease_pct":
        return baseline * (1 - amount / 100)
    raise ValueError(f"Unsupported scenario operation: {operation}")


def simulate_pillar_scenario(
    baseline_pillars: AirportPillars,
    scenario_input: ScenarioInput,
    *,
    baseline_confidence: float = 85,
    dataset_version: str = "scenario-fixture-v1",
) -> ScenarioResult:
    baseline = score_airport(
        baseline_pillars,
        coverage_score=baseline_confidence,
        freshness_score=90,
        source_quality_score=90,
        stability_score=80,
        dataset_version=dataset_version,
    )
    data = deepcopy(baseline_pillars.model_dump())
    changed: dict[str, float] = {}
    log = list(scenario_input.assumptions)
    for change in scenario_input.changes:
        if change.metric not in SUPPORTED_PILLAR_METRICS:
            raise ValueError(
                f"This fixture-level simulator accepts pillar metrics only. Unsupported: {change.metric}"
            )
        updated = max(0.0, min(100.0, _apply(data.get(change.metric), change.operation, change.value)))
        data[change.metric] = updated
        changed[change.metric] = round(updated - (getattr(baseline_pillars, change.metric) or 0.0), 2)
        log.append(f"{change.metric}: {change.operation} {change.value:g}")

    scenario_pillars = AirportPillars(**data)
    scenario = score_airport(
        scenario_pillars,
        coverage_score=max(0.0, baseline_confidence - 3),
        freshness_score=90,
        source_quality_score=85,
        stability_score=75,
        confidence_reasons=["Scenario values are assumptions, not observed data."],
        dataset_version=dataset_version,
        assumptions=log,
        warnings=["The simulator changes analytical inputs and does not estimate cost, schedule or ROI."],
    )
    delta = None
    if baseline.raw_opportunity_score is not None and scenario.raw_opportunity_score is not None:
        delta = round(scenario.raw_opportunity_score - baseline.raw_opportunity_score, 2)
    return ScenarioResult(
        baseline=baseline,
        scenario=scenario,
        score_delta=delta,
        recommendation_changed=baseline.recommendation.primary != scenario.recommendation.primary,
        changed_pillars=changed,
        assumption_log=log,
    )
