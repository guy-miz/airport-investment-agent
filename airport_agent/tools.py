from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

import pandas as pd
from pydantic import BaseModel, Field

from .config import long_haul_threshold_miles as config_long_haul_threshold
from .explanations import ExplanationEngine
from .models import ScenarioChange
from .repository import AirportRepository
from .scenario_engine import InvalidScenario, RawScenarioEngine
from .scoring_service import INVESTMENT_TYPE_ALIASES, rank_scored_airports, score_pillar_row
from .sensitivity import analyze_sensitivity


class ResolveScopeInput(BaseModel):
    airport_mentions: list[str] = Field(default_factory=list)
    region: str | None = None


class MetricsInput(BaseModel):
    airport_codes: list[str]
    metrics: list[str]
    long_haul_threshold_miles: int = Field(default_factory=config_long_haul_threshold, ge=500, le=5000)


class RankInput(BaseModel):
    region: str | None = None
    state_codes: list[str] = Field(default_factory=list)
    airport_codes: list[str] = Field(default_factory=list)
    investment_type: str = "best_overall"
    top_k: int = Field(default=5, ge=1, le=25)
    minimum_confidence: float = Field(default=0, ge=0, le=100)


class CompareInput(BaseModel):
    airport_codes: list[str] = Field(min_length=2, max_length=5)
    comparison_focus: str = "demand"


class DiagnoseInput(BaseModel):
    airport_code: str
    focus: str = "all"


class ScenarioToolInput(BaseModel):
    airport_code: str
    changes: list[dict[str, Any]]


class MarketDiscoveryInput(BaseModel):
    region: str | None = None
    state_codes: list[str] = Field(default_factory=list)
    top_k: int = Field(default=10, ge=1, le=25)
    minimum_confidence: float = Field(default=0, ge=0, le=100)


class ExplainInput(BaseModel):
    analysis_id: str
    explanation_type: str = "summary"
    target_investment_type: str | None = None
    target_airport: str | None = None


@dataclass
class AnalysisStore:
    results: dict[str, dict[str, Any]] = field(default_factory=dict)

    def save(self, analysis_type: str, result: dict[str, Any], inputs: dict[str, Any]) -> str:
        analysis_id = f"{analysis_type}_{uuid.uuid4().hex[:8]}"
        self.results[analysis_id] = {
            "analysis_id": analysis_id,
            "analysis_type": analysis_type,
            "inputs": inputs,
            "result": result,
            "assumptions": [],
            "warnings": [],
            "missing_data": [],
        }
        return analysis_id

    def attach(self, analysis_id: str, env: dict[str, Any]) -> None:
        """Copy envelope-level metadata onto the stored analysis so explanations can read it."""
        stored = self.results.get(analysis_id)
        if stored is not None:
            for key in ("assumptions", "warnings", "missing_data"):
                stored[key] = env.get(key, [])


class AirportTools:
    SUPPORTED_REAL_METRICS = {
        "annual_enplanements",
        "passenger_cagr_3y",
        "passenger_growth_pct_3y",
        "passenger_growth_abs_3y",
        "demand_momentum_score",
        "demand_confidence_score",
    }

    def __init__(self, repository: AirportRepository | None = None, store: AnalysisStore | None = None) -> None:
        self.repo = repository or AirportRepository()
        self.store = store or AnalysisStore()

    @staticmethod
    def _envelope(result: dict[str, Any], *, assumptions=None, warnings=None, missing_data=None, confidence=None, data_period=None, dataset_version=None):
        return {
            "status": "success",
            "result": result,
            "assumptions": assumptions or [],
            "warnings": warnings or [],
            "missing_data": missing_data or [],
            "confidence": confidence,
            "data_period": data_period or {"start": "2022-01-01", "end": "2025-12-31"},
            "dataset_version": dataset_version or "faa-enplanements-2022-2025-prelim-v1",
        }

    def resolve_airport_scope(self, args: ResolveScopeInput) -> dict[str, Any]:
        resolved = []
        ambiguities = []
        assumptions = []
        aliases = {"LA": "LAX", "LOS ANGELES AIRPORT": "LAX", "SANTA ANA": "SNA", "ANCHORAGE": "ANC"}
        for mention in args.airport_mentions:
            query = aliases.get(mention.strip().upper(), mention)
            matches = self.repo.resolve_airport(query)
            if matches.empty:
                ambiguities.append({"input": mention, "reason": "No commercial-service airport matched."})
                continue
            best = matches.iloc[0].to_dict()
            resolved.append(
                {
                    "input": mention,
                    "airport_code": best["airport_code"],
                    "airport_name": best["airport_name"],
                    "city": best["city"],
                    "state_code": best["state_code"],
                    "resolution_confidence": round(float(best["resolution_confidence"]), 2),
                }
            )
            if mention.strip().upper() != str(best["airport_code"]).upper():
                assumptions.append(f"'{mention}' was interpreted as {best['airport_code']} — {best['airport_name']}.")
        scope_airports = []
        if args.region:
            scope_airports = self.repo.list_airports(region=args.region)["airport_code"].tolist()
        result = {"resolved_airports": resolved, "scope_airport_codes": scope_airports, "ambiguities": ambiguities}
        analysis_id = self.store.save("resolve", result, args.model_dump())
        env = self._envelope(result, assumptions=assumptions)
        env["analysis_id"] = analysis_id
        self.store.attach(analysis_id, env)
        return env

    def get_airport_metrics(self, args: MetricsInput) -> dict[str, Any]:
        airports = []
        missing = []
        for code in args.airport_codes:
            profile = self.repo.airport_profile(code)
            if profile is None:
                airports.append({"airport_code": code.upper(), "error": "AIRPORT_NOT_FOUND"})
                continue
            history = self.repo.enplanement_history(code).to_dict("records")
            values = {}
            for metric in args.metrics:
                if metric == "annual_enplanements":
                    values[metric] = {"value": profile.get("enplanements_2025"), "unit": "enplanements", "status": "observed", "is_preliminary": True}
                elif metric in self.SUPPORTED_REAL_METRICS:
                    values[metric] = {"value": profile.get(metric), "status": "calculated"}
                elif metric == "long_haul_departure_share":
                    share = self.repo.long_haul_share(code, threshold_miles=args.long_haul_threshold_miles)
                    if share is None:
                        values[metric] = {"value": None, "status": "unavailable"}
                        missing.append(f"{code.upper()}: long-haul share requires the BTS T-100 layer, which has no passenger departures for this airport.")
                    else:
                        values[metric] = {
                            "value": share["share_pct"],
                            "unit": "percent",
                            "status": "calculated",
                            "year": share["year"],
                            "threshold_miles": share["threshold_miles"],
                            "numerator_departures": share["numerator_departures"],
                            "denominator_departures": share["denominator_departures"],
                            "definition": share["basis"],
                            "available_years": share["available_years"],
                            "source_id": "BTS_T100_SEGMENT_2022_2025",
                            "dataset_version": share["dataset_version"],
                        }
                elif metric == "international_departure_share":
                    traffic = self.repo.traffic_profile(code)
                    usable = traffic[traffic["departures_passenger"] > 0] if not traffic.empty else traffic
                    if usable.empty:
                        values[metric] = {"value": None, "status": "unavailable"}
                        missing.append(f"{code.upper()}: international share requires the BTS T-100 layer, which has no passenger departures for this airport.")
                    else:
                        latest = usable.iloc[-1]
                        values[metric] = {
                            "value": None if pd.isna(latest["intl_departure_share_pct"]) else float(latest["intl_departure_share_pct"]),
                            "unit": "percent",
                            "status": "calculated",
                            "year": int(latest["year"]),
                            "definition": "Share of performed passenger-service departures whose destination country is not US.",
                            "source_id": "BTS_T100_SEGMENT_2022_2025",
                            "dataset_version": latest["dataset_version"],
                        }
                elif metric in {"catchment_population", "catchment_income_per_capita"}:
                    catchment = self.repo.catchment_profile(code)
                    source_column = "catchment_population_2025" if metric == "catchment_population" else "income_per_capita_2024"
                    if catchment is None or catchment.get(source_column) is None:
                        values[metric] = {"value": None, "status": "unavailable"}
                        missing.append(f"{code.upper()}: {metric} requires the Census/BEA catchment layer, which has no record for this airport.")
                    else:
                        values[metric] = {
                            "value": float(catchment[source_column]),
                            "unit": "people" if metric == "catchment_population" else "USD",
                            "status": "estimated",
                            "definition": f"Estimated {catchment['radius_km']:g} km catchment via county internal points ({catchment['catchment_method']}, {int(catchment['counties_included'])} counties).",
                            "source_id": "CENSUS_POPEST_V2025" if metric == "catchment_population" else "BEA_CAGDP1_CAINC1",
                            "dataset_version": catchment["dataset_version"],
                        }
                elif metric in {"runway_count", "longest_runway_ft"}:
                    runway = self.repo.runway_profile(code)
                    if runway is None:
                        values[metric] = {"value": None, "status": "unavailable"}
                        missing.append(f"{code.upper()}: {metric} requires the FAA NASR runway layer, which has no record for this airport.")
                    else:
                        raw_value = runway["runway_count"] if metric == "runway_count" else runway["longest_runway_ft"]
                        values[metric] = {
                            "value": None if raw_value is None else float(raw_value),
                            "unit": "runways" if metric == "runway_count" else "feet",
                            "status": "observed",
                            "as_of_date": runway["effective_date"],
                            "definition": "Land runways at the operational airport site; water lanes counted separately."
                            if metric == "runway_count"
                            else "Length of the longest land runway.",
                            "water_runway_count": int(runway["water_runway_count"]),
                            "source_id": "FAA_NASR_APT",
                            "dataset_version": runway["dataset_version"],
                        }
                elif metric in self.CONGESTION_METRICS:
                    column, unit, percentile_column = self.CONGESTION_METRICS[metric]
                    congestion = self.repo.congestion_profile(code)
                    if congestion is None or congestion.get(column) is None:
                        values[metric] = {"value": None, "status": "unavailable"}
                        missing.append(f"{code.upper()}: {metric} requires BTS On-Time coverage that is not available for this airport.")
                    else:
                        values[metric] = {
                            "value": float(congestion[column]),
                            "unit": unit,
                            "status": "calculated",
                            "period": {"start": congestion["period_start"], "end": congestion["period_end"]},
                            "months_covered": int(congestion["months_covered"]),
                            "peer_percentile": congestion.get(percentile_column),
                            "peer_group": congestion["hub_category"],
                            "source_id": "BTS_ONTIME_TTM",
                            "dataset_version": congestion["dataset_version"],
                        }
                else:
                    values[metric] = {"value": None, "status": "unavailable"}
                    missing.append(f"{code.upper()}: {metric} requires a data connector not included in the packaged snapshot.")
            airports.append({"airport_code": code.upper(), "airport_name": profile["airport_name"], "metrics": values, "history": history})
        result = {"airports": airports}
        analysis_id = self.store.save("metrics", result, args.model_dump())
        env = self._envelope(
            result,
            assumptions=["2025 FAA enplanement figures are preliminary."],
            warnings=["The packaged snapshot supports FAA passenger-demand and BTS T-100 route/long-haul metrics; congestion, runway, catchment and tourism layers are not yet ingested."],
            missing_data=sorted(set(missing)),
        )
        env["analysis_id"] = analysis_id
        self.store.attach(analysis_id, env)
        return env

    def _demand_screen_ranking(self, args: RankInput) -> tuple[list[dict[str, Any]], list[str]]:
        df = self.repo.rank_demand(
            region=args.region,
            state_codes=args.state_codes or None,
            airport_codes=args.airport_codes or None,
            top_k=args.top_k,
            minimum_confidence=args.minimum_confidence,
        )
        ranking = []
        for i, row in df.reset_index(drop=True).iterrows():
            ranking.append(
                {
                    "rank": i + 1,
                    "airport_code": row.airport_code,
                    "airport_name": row.airport_name,
                    "city": row.city,
                    "state_code": row.state_code,
                    "hub_category": row.hub_category,
                    "latest_enplanements": None if pd.isna(row.latest_enplanements) else int(row.latest_enplanements),
                    "passenger_cagr_3y_pct": None if pd.isna(row.passenger_cagr_3y) else round(float(row.passenger_cagr_3y) * 100, 2),
                    "passenger_growth_abs_3y": None if pd.isna(row.passenger_growth_abs_3y) else int(row.passenger_growth_abs_3y),
                    "demand_momentum_score": round(float(row.demand_momentum_score), 2),
                    "confidence": round(float(row.demand_confidence_score), 2),
                    "evidence_adjusted_score": round(float(row.demand_evidence_adjusted_score), 2),
                }
            )
        warnings = [
            "This is a verified passenger-demand screen, not a complete capacity-investment ranking.",
        ]
        return ranking, warnings

    def rank_airports(self, args: RankInput) -> dict[str, Any]:
        pillar_rows = self.repo.pillar_features(
            region=args.region,
            state_codes=args.state_codes or None,
            airport_codes=args.airport_codes or None,
        )
        assumptions = ["2025 FAA enplanement figures are preliminary.", "Scores are normalized within FAA hub categories."]
        requested = args.investment_type.strip().lower()
        if not pillar_rows.empty and (requested == "best_overall" or requested in INVESTMENT_TYPE_ALIASES):
            results = [score_pillar_row(row) for row in pillar_rows.to_dict("records")]
            ranked = rank_scored_airports(
                results,
                investment_type=requested,
                minimum_confidence=args.minimum_confidence,
                top_k=args.top_k,
            )
            if ranked["eligible"]:
                identity = pillar_rows.set_index("airport_code")
                for item in ranked["eligible"]:
                    row = identity.loc[item["airport_code"]]
                    item["city"] = row["city"]
                    item["state_code"] = row["state_code"]
                result = {
                    "ranking": ranked["eligible"],
                    "excluded_airports": ranked["excluded"][:25],
                    "ranking_type": "capacity-investment opportunity (evidence-adjusted)",
                    "requested_investment_type": args.investment_type,
                    "peer_group_method": "FAA hub category",
                    "scoring_model_version": results[0].scoring_model_version,
                }
                analysis_id = self.store.save("rank", result, args.model_dump())
                warnings = [
                    "Tourism Access and verified gate-count evidence are not yet ingested; scores use the available pillar evidence and confidence reflects that coverage.",
                    "Catchment population/economics are estimated 50 km county-centroid aggregates, labeled as such in the sources.",
                ]
                if requested != "best_overall":
                    warnings.append("Airports missing required pillar evidence for this investment type are excluded and listed with reasons.")
                env = self._envelope(
                    result,
                    assumptions=assumptions,
                    warnings=warnings,
                    missing_data=sorted({m for r in results for m in r.missing_data}),
                    dataset_version=str(pillar_rows.iloc[0]["dataset_version"]),
                )
                env["analysis_id"] = analysis_id
                return env
            # No airport is eligible for the requested type: fall back to the labeled demand screen.
            demand_ranking, demand_warnings = self._demand_screen_ranking(args)
            result = {
                "ranking": demand_ranking,
                "excluded_airports": ranked["excluded"][:25],
                "ranking_type": "nationwide passenger-demand screening (fallback)",
                "requested_investment_type": args.investment_type,
                "peer_group_method": "FAA hub category",
            }
            analysis_id = self.store.save("rank", result, args.model_dump())
            warnings = demand_warnings + [
                f"No airport in scope is currently eligible for a {args.investment_type} score; the exclusion reasons list the missing pillar evidence.",
            ]
            env = self._envelope(result, assumptions=assumptions, warnings=warnings)
            env["analysis_id"] = analysis_id
            return env

        demand_ranking, demand_warnings = self._demand_screen_ranking(args)
        result = {
            "ranking": demand_ranking,
            "ranking_type": "nationwide passenger-demand screening",
            "requested_investment_type": args.investment_type,
            "peer_group_method": "FAA hub category",
        }
        analysis_id = self.store.save("rank", result, args.model_dump())
        env = self._envelope(result, assumptions=assumptions, warnings=demand_warnings)
        env["analysis_id"] = analysis_id
        self.store.attach(analysis_id, env)
        return env

    CONGESTION_FOCUSES = {"congestion", "delays", "delay", "operations", "operational"}
    # metric name -> (ttm column, unit, peer-percentile column)
    CONGESTION_METRICS = {
        "delayed_flight_rate_pct": ("delayed_flight_rate_pct", "percent", "delayed_rate_percentile"),
        "avg_departure_delay_minutes": ("avg_departure_delay_min", "minutes", "avg_delay_percentile"),
        "avg_taxi_out_minutes": ("avg_taxi_out_min", "minutes", "taxi_out_percentile"),
        "cancellation_rate_pct": ("cancellation_rate_pct", "percent", "cancellation_percentile"),
        "nas_delay_share_pct": ("nas_delay_share_pct", "percent", "nas_share_percentile"),
    }

    def compare_airports(self, args: CompareInput) -> dict[str, Any]:
        focus = args.comparison_focus.strip().lower()
        wants_congestion = focus in self.CONGESTION_FOCUSES
        profiles = []
        missing = []
        warnings = []
        congestion_period = None
        congestion_version = None
        for code in args.airport_codes:
            profile = self.repo.airport_profile(code)
            if not profile:
                missing.append(f"{code.upper()}: airport not found in the packaged snapshot.")
                continue
            entry = {
                "airport_code": code.upper(),
                "airport_name": profile["airport_name"],
                "hub_category": profile["hub_category"],
                "latest_enplanements": profile.get("enplanements_2025"),
                "passenger_cagr_3y_pct": None if profile.get("passenger_cagr_3y") is None else round(profile["passenger_cagr_3y"] * 100, 2),
                "passenger_growth_abs_3y": profile.get("passenger_growth_abs_3y"),
                "demand_momentum_score": profile.get("demand_momentum_score"),
                "demand_evidence_adjusted_score": profile.get("demand_evidence_adjusted_score"),
            }
            if wants_congestion:
                congestion = self.repo.congestion_profile(code)
                if congestion is None:
                    entry["congestion"] = None
                    missing.append(f"{code.upper()}: no BTS On-Time coverage in the packaged trailing-12-month window.")
                else:
                    congestion_period = {"start": congestion["period_start"], "end": congestion["period_end"]}
                    congestion_version = congestion["dataset_version"]
                    entry["congestion"] = {
                        "period": congestion_period,
                        "months_covered": int(congestion["months_covered"]),
                        "departures": int(congestion["departures"]),
                        "raw": {
                            "delayed_flight_rate_pct": congestion["delayed_flight_rate_pct"],
                            "avg_departure_delay_min": congestion["avg_departure_delay_min"],
                            "avg_taxi_out_min": congestion["avg_taxi_out_min"],
                            "cancellation_rate_pct": congestion["cancellation_rate_pct"],
                            "diversion_rate_pct": congestion["diversion_rate_pct"],
                            "nas_delay_share_pct": congestion["nas_delay_share_pct"],
                        },
                        "peer_percentiles": {
                            "delayed_rate_percentile": congestion["delayed_rate_percentile"],
                            "avg_delay_percentile": congestion["avg_delay_percentile"],
                            "taxi_out_percentile": congestion["taxi_out_percentile"],
                            "cancellation_percentile": congestion["cancellation_percentile"],
                            "nas_share_percentile": congestion["nas_share_percentile"],
                        },
                        "peer_group": congestion["hub_category"],
                    }
            profiles.append(entry)
        if wants_congestion:
            hub_categories = {p["hub_category"] for p in profiles}
            if len(hub_categories) > 1:
                warnings.append(
                    "Compared airports are in different FAA hub categories "
                    f"({', '.join(sorted(hub_categories))}); percentiles are relative to each airport's own national peer group, so compare raw values for absolute congestion and percentiles for peer-relative pressure."
                )
            if any(p.get("congestion") is None for p in profiles):
                warnings.append("Congestion metrics are unavailable for some airports and are not inferred.")
        elif focus != "demand":
            missing.append(f"{args.comparison_focus} comparison requires an enrichment layer that is not yet packaged.")
            warnings.append("Demand metrics are shown as the verified fallback; unavailable metrics are not inferred.")
        result = {"comparison_focus": args.comparison_focus, "airports": profiles}
        analysis_id = self.store.save("compare", result, args.model_dump())
        env = self._envelope(
            result,
            warnings=warnings,
            missing_data=missing,
            data_period=congestion_period if wants_congestion and congestion_period else None,
            dataset_version=congestion_version if wants_congestion and congestion_version else None,
        )
        env["analysis_id"] = analysis_id
        self.store.attach(analysis_id, env)
        return env

    def diagnose_airport_opportunity(self, args: DiagnoseInput) -> dict[str, Any]:
        profile = self.repo.airport_profile(args.airport_code)
        if profile is None:
            return {"status": "error", "error": "AIRPORT_NOT_FOUND", "airport_code": args.airport_code}
        demand_screen = {
            "raw_demand_momentum": profile.get("demand_momentum_score"),
            "evidence_adjusted_demand": profile.get("demand_evidence_adjusted_score"),
            "confidence": profile.get("demand_confidence_score"),
            "passenger_cagr_3y_pct": None if profile.get("passenger_cagr_3y") is None else round(profile["passenger_cagr_3y"] * 100, 2),
            "passenger_growth_abs_3y": profile.get("passenger_growth_abs_3y"),
        }
        pillar_rows = self.repo.pillar_features(airport_codes=[args.airport_code])
        if pillar_rows.empty:
            result = {
                "airport_code": args.airport_code.upper(),
                "airport_name": profile["airport_name"],
                "demand_screen": demand_screen,
                "full_opportunity_score": None,
                "unmet_demand_index": None,
                "recommendation_type": "insufficient_capacity_evidence",
            }
            analysis_id = self.store.save("diagnose", result, args.model_dump())
            env = self._envelope(
                result,
                warnings=["Demand is observed, but unmet demand cannot be estimated responsibly without capacity and congestion evidence."],
                missing_data=["pillar feature layer for this airport"],
                confidence=profile.get("demand_confidence_score"),
            )
            env["analysis_id"] = analysis_id
            return env

        scoring = score_pillar_row(pillar_rows.iloc[0].to_dict())
        pressures = {
            "terminal_pressure": scoring.pillars.terminal_pressure,
            "gate_pressure": scoring.pillars.gate_pressure,
            "airfield_pressure": scoring.pillars.airfield_pressure,
        }
        observed_pressures = {k: v for k, v in pressures.items() if v is not None}
        constraint_order = sorted(observed_pressures, key=lambda k: observed_pressures[k], reverse=True)
        result = {
            "airport_code": scoring.airport_code,
            "airport_name": profile["airport_name"],
            "demand_screen": demand_screen,
            "full_opportunity_score": scoring.raw_opportunity_score,
            "evidence_adjusted_score": scoring.evidence_adjusted_score,
            "unmet_demand_index": scoring.existing_unmet_demand_index,
            "recommendation_type": scoring.recommendation.primary.value,
            "recommendation": scoring.recommendation.model_dump(mode="json"),
            "classification": scoring.recommendation.classification,
            "primary_constraint": constraint_order[0] if constraint_order else None,
            "secondary_constraint": constraint_order[1] if len(constraint_order) > 1 else None,
            "pillars": {name: getattr(scoring.pillars, name) for name in (
                "demand_momentum", "terminal_pressure", "gate_pressure", "airfield_pressure",
                "operational_friction", "market_potential", "tourism_access_gap",
                "international_potential", "external_demand", "traffic_scale",
            )},
            "investment_scores": [s.model_dump(mode="json") for s in scoring.investment_scores],
            "top_positive_drivers": scoring.top_positive_drivers,
            "limiting_factors": scoring.limiting_factors,
            "confidence": scoring.confidence.model_dump(mode="json"),
            "sensitivity": analyze_sensitivity(scoring.pillars).to_dict(),
            "scoring_model_version": scoring.scoring_model_version,
        }
        analysis_id = self.store.save("diagnose", result, args.model_dump())
        env = self._envelope(
            result,
            assumptions=scoring.assumptions,
            warnings=[
                "The unmet-demand value is a proxy index built from demand momentum, structural pressure and operational friction; it is not directly observed rejected passengers or flights.",
            ]
            + (["Gate Pressure is unavailable, so the structural-pressure blend uses the remaining pressure pillars with reduced confidence."] if scoring.pillars.gate_pressure is None else []),
            missing_data=scoring.missing_data,
            confidence=scoring.confidence.score,
            dataset_version=scoring.dataset_version,
        )
        env["analysis_id"] = analysis_id
        self.store.attach(analysis_id, env)
        return env

    def find_underserved_markets(self, args: MarketDiscoveryInput) -> dict[str, Any]:
        pillar_rows = self.repo.pillar_features(
            region=args.region,
            state_codes=args.state_codes or None,
        )
        markets: list[dict[str, Any]] = []
        if not pillar_rows.empty:
            results = [score_pillar_row(row) for row in pillar_rows.to_dict("records")]
            candidates = [
                r for r in results
                if r.regional_access_demand_index is not None and r.confidence.score >= args.minimum_confidence
            ]
            candidates.sort(key=lambda r: r.regional_access_demand_index, reverse=True)
            for result in candidates[: args.top_k]:
                identity = pillar_rows[pillar_rows["airport_code"] == result.airport_code].iloc[0]
                tourism = self.repo.tourism_profile(result.airport_code) or {}
                catchment = self.repo.catchment_profile(result.airport_code) or {}
                location = self.repo.airport_location(result.airport_code) or {}
                markets.append(
                    {
                        "market_anchor_airport": result.airport_code,
                        "airport_name": identity["airport_name"],
                        "city": identity["city"],
                        "state_code": identity["state_code"],
                        "lat": location.get("lat"),
                        "lon": location.get("lon"),
                        "regional_access_demand_index": result.regional_access_demand_index,
                        "external_demand": result.pillars.external_demand,
                        "tourism_access_gap": result.pillars.tourism_access_gap,
                        "market_potential": result.pillars.market_potential,
                        "confidence": result.confidence.score,
                        "catchment_population_2025": catchment.get("catchment_population_2025"),
                        "population_growth_3y_pct": None if catchment.get("population_growth_3y_pct") is None else round(100 * catchment["population_growth_3y_pct"], 2),
                        "park_visits_2025": tourism.get("park_visits_2025"),
                        "parks_within_100km": tourism.get("parks_within_100km"),
                        "hotels_2023": catchment.get("hotels_2023"),
                        "nearest_hub_code": tourism.get("nearest_hub_code"),
                        "nearest_hub_distance_km": tourism.get("nearest_hub_distance_km"),
                        "seats_2025": tourism.get("seats_2025"),
                        "destinations_2025": tourism.get("destinations_2025"),
                        "ski_areas_within_100km": tourism.get("ski_areas_within_100km"),
                        "ski_lift_count_within_100km": tourism.get("ski_lift_count_within_100km"),
                        "suggested_intervention": "regional_access",
                    }
                )
        result = {
            "markets": markets,
            "methodology": (
                "Markets are anchored on commercial-service airports: Regional Access Demand = "
                "60% x GM(External Demand, Tourism Access Gap) + 40% x Market Potential, computed from "
                "Census population growth, NPS visitation within 100 km, CBP hospitality concentration, "
                "OSM ski-lift concentration and distance to the nearest medium/large hub and nonstop "
                "destination scarcity."
            ),
        }
        # Ski enrichment is real but community-sourced and partial: disclose it per-result rather
        # than as a blanket "not ingested" warning once at least one returned market has evidence.
        markets_with_ski = [m for m in markets if (m.get("ski_lift_count_within_100km") or 0) > 0]
        if markets_with_ski:
            ski_warning = (
                "Ski-market signal is community-sourced (OpenStreetMap) and covers only mapped resorts/lifts; "
                f"{len(markets_with_ski)} of {len(markets)} returned markets have nearby ski evidence, others may "
                "still be under-represented if their resorts are not mapped."
            )
            ski_missing = [] if len(markets_with_ski) == len(markets) else ["OSM ski-resort locations for markets without nearby mapped lifts"]
        else:
            ski_warning = "Ski-market enrichment (OSM) found no mapped resorts near these markets; ski-heavy markets may be under-represented."
            ski_missing = ["OSM/curated ski-resort locations near these markets"]
        analysis_id = self.store.save("market_gap", result, args.model_dump())
        env = self._envelope(
            result,
            assumptions=[
                "Catchment population/economics are estimated 50 km county-centroid aggregates.",
                "Hospitality concentration is an establishment-count proxy, not rooms or occupancy.",
                "Ski-lift counts are an OpenStreetMap capacity proxy, not skier-visit or revenue data.",
            ],
            warnings=[ski_warning],
            missing_data=ski_missing,
        )
        env["analysis_id"] = analysis_id
        self.store.attach(analysis_id, env)
        return env

    def simulate_investment_scenario(self, args: ScenarioToolInput) -> dict[str, Any]:
        try:
            changes = [ScenarioChange(**change) for change in args.changes]
        except Exception as exc:
            return {
                "status": "error",
                "error": "INVALID_SCENARIO",
                "message": f"Each change needs metric, operation and value: {exc}",
            }
        engine = RawScenarioEngine(self.repo)
        try:
            simulation = engine.simulate(args.airport_code, changes)
        except InvalidScenario as exc:
            return {"status": "error", "error": "INVALID_SCENARIO", "message": str(exc)}
        result = {
            "airport_code": args.airport_code.upper(),
            "changes": [c.model_dump() for c in changes],
            "baseline": simulation.baseline.model_dump(mode="json"),
            "scenario": simulation.scenario.model_dump(mode="json"),
            "score_delta": simulation.score_delta,
            "recommendation_changed": simulation.recommendation_changed,
            "recommendation_before": simulation.baseline.recommendation.primary.value,
            "recommendation_after": simulation.scenario.recommendation.primary.value,
            "changed_pillars": simulation.changed_pillars,
            "assumption_log": simulation.assumption_log,
        }
        analysis_id = self.store.save("scenario", result, args.model_dump())
        env = self._envelope(
            result,
            assumptions=simulation.assumption_log,
            warnings=[
                "Scenario values are analyst assumptions applied to the baseline snapshot; dependent KPIs are recalculated against baseline peer distributions.",
                "The simulator does not estimate cost, schedule or ROI.",
            ],
            confidence=simulation.scenario.confidence.score,
            dataset_version=simulation.scenario.dataset_version,
        )
        env["analysis_id"] = analysis_id
        self.store.attach(analysis_id, env)
        return env

    def explain_analysis(self, args: ExplainInput) -> dict[str, Any]:
        stored = self.store.results.get(args.analysis_id)
        if not stored:
            return {"status": "error", "error": "ANALYSIS_NOT_FOUND", "analysis_id": args.analysis_id}
        explanation = ExplanationEngine(self.repo).explain(
            stored,
            args.explanation_type,
            target_investment_type=args.target_investment_type,
            target_airport=args.target_airport,
        )
        result = {
            "explained_analysis_id": args.analysis_id,
            "explained_analysis_type": stored.get("analysis_type"),
            "explanation": explanation,
        }
        env = self._envelope(result)
        env["analysis_id"] = args.analysis_id
        return env

    def registry(self) -> dict[str, tuple[type[BaseModel] | None, Callable[..., dict[str, Any]]]]:
        return {
            "resolve_airport_scope": (ResolveScopeInput, self.resolve_airport_scope),
            "get_airport_metrics": (MetricsInput, self.get_airport_metrics),
            "rank_airports": (RankInput, self.rank_airports),
            "compare_airports": (CompareInput, self.compare_airports),
            "diagnose_airport_opportunity": (DiagnoseInput, self.diagnose_airport_opportunity),
            "find_underserved_markets": (MarketDiscoveryInput, self.find_underserved_markets),
            "simulate_investment_scenario": (ScenarioToolInput, self.simulate_investment_scenario),
            "explain_analysis": (ExplainInput, self.explain_analysis),
        }

    def invoke(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in self.registry():
            raise KeyError(f"Unknown tool: {name}")
        schema, fn = self.registry()[name]
        parsed = schema(**arguments) if schema else arguments
        return fn(parsed)
