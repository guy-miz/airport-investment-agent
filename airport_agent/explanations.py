"""Deterministic explanation engine.

Turns a stored analysis into structured findings the LLM may phrase naturally. The engine
never recomputes a KPI from scratch when the stored analysis already contains the answer, and
never invents drivers: every finding is derived from stored scores, formula components or a
deterministic re-score of the same packaged pillars.
"""
from __future__ import annotations

from typing import Any

from .repository import AirportRepository
from .scoring_service import PILLAR_FIELDS, score_pillar_row

SUPPORTED_TYPES = {
    "summary",
    "score_breakdown",
    "why_recommended",
    "why_not",
    "why_ranked",
    "missing_data",
    "assumptions",
    "sources",
    "confidence",
    "sensitivity",
    "scenario_change",
}

_SCORABLE_PILLARS = tuple(p for p in PILLAR_FIELDS if p not in {"external_demand", "traffic_scale"})


def _finding(label: str, detail: str, values: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"label": label, "detail": detail, "values": values or {}}


class ExplanationEngine:
    def __init__(self, repository: AirportRepository) -> None:
        self.repo = repository

    def explain(
        self,
        stored: dict[str, Any],
        explanation_type: str,
        *,
        target_investment_type: str | None = None,
        target_airport: str | None = None,
    ) -> dict[str, Any]:
        etype = explanation_type.strip().lower()
        if etype not in SUPPORTED_TYPES:
            return {
                "explanation_type": etype,
                "supported": sorted(SUPPORTED_TYPES),
                "headline": f"Unsupported explanation type '{explanation_type}'.",
                "findings": [],
            }
        analysis_type = stored.get("analysis_type")
        result = stored.get("result", {})
        envelope_types = {"assumptions", "sources", "missing_data"}
        if etype in envelope_types:
            return self._envelope_explanation(stored, etype)
        if analysis_type == "diagnose":
            return self._explain_diagnose(result, etype, target_investment_type)
        if analysis_type == "rank":
            return self._explain_rank(result, etype, target_airport)
        if analysis_type == "scenario":
            return self._explain_scenario(result, etype)
        if analysis_type == "compare":
            return self._explain_compare(result, etype)
        if analysis_type == "market_gap":
            return self._explain_market(result, etype)
        return {
            "explanation_type": etype,
            "headline": f"No deterministic {etype} explanation is defined for a {analysis_type} analysis.",
            "findings": [],
        }

    # ---------- envelope-backed explanations ----------

    def _envelope_explanation(self, stored: dict[str, Any], etype: str) -> dict[str, Any]:
        result = stored.get("result", {})
        # Diagnosis and ranking carry these lists inside the stored result or its envelope copy.
        source_list = stored.get(etype) or result.get(etype) or stored.get("inputs", {}).get(etype) or []
        if etype == "sources":
            sources = self.repo.sources().to_dict("records")
            return {
                "explanation_type": etype,
                "headline": f"{len(sources)} packaged data sources.",
                "findings": [_finding(s["source_id"], s.get("notes", ""), s) for s in sources],
            }
        items = source_list if isinstance(source_list, list) else []
        return {
            "explanation_type": etype,
            "headline": f"{len(items)} {etype.replace('_', ' ')} item(s) recorded for this analysis.",
            "findings": [_finding(etype, str(item)) for item in items],
        }

    # ---------- diagnosis ----------

    def _explain_diagnose(self, result: dict[str, Any], etype: str, target_type: str | None) -> dict[str, Any]:
        scores = result.get("investment_scores", [])
        eligible = sorted(
            [s for s in scores if s.get("eligible") and s.get("score") is not None],
            key=lambda s: s["score"],
            reverse=True,
        )
        code = result.get("airport_code")
        if etype == "summary":
            return {
                "explanation_type": etype,
                "headline": (
                    f"{code}: {result.get('recommendation_type')} "
                    f"(opportunity {result.get('full_opportunity_score')}, unmet-demand proxy {result.get('unmet_demand_index')})."
                ),
                "findings": [
                    _finding("primary_constraint", str(result.get("primary_constraint"))),
                    _finding("top_drivers", ", ".join(result.get("top_positive_drivers", []))),
                    _finding("limiting_factors", ", ".join(result.get("limiting_factors", []))),
                ],
            }
        if etype == "score_breakdown":
            findings = []
            for s in scores:
                if s.get("eligible") and s.get("score") is not None:
                    components = ", ".join(f"{k}={v:.1f}" for k, v in s.get("formula_components", {}).items())
                    findings.append(_finding(s["investment_type"], f"score {s['score']:.1f} from {components}", s))
                else:
                    findings.append(
                        _finding(
                            s["investment_type"],
                            f"ineligible — missing {', '.join(s.get('missing_requirements', [])) or 'required pillars'}",
                            s,
                        )
                    )
            return {
                "explanation_type": etype,
                "headline": f"{code}: investment-type score breakdown ({len(eligible)} eligible).",
                "findings": findings,
            }
        if etype == "why_recommended":
            if not eligible:
                return {"explanation_type": etype, "headline": f"{code}: no eligible investment type.", "findings": []}
            winner = eligible[0]
            runner = eligible[1] if len(eligible) > 1 else None
            findings = [_finding("winning_type", f"{winner['investment_type']} scored {winner['score']:.1f}", winner)]
            if runner:
                findings.append(
                    _finding(
                        "margin_over_runner_up",
                        f"{winner['investment_type']} beat {runner['investment_type']} by {winner['score'] - runner['score']:.1f} points",
                        {"delta": round(winner["score"] - runner["score"], 2)},
                    )
                )
            findings.append(_finding("top_drivers", ", ".join(result.get("top_positive_drivers", []))))
            return {"explanation_type": etype, "headline": f"{code}: why {winner['investment_type']} was recommended.", "findings": findings}
        if etype == "why_not":
            if not target_type:
                return {
                    "explanation_type": etype,
                    "headline": "Specify which investment type to explain (target_investment_type).",
                    "findings": [_finding("available_types", ", ".join(s["investment_type"] for s in scores))],
                }
            match = next((s for s in scores if s["investment_type"] == target_type.strip().lower()), None)
            if match is None:
                return {"explanation_type": etype, "headline": f"No investment type '{target_type}' in this analysis.", "findings": []}
            winner = eligible[0] if eligible else None
            if not match.get("eligible") or match.get("score") is None:
                detail = f"ineligible — missing {', '.join(match.get('missing_requirements', [])) or 'required pillar evidence'}"
            elif winner and match["investment_type"] != winner["investment_type"]:
                detail = f"eligible at {match['score']:.1f} but below {winner['investment_type']} ({winner['score']:.1f}), a gap of {winner['score'] - match['score']:.1f} points"
            else:
                detail = f"this was in fact the recommended type at {match['score']:.1f}"
            return {"explanation_type": etype, "headline": f"{code}: why not {target_type}.", "findings": [_finding(target_type, detail, match)]}
        if etype == "confidence":
            conf = result.get("confidence", {})
            return {
                "explanation_type": etype,
                "headline": f"{code}: confidence {conf.get('score')} ({conf.get('label')}).",
                "findings": [
                    _finding("coverage", str(conf.get("coverage_score"))),
                    _finding("freshness", str(conf.get("freshness_score"))),
                    _finding("source_quality", str(conf.get("source_quality_score"))),
                    _finding("stability", str(conf.get("stability_score"))),
                ]
                + [_finding("reason", r) for r in conf.get("reasons", [])],
            }
        if etype == "sensitivity":
            sens = result.get("sensitivity")
            if not sens:
                return {"explanation_type": etype, "headline": f"{code}: no sensitivity analysis was stored.", "findings": []}
            rng = sens.get("score_range", {})
            findings = [
                _finding("recommendation_stability", f"{sens.get('recommendation_stability')} of {sens.get('iterations')} perturbations keep {sens.get('baseline_recommendation')}", sens),
                _finding("score_range", f"raw score varied {rng.get('min')}–{rng.get('max')} (std {rng.get('std')}) under +/-20% weight changes"),
                _finding("verdict", sens.get("note", "")),
            ]
            for alt, count in (sens.get("alternate_recommendations") or {}).items():
                findings.append(_finding("alternate_recommendation", f"{alt} won in {count} perturbation(s)", {"count": count}))
            return {"explanation_type": etype, "headline": f"{code}: recommendation {'is sensitive' if sens.get('is_sensitive') else 'is stable'} to weight choices.", "findings": findings}
        return {"explanation_type": etype, "headline": f"No {etype} explanation for a diagnosis.", "findings": []}

    # ---------- ranking ----------

    def _explain_rank(self, result: dict[str, Any], etype: str, target_airport: str | None) -> dict[str, Any]:
        ranking = result.get("ranking", [])
        if etype == "summary":
            top = ", ".join(f"{r.get('rank')}. {r.get('airport_code')}" for r in ranking[:5])
            return {
                "explanation_type": etype,
                "headline": f"{result.get('ranking_type')}: {top}",
                "findings": [_finding("excluded_count", str(len(result.get("excluded_airports", []))))],
            }
        if etype == "score_breakdown":
            findings = [
                _finding(
                    r.get("airport_code"),
                    f"adjusted {r.get('evidence_adjusted_score')} = raw {r.get('raw_score', r.get('demand_momentum_score'))} shrunk by confidence {r.get('confidence')}",
                    r,
                )
                for r in ranking
            ]
            return {"explanation_type": etype, "headline": "Ranking score breakdown.", "findings": findings}
        if etype == "why_ranked":
            return self._why_ranked(result, target_airport)
        if etype == "confidence":
            findings = [_finding(r.get("airport_code"), f"confidence {r.get('confidence')}", r) for r in ranking]
            return {"explanation_type": etype, "headline": "Per-airport confidence in the ranking.", "findings": findings}
        return {"explanation_type": etype, "headline": f"No {etype} explanation for a ranking.", "findings": []}

    def _why_ranked(self, result: dict[str, Any], target_airport: str | None) -> dict[str, Any]:
        ranking = result.get("ranking", [])
        if len(ranking) < 2:
            return {"explanation_type": "why_ranked", "headline": "The ranking has fewer than two airports to compare.", "findings": []}
        top = ranking[0]
        if target_airport:
            other = next((r for r in ranking if r.get("airport_code") == target_airport.strip().upper()), None)
            if other is None:
                return {"explanation_type": "why_ranked", "headline": f"{target_airport} is not in this ranking.", "findings": []}
        else:
            other = ranking[1]
        codes = [top.get("airport_code"), other.get("airport_code")]
        rows = self.repo.pillar_features(airport_codes=codes)
        pillar_by_code = {}
        for row in rows.to_dict("records"):
            scored = score_pillar_row(row)
            pillar_by_code[scored.airport_code] = scored.pillars
        findings = [
            _finding(
                "score_gap",
                f"{top['airport_code']} ({top.get('evidence_adjusted_score')}) ranked above {other['airport_code']} ({other.get('evidence_adjusted_score')})",
                {"delta": round((top.get("evidence_adjusted_score") or 0) - (other.get("evidence_adjusted_score") or 0), 2)},
            )
        ]
        top_pillars = pillar_by_code.get(top["airport_code"])
        other_pillars = pillar_by_code.get(other["airport_code"])
        if top_pillars and other_pillars:
            diffs = []
            for name in _SCORABLE_PILLARS:
                a = getattr(top_pillars, name)
                b = getattr(other_pillars, name)
                if a is not None and b is not None:
                    diffs.append((name, round(a - b, 2)))
            diffs.sort(key=lambda kv: abs(kv[1]), reverse=True)
            for name, delta in diffs[:4]:
                leader = top["airport_code"] if delta > 0 else other["airport_code"]
                findings.append(_finding(name, f"{leader} leads by {abs(delta):.1f} pillar points", {"delta": delta}))
        return {
            "explanation_type": "why_ranked",
            "headline": f"Why {top['airport_code']} ranked above {other['airport_code']}.",
            "findings": findings,
        }

    # ---------- scenario ----------

    def _explain_scenario(self, result: dict[str, Any], etype: str) -> dict[str, Any]:
        if etype in {"summary", "scenario_change"}:
            findings = [
                _finding(
                    "score_change",
                    f"raw opportunity {result.get('baseline', {}).get('raw_opportunity_score')} → {result.get('scenario', {}).get('raw_opportunity_score')} (Δ {result.get('score_delta')})",
                ),
                _finding(
                    "recommendation",
                    f"{result.get('recommendation_before')} → {result.get('recommendation_after')}"
                    + ("" if result.get("recommendation_changed") else " (unchanged)"),
                ),
            ]
            for name, delta in (result.get("changed_pillars") or {}).items():
                findings.append(_finding(name, f"changed by {delta:+.2f} pillar points", {"delta": delta}))
            for item in result.get("assumption_log", []):
                findings.append(_finding("assumption", item))
            return {"explanation_type": etype, "headline": f"Scenario for {result.get('airport_code')}.", "findings": findings}
        return {"explanation_type": etype, "headline": f"No {etype} explanation for a scenario.", "findings": []}

    # ---------- compare / market ----------

    def _explain_compare(self, result: dict[str, Any], etype: str) -> dict[str, Any]:
        airports = result.get("airports", [])
        findings = [_finding(a.get("airport_code"), a.get("airport_name", "")) for a in airports]
        return {
            "explanation_type": etype,
            "headline": f"Comparison of {', '.join(a.get('airport_code') for a in airports)} on {result.get('comparison_focus')}.",
            "findings": findings,
        }

    def _explain_market(self, result: dict[str, Any], etype: str) -> dict[str, Any]:
        markets = result.get("markets", [])
        findings = [
            _finding(m.get("market_anchor_airport"), f"access-demand {m.get('regional_access_demand_index')}", m)
            for m in markets[:10]
        ]
        return {
            "explanation_type": etype,
            "headline": f"{len(markets)} underserved-market candidate(s).",
            "findings": findings,
        }
