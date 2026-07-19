"""Raw-feature scenario dependency engine.

Applies validated raw-feature changes (set/add/increase_pct/decrease_pct), recalculates every
dependent KPI against the BASELINE peer distributions (never renormalizing the national market),
rebuilds the affected pillars and rescores the airport. The baseline is never mutated: all inputs
are read fresh from the packaged snapshot and copied.

Honest refusals (INVALID_SCENARIO):
- gate changes: no verified active-gate baseline exists, so "add N gates" cannot be converted
  into a capacity effect without fabricating a denominator;
- tourism-demand changes: the tourism evidence layer is not yet ingested.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import pandas as pd

from .kpi_map import PILLAR_METRIC_MAP
from .models import AirportPillars, ScenarioChange, ScenarioResult
from .normalization import percentile_rank
from .pillars import PILLAR_SPECS, calculate_pillar_score
from .repository import AirportRepository
from .scoring import score_airport


class InvalidScenario(ValueError):
    """Raised when a requested change cannot be honestly simulated."""


REFUSED_METRICS = {
    "active_gates": "Gate scenarios require a verified active-gate baseline with an as-of date; none is curated, and converting gates into an arbitrary capacity percentage would fabricate evidence.",
    "gates": "Gate scenarios require a verified active-gate baseline with an as-of date; none is curated, and converting gates into an arbitrary capacity percentage would fabricate evidence.",
    "tourism_demand": "Tourism-demand scenarios are not yet supported by the dependency engine; the tourism KPIs are packaged but their recalculation rules are not implemented.",
    "tourism_growth": "Tourism-demand scenarios are not yet supported by the dependency engine; the tourism KPIs are packaged but their recalculation rules are not implemented.",
}

# raw metric -> KPI score columns that must be recalculated
DEPENDENCY_MAP: dict[str, tuple[str, ...]] = {
    "annual_passengers": (
        "passenger_growth_score",
        "terminal_throughput_scale",
        "traffic_scale",
        "load_factor_score",
        "capacity_growth_gap",
    ),
    "seat_capacity": ("load_factor_score", "capacity_growth_gap"),
    "annual_departures": ("departure_growth_score", "operations_per_runway"),
    "runway_count": ("operations_per_runway",),
    "delayed_flight_rate_pct": ("delayed_flight_rate",),
    "avg_departure_delay_min": ("avg_departure_delay",),
    "cancellation_rate_pct": ("cancellation_rate",),
    "diversion_rate_pct": ("diversion_rate",),
    "avg_taxi_out_min": ("taxi_out_pressure",),
    "nas_delay_share_pct": ("nas_delay_pressure",),
    "long_haul_share_pct": ("long_haul_departure_share",),
}
RATE_METRICS = {"delayed_flight_rate_pct", "cancellation_rate_pct", "diversion_rate_pct", "nas_delay_share_pct", "long_haul_share_pct"}


def apply_operation(baseline: float, operation: str, value: float) -> float:
    if operation == "set":
        return float(value)
    if operation == "add":
        return baseline + float(value)
    if operation == "increase_pct":
        return baseline * (1 + float(value) / 100.0)
    if operation == "decrease_pct":
        return baseline * (1 - float(value) / 100.0)
    raise InvalidScenario(f"Unsupported scenario operation: {operation}")


@dataclass
class _Baseline:
    raw: dict[str, float]
    kpi_row: dict[str, Any]
    pillar_row: dict[str, Any]
    peer_group: str


class RawScenarioEngine:
    def __init__(self, repository: AirportRepository) -> None:
        self.repo = repository

    # ---------- baseline assembly ----------

    def _load_baseline(self, airport_code: str) -> _Baseline:
        kpi_table = self.repo.kpi_scores()
        if kpi_table.empty:
            raise InvalidScenario("The packaged snapshot has no KPI layer; rebuild the snapshot first.")
        kpi_match = kpi_table[kpi_table["airport_code"].str.upper() == airport_code.upper()]
        if kpi_match.empty:
            raise InvalidScenario(f"{airport_code.upper()} has no packaged KPI evidence.")
        kpi_row = kpi_match.iloc[0].to_dict()
        pillar_rows = self.repo.pillar_features(airport_codes=[airport_code])
        if pillar_rows.empty:
            raise InvalidScenario(f"{airport_code.upper()} has no packaged pillar features.")
        pillar_row = pillar_rows.iloc[0].to_dict()

        profile = self.repo.airport_profile(airport_code) or {}
        traffic = self.repo.traffic_profile(airport_code)
        congestion = self.repo.congestion_profile(airport_code) or {}
        runway = self.repo.runway_profile(airport_code) or {}

        def traffic_value(year: int, column: str) -> float | None:
            if traffic.empty:
                return None
            row = traffic[traffic["year"] == year]
            if row.empty or pd.isna(row.iloc[0][column]):
                return None
            return float(row.iloc[0][column])

        raw: dict[str, float] = {}

        def put(name: str, value: Any) -> None:
            if value is not None and not (isinstance(value, float) and math.isnan(value)):
                raw[name] = float(value)

        put("passengers_2022", profile.get("enplanements_2022"))
        put("annual_passengers", profile.get("enplanements_2025"))
        put("t100_passengers_2025", traffic_value(2025, "passengers_passenger"))
        put("seats_2022", traffic_value(2022, "seats_passenger"))
        put("seat_capacity", traffic_value(2025, "seats_passenger"))
        put("departures_2022", traffic_value(2022, "departures_passenger"))
        put("annual_departures", traffic_value(2025, "departures_passenger"))
        put("departures_total_2025", traffic_value(2025, "departures_total"))
        put("runway_count", runway.get("runway_count"))
        put("delayed_flight_rate_pct", congestion.get("delayed_flight_rate_pct"))
        put("avg_departure_delay_min", congestion.get("avg_departure_delay_min"))
        put("cancellation_rate_pct", congestion.get("cancellation_rate_pct"))
        put("diversion_rate_pct", congestion.get("diversion_rate_pct"))
        put("avg_taxi_out_min", congestion.get("avg_taxi_out_min"))
        put("nas_delay_share_pct", congestion.get("nas_delay_share_pct"))
        put("long_haul_share_pct", kpi_row.get("long_haul_share_raw"))

        peer_group = str(pillar_row.get("peer_group"))
        return _Baseline(raw=raw, kpi_row=kpi_row, pillar_row=pillar_row, peer_group=peer_group)

    # ---------- peer distributions (baseline, never renormalized) ----------

    def _peer_values(self, kpi_table: pd.DataFrame, congestion_table: pd.DataFrame, peer_group: str, kpi_name: str) -> list[float]:
        congestion_columns = {
            "delayed_flight_rate": "delayed_flight_rate_pct",
            "avg_departure_delay": "avg_departure_delay_min",
            "cancellation_rate": "cancellation_rate_pct",
            "diversion_rate": "diversion_rate_pct",
            "taxi_out_pressure": "avg_taxi_out_min",
            "nas_delay_pressure": "nas_delay_share_pct",
        }
        if kpi_name in congestion_columns:
            peers = congestion_table[congestion_table["hub_category"] == peer_group]
            return peers[congestion_columns[kpi_name]].dropna().astype(float).tolist()
        kpi_columns = {
            "load_factor_score": "load_factor_raw",
            "capacity_growth_gap": "capacity_growth_gap_raw",
            "departure_growth_score": "departure_growth_raw",
            "long_haul_departure_share": "long_haul_share_raw",
        }
        log_columns = {
            "operations_per_runway": "operations_per_runway_raw",
            "terminal_throughput_scale": None,  # handled by caller with enplanement distribution
        }
        peers = kpi_table[kpi_table["hub_category"] == peer_group]
        if kpi_name in kpi_columns:
            return peers[kpi_columns[kpi_name]].dropna().astype(float).tolist()
        if kpi_name in log_columns and log_columns[kpi_name]:
            return peers[log_columns[kpi_name]].dropna().astype(float).tolist()
        raise InvalidScenario(f"No peer distribution is defined for KPI {kpi_name}")

    # ---------- KPI recomputation ----------

    def _recompute_kpis(
        self,
        raw: dict[str, float],
        base: _Baseline,
        affected: set[str],
        kpi_table: pd.DataFrame,
        congestion_table: pd.DataFrame,
        features: pd.DataFrame,
    ) -> dict[str, float | None]:
        """Return KPI score values (percentiles) for the affected KPI names."""
        peers_features = features[features["hub_category"] == base.peer_group]
        scores: dict[str, float | None] = {}
        for kpi_name in affected:
            if kpi_name == "passenger_growth_score":
                if "annual_passengers" not in raw or "passengers_2022" not in raw or raw["passengers_2022"] <= 0:
                    scores[kpi_name] = None
                    continue
                cagr = (raw["annual_passengers"] / raw["passengers_2022"]) ** (1 / 3) - 1
                absolute = raw["annual_passengers"] - raw["passengers_2022"]
                cagr_pctl = percentile_rank(cagr, peers_features["passenger_cagr_3y"].dropna().tolist())
                abs_pctl = percentile_rank(absolute, peers_features["passenger_growth_abs_3y"].dropna().tolist())
                scores[kpi_name] = 0.60 * cagr_pctl + 0.40 * abs_pctl
            elif kpi_name in {"terminal_throughput_scale", "traffic_scale"}:
                if "annual_passengers" not in raw:
                    scores[kpi_name] = None
                    continue
                peer_values = peers_features["traffic_scale_raw"].dropna().astype(float).tolist()
                scores[kpi_name] = percentile_rank(raw["annual_passengers"], peer_values, log_transform=True)
            elif kpi_name == "load_factor_score":
                seats = raw.get("seat_capacity")
                pax = raw.get("t100_passengers_2025")
                if not seats or pax is None:
                    scores[kpi_name] = None
                    continue
                scores[kpi_name] = percentile_rank(pax / seats, self._peer_values(kpi_table, congestion_table, base.peer_group, kpi_name))
            elif kpi_name == "capacity_growth_gap":
                needed = ("annual_passengers", "passengers_2022", "seat_capacity", "seats_2022")
                if any(raw.get(k) in (None, 0) for k in needed):
                    scores[kpi_name] = None
                    continue
                passenger_cagr = (raw["annual_passengers"] / raw["passengers_2022"]) ** (1 / 3) - 1
                seat_cagr = (raw["seat_capacity"] / raw["seats_2022"]) ** (1 / 3) - 1
                scores[kpi_name] = percentile_rank(passenger_cagr - seat_cagr, self._peer_values(kpi_table, congestion_table, base.peer_group, kpi_name))
            elif kpi_name == "departure_growth_score":
                if any(raw.get(k) in (None, 0) for k in ("annual_departures", "departures_2022")):
                    scores[kpi_name] = None
                    continue
                growth = (raw["annual_departures"] / raw["departures_2022"]) ** (1 / 3) - 1
                scores[kpi_name] = percentile_rank(growth, self._peer_values(kpi_table, congestion_table, base.peer_group, kpi_name))
            elif kpi_name == "operations_per_runway":
                runways = raw.get("runway_count")
                dep_total = raw.get("departures_total_2025")
                if not runways or dep_total is None:
                    scores[kpi_name] = None
                    continue
                ops = 2.0 * dep_total / runways
                scores[kpi_name] = percentile_rank(ops, self._peer_values(kpi_table, congestion_table, base.peer_group, kpi_name), log_transform=True)
            elif kpi_name == "long_haul_departure_share":
                value = raw.get("long_haul_share_pct")
                if value is None:
                    scores[kpi_name] = None
                    continue
                scores[kpi_name] = percentile_rank(value, self._peer_values(kpi_table, congestion_table, base.peer_group, kpi_name))
            else:  # congestion KPIs share one pattern
                raw_names = {
                    "delayed_flight_rate": "delayed_flight_rate_pct",
                    "avg_departure_delay": "avg_departure_delay_min",
                    "cancellation_rate": "cancellation_rate_pct",
                    "diversion_rate": "diversion_rate_pct",
                    "taxi_out_pressure": "avg_taxi_out_min",
                    "nas_delay_pressure": "nas_delay_share_pct",
                }
                raw_name = raw_names.get(kpi_name)
                if raw_name is None:
                    raise InvalidScenario(f"No recomputation rule for KPI {kpi_name}")
                value = raw.get(raw_name)
                if value is None:
                    scores[kpi_name] = None
                    continue
                scores[kpi_name] = percentile_rank(value, self._peer_values(kpi_table, congestion_table, base.peer_group, kpi_name))
        return scores

    def _pillars_from_scores(self, base: _Baseline, kpi_scores: dict[str, float | None], affected: set[str]) -> AirportPillars:
        values: dict[str, float | None] = {}
        for pillar_name, metric_map in PILLAR_METRIC_MAP.items():
            metric_scores: dict[str, float | None] = {}
            for metric_name, column in metric_map.items():
                if column is None:
                    metric_scores[metric_name] = None
                elif column in affected:
                    metric_scores[metric_name] = kpi_scores.get(column)
                else:
                    stored = base.kpi_row.get(column)
                    metric_scores[metric_name] = None if stored is None or pd.isna(stored) else float(stored)
            values[pillar_name] = calculate_pillar_score(PILLAR_SPECS[pillar_name], metric_scores).score
        if "traffic_scale" in affected:
            traffic_scale = kpi_scores.get("traffic_scale")
        else:
            stored = base.pillar_row.get("traffic_scale")
            traffic_scale = None if stored is None or pd.isna(stored) else float(stored)
        return AirportPillars(
            airport_code=str(base.pillar_row["airport_code"]),
            airport_name=base.pillar_row.get("airport_name"),
            peer_group=base.peer_group,
            external_demand=None,
            traffic_scale=traffic_scale,
            **{k: values[k] for k in PILLAR_METRIC_MAP},
        )

    # ---------- public API ----------

    def simulate(self, airport_code: str, changes: list[ScenarioChange], assumptions: list[str] | None = None) -> ScenarioResult:
        if not changes:
            raise InvalidScenario("A scenario requires at least one change.")
        expanded: list[ScenarioChange] = []
        log: list[str] = list(assumptions or [])
        for change in changes:
            metric = change.metric.strip().lower()
            if metric in REFUSED_METRICS:
                raise InvalidScenario(REFUSED_METRICS[metric])
            if metric == "delays":
                log.append("The 'delays' change applies to both the delayed-flight rate and the average departure delay.")
                expanded.append(ScenarioChange(metric="delayed_flight_rate_pct", operation=change.operation, value=change.value))
                expanded.append(ScenarioChange(metric="avg_departure_delay_min", operation=change.operation, value=change.value))
                continue
            if metric not in DEPENDENCY_MAP:
                raise InvalidScenario(
                    f"Unsupported scenario metric '{change.metric}'. Supported: {', '.join(sorted(DEPENDENCY_MAP))} (plus the 'delays' alias)."
                )
            expanded.append(ScenarioChange(metric=metric, operation=change.operation, value=change.value))

        base = self._load_baseline(airport_code)
        scenario_raw = dict(base.raw)
        affected: set[str] = set()
        for change in expanded:
            if change.metric not in scenario_raw:
                raise InvalidScenario(
                    f"{airport_code.upper()} has no packaged baseline value for '{change.metric}', so this change cannot be simulated responsibly."
                )
            updated = apply_operation(scenario_raw[change.metric], change.operation, change.value)
            if updated < 0:
                raise InvalidScenario(f"'{change.metric}' would become negative ({updated:g}).")
            if change.metric in RATE_METRICS and updated > 100:
                raise InvalidScenario(f"'{change.metric}' would exceed 100% ({updated:g}).")
            if change.metric == "annual_passengers":
                # T-100 passenger counts move with demand so load factor stays consistent (documented).
                ratio = updated / scenario_raw[change.metric] if scenario_raw[change.metric] else 1.0
                if "t100_passengers_2025" in scenario_raw:
                    scenario_raw["t100_passengers_2025"] *= ratio
                log.append("T-100 passenger volumes are scaled with the enplanement change so load factor stays consistent.")
            if change.metric == "annual_departures":
                ratio = updated / scenario_raw[change.metric] if scenario_raw[change.metric] else 1.0
                if "departures_total_2025" in scenario_raw:
                    scenario_raw["departures_total_2025"] *= ratio
                log.append("Total operations are scaled with passenger-service departures for the runway-utilization KPI.")
            scenario_raw[change.metric] = updated
            affected.update(DEPENDENCY_MAP[change.metric])
            log.append(f"{change.metric}: {change.operation} {change.value:g}")

        kpi_table = self.repo.kpi_scores()
        congestion_table = self.repo.congestion_table()
        features = self.repo.demand_features()

        baseline_scores = self._recompute_kpis(base.raw, base, affected, kpi_table, congestion_table, features)
        scenario_scores = self._recompute_kpis(scenario_raw, base, affected, kpi_table, congestion_table, features)
        baseline_pillars = self._pillars_from_scores(base, baseline_scores, affected)
        scenario_pillars = self._pillars_from_scores(base, scenario_scores, affected)

        coverage = float(base.pillar_row.get("coverage_score") or 0.0)
        dataset_version = str(base.pillar_row.get("dataset_version"))
        baseline_result = score_airport(
            baseline_pillars,
            coverage_score=coverage,
            freshness_score=90,
            source_quality_score=90,
            stability_score=80,
            dataset_version=dataset_version,
        )
        scenario_result = score_airport(
            scenario_pillars,
            coverage_score=max(0.0, coverage - 3),
            freshness_score=90,
            source_quality_score=85,
            stability_score=75,
            confidence_reasons=["Scenario values are analyst assumptions, not observed data."],
            dataset_version=dataset_version,
            assumptions=log,
            warnings=["The simulator changes analytical inputs; it does not estimate cost, schedule or ROI."],
        )
        changed_pillars: dict[str, float] = {}
        for name in list(PILLAR_METRIC_MAP) + ["traffic_scale"]:
            before = getattr(baseline_pillars, name)
            after = getattr(scenario_pillars, name)
            if before is not None and after is not None and round(after - before, 2) != 0:
                changed_pillars[name] = round(after - before, 2)
        delta = None
        if baseline_result.raw_opportunity_score is not None and scenario_result.raw_opportunity_score is not None:
            delta = round(scenario_result.raw_opportunity_score - baseline_result.raw_opportunity_score, 2)
        return ScenarioResult(
            baseline=baseline_result,
            scenario=scenario_result,
            score_delta=delta,
            recommendation_changed=baseline_result.recommendation.primary != scenario_result.recommendation.primary,
            changed_pillars=changed_pillars,
            assumption_log=log,
        )
