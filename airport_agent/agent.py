from __future__ import annotations

import json
import os
import re
from typing import Any

from openai import OpenAI

from .config import long_haul_threshold_miles as config_long_haul_threshold
from .session import SessionState
from .tools import AirportTools


SYSTEM_INSTRUCTIONS = """
You are an airport investment intelligence orchestrator. Use tools for every numerical or factual airport-data answer.
Never invent capacity, congestion, route, tourism, economic, gate or runway data. If a tool reports missing data, state it clearly.
Distinguish a verified passenger-demand screen from a complete capacity-investment score.
Keep the conclusion direct, then give evidence, assumptions, uncertainty, data period and source scope.
Use conversation references only when the application context resolves them.
""".strip()

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "name": "resolve_airport_scope",
        "description": "Resolve airport names, city names, codes or a U.S. region into commercial-service airports.",
        "parameters": {
            "type": "object",
            "properties": {
                "airport_mentions": {"type": "array", "items": {"type": "string"}},
                "region": {"type": ["string", "null"]},
            },
            "required": ["airport_mentions", "region"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "get_airport_metrics",
        "description": "Return supported airport metrics (including long_haul_departure_share and international_departure_share from BTS T-100) and explicitly mark unavailable metrics.",
        "parameters": {
            "type": "object",
            "properties": {
                "airport_codes": {"type": "array", "items": {"type": "string"}},
                "metrics": {"type": "array", "items": {"type": "string"}},
                "long_haul_threshold_miles": {
                    "type": "integer",
                    "minimum": 500,
                    "maximum": 5000,
                    "description": "Nonstop segment distance threshold in statute miles; use 2500 unless the user overrides it.",
                },
            },
            "required": ["airport_codes", "metrics", "long_haul_threshold_miles"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "rank_airports",
        "description": "Rank a U.S. region or airport list. The packaged build provides a nationwide FAA passenger-demand screen and labels missing capacity evidence.",
        "parameters": {
            "type": "object",
            "properties": {
                "region": {"type": ["string", "null"]},
                "state_codes": {"type": "array", "items": {"type": "string"}},
                "airport_codes": {"type": "array", "items": {"type": "string"}},
                "investment_type": {"type": "string"},
                "top_k": {"type": "integer", "minimum": 1, "maximum": 25},
                "minimum_confidence": {"type": "number", "minimum": 0, "maximum": 100},
            },
            "required": ["region", "state_codes", "airport_codes", "investment_type", "top_k", "minimum_confidence"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "compare_airports",
        "description": "Compare two to five airports. Focus 'congestion' returns trailing-12-month BTS On-Time delay/taxi-out/cancellation values with peer percentiles; focus 'demand' returns verified demand metrics. Unavailable dimensions are identified.",
        "parameters": {
            "type": "object",
            "properties": {
                "airport_codes": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 5},
                "comparison_focus": {"type": "string"},
            },
            "required": ["airport_codes", "comparison_focus"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "diagnose_airport_opportunity",
        "description": "Diagnose demand evidence, data gaps and whether a full unmet-demand recommendation is eligible.",
        "parameters": {
            "type": "object",
            "properties": {"airport_code": {"type": "string"}, "focus": {"type": "string"}},
            "required": ["airport_code", "focus"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "find_underserved_markets",
        "description": "Rank growing or tourism-heavy U.S. markets (anchored on airports) with weak air access, using population growth, NPS visitation, hospitality concentration, hub distance and destination scarcity.",
        "parameters": {
            "type": "object",
            "properties": {
                "region": {"type": ["string", "null"]},
                "state_codes": {"type": "array", "items": {"type": "string"}},
                "top_k": {"type": "integer", "minimum": 1, "maximum": 25},
                "minimum_confidence": {"type": "number", "minimum": 0, "maximum": 100},
            },
            "required": ["region", "state_codes", "top_k", "minimum_confidence"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "simulate_investment_scenario",
        "description": (
            "Deterministically simulate raw-feature changes and recalculate dependent KPIs, pillars and the recommendation. "
            "Supported metrics: annual_passengers, seat_capacity, annual_departures, runway_count, delayed_flight_rate_pct, "
            "avg_departure_delay_min, cancellation_rate_pct, diversion_rate_pct, avg_taxi_out_min, nas_delay_share_pct, "
            "long_haul_share_pct, and the 'delays' alias. Gate and tourism scenarios are refused with reasons."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "airport_code": {"type": "string"},
                "changes": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "metric": {"type": "string"},
                            "operation": {"type": "string", "enum": ["set", "add", "increase_pct", "decrease_pct"]},
                            "value": {"type": "number"},
                        },
                        "required": ["metric", "operation", "value"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["airport_code", "changes"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "explain_analysis",
        "description": (
            "Explain a stored analysis without recomputing or inventing drivers. explanation_type is one of: "
            "summary, score_breakdown, why_recommended, why_not, why_ranked, missing_data, assumptions, sources, "
            "confidence, scenario_change. Use target_investment_type for why_not and target_airport for why_ranked."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "analysis_id": {"type": "string"},
                "explanation_type": {"type": "string"},
                "target_investment_type": {"type": ["string", "null"]},
                "target_airport": {"type": ["string", "null"]},
            },
            "required": ["analysis_id", "explanation_type", "target_investment_type", "target_airport"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]


class AgentOrchestrator:
    def __init__(self, tools: AirportTools | None = None, client: OpenAI | None = None) -> None:
        self.tools = tools or AirportTools()
        self.api_key_available = bool(os.getenv("OPENAI_API_KEY"))
        self.client = client or (OpenAI() if self.api_key_available else None)
        self.model = os.getenv("OPENAI_MODEL", "gpt-5.6-luna")
        self.session = SessionState()

    def reset_session(self) -> None:
        self.session.reset()

    def handle_message(self, message: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
        merged_context = dict(context or {})
        merged_context.setdefault("session_state", self.session.snapshot())
        if not self.client:
            response = self._offline_handle(message, merged_context)
        else:
            try:
                response = self._online_handle(message, merged_context)
            except Exception as exc:
                # The model call failed (quota, network, invalid model). Fall back to the
                # deterministic offline router and disclose it; never answer from model memory.
                response = self._offline_handle(message, merged_context)
                response["mode"] = "offline_fallback"
                response["llm_error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
                response["text"] = (
                    "The language model was unavailable, so this answer came from the deterministic offline "
                    f"router instead. Tool results below are unaffected. Reason: {type(exc).__name__}.\n\n"
                    + response.get("text", "")
                )
        for call in response.get("tool_results", []):
            self.session.update_from(call.get("name", ""), call.get("output", {}))
        response["session_state"] = self.session.snapshot()
        return response

    def _online_handle(self, message: str, context: dict[str, Any]) -> dict[str, Any]:
        input_items: list[dict[str, Any]] = [
            {
                "role": "user",
                "content": f"Conversation context: {json.dumps(context, default=str)}\n\nUser question: {message}",
            }
        ]
        tool_results: list[dict[str, Any]] = []
        previous_response_id: str | None = None
        for _ in range(3):
            response = self.client.responses.create(
                model=self.model,
                instructions=SYSTEM_INSTRUCTIONS,
                input=input_items,
                tools=TOOL_DEFINITIONS,
                max_tool_calls=3,
                reasoning={"effort": "low"},
                previous_response_id=previous_response_id,
            )
            previous_response_id = response.id
            function_calls = [item for item in response.output if getattr(item, "type", None) == "function_call"]
            if not function_calls:
                return {
                    "mode": "online",
                    "text": response.output_text,
                    "tool_results": tool_results,
                    "response_id": response.id,
                }
            # Chain via previous_response_id rather than re-sending response.output verbatim:
            # reasoning-model output items (e.g. "reasoning") carry fields like "status" that
            # the input schema rejects on round-trip, so only the new function outputs are sent.
            input_items = []
            for call in function_calls:
                arguments: dict[str, Any] = {}
                try:
                    arguments = json.loads(call.arguments)
                    output = self.tools.invoke(call.name, arguments)
                except Exception as exc:  # surfaced to model; never silently invent a fallback
                    output = {"status": "error", "error": type(exc).__name__, "message": str(exc)}
                tool_results.append({"name": call.name, "arguments": arguments, "output": output})
                input_items.append(
                    {
                        "type": "function_call_output",
                        "call_id": call.call_id,
                        "output": json.dumps(output, default=str),
                    }
                )
        # Tool-round budget (three rounds, per docs/architecture.md) is spent, but the model
        # still owes a synthesized answer from the tool results already gathered. Force one
        # more call with no tool schema at all (nothing left to call) and a generous output
        # budget, so a reasoning model can't burn its whole token budget on reasoning and
        # leave no room for the actual message; this does not add a tool round, only a
        # text-synthesis step.
        response = self.client.responses.create(
            model=self.model,
            instructions=SYSTEM_INSTRUCTIONS
            + " Tool calls are exhausted; write the final answer now from the tool results already provided.",
            input=input_items,
            max_output_tokens=2048,
            reasoning={"effort": "low"},
            previous_response_id=previous_response_id,
        )
        text = response.output_text
        if not text:
            reason = getattr(getattr(response, "incomplete_details", None), "reason", None)
            text = "The analysis stopped after the maximum of three tool rounds. Review the structured tool results."
            if reason:
                text += f" (model response was incomplete: {reason})"
        return {
            "mode": "online",
            "text": text,
            "tool_results": tool_results,
            "response_id": response.id,
        }

    def _offline_handle(self, message: str, context: dict[str, Any]) -> dict[str, Any]:
        lower = message.lower()
        candidates = re.findall(r"\b[A-Z]{3}\b", message.upper())
        city_aliases = {"anchorage": "ANC", "santa ana": "SNA", "los angeles": "LAX", "sfo": "SFO"}
        for phrase, code in city_aliases.items():
            if phrase in lower and code not in candidates:
                candidates.append(code)
        # Ordinary words ("NEW", "FOR") match the 3-letter pattern; keep only verified airport codes.
        codes: list[str] = []
        if candidates:
            known = set(self.tools.repo.list_airports(airport_codes=candidates)["airport_code"])
            codes = [c for c in candidates if c in known]

        follow_up = self._handle_follow_up(message, lower, codes)
        if follow_up is not None:
            return follow_up

        if "underserved" in lower or "tourism-heavy" in lower or ("market" in lower and ("tourism" in lower or "growing" in lower or "weak" in lower)):
            args_model = self.tools.registry()["find_underserved_markets"][0]
            region = "New England" if "new england" in lower else None
            result = self.tools.find_underserved_markets(args_model(region=region, top_k=int(context.get("top_k") or 10)))
            markets = result["result"]["markets"]
            if markets:
                summary = ", ".join(
                    f"{m['market_anchor_airport']} ({m['regional_access_demand_index']:.1f})" for m in markets[:5]
                )
                text = (
                    f"Top underserved-market candidates by Regional Access Demand: {summary}. "
                    "Signals (population growth, park visits, hotels, OSM ski lifts, hub distance, seats) are in the workspace; "
                    "ski coverage is community-sourced OpenStreetMap data and may be incomplete in some regions."
                )
            else:
                text = "No underserved-market candidates matched the requested scope."
            return {"mode": "offline", "text": text, "tool_results": [{"name": "find_underserved_markets", "output": result}]}

        if "new england" in lower or "rank" in lower or "candidate" in lower:
            region = "New England" if "new england" in lower else None
            result = self.tools.rank_airports(
                self.tools.registry()["rank_airports"][0](
                    region=region,
                    state_codes=[],
                    airport_codes=[] if region else codes,
                    investment_type="terminal_expansion" if "terminal" in lower else "best_overall",
                    top_k=5,
                    minimum_confidence=0,
                )
            )
            rows = result["result"]["ranking"]
            ranking_type = result["result"].get("ranking_type", "")
            if not rows:
                text = "No airports matched the requested scope in the packaged nationwide snapshot."
            else:
                summary = ", ".join(f"{r['rank']}. {r['airport_code']} ({r['evidence_adjusted_score']:.1f})" for r in rows)
                if ranking_type.startswith("capacity-investment"):
                    text = (
                        f"Evidence-adjusted investment ranking: {summary}. "
                        "Scores are deterministic pillar-based opportunity scores; missing pillar layers are disclosed in the result."
                    )
                else:
                    text = (
                        f"Verified FAA passenger-demand screen: {summary}. "
                        "The requested investment type has no eligible airports yet; exclusion reasons list the missing pillar evidence."
                    )
            return {"mode": "offline", "text": text, "tool_results": [{"name": "rank_airports", "output": result}]}

        if "compare" in lower and len(codes) >= 2:
            focus = "congestion" if ("congestion" in lower or "delay" in lower) else "demand"
            args_model = self.tools.registry()["compare_airports"][0]
            result = self.tools.compare_airports(args_model(airport_codes=codes[:5], comparison_focus=focus))
            if focus == "congestion" and any(a.get("congestion") for a in result["result"]["airports"]):
                period = result["data_period"]
                text = (
                    f"Congestion comparison completed over the trailing 12 reported months ({period['start']} to {period['end']}) "
                    "using BTS On-Time data: raw delay/taxi/cancellation values plus national peer-group percentiles. "
                    "Warnings list any peer-group differences."
                )
            else:
                text = "Comparison completed using verified passenger-demand metrics. Requested unavailable dimensions are listed in the result."
            return {"mode": "offline", "text": text, "tool_results": [{"name": "compare_airports", "output": result}]}

        scenario_match = re.search(r"(grow|increase|rise|decline|decrease|drop|reduce)s?\w*\s+by\s+(\d+(?:\.\d+)?)\s*%", lower)
        if codes and scenario_match and ("scenario" in lower or "what if" in lower or "if " in lower or "grow" in lower or "decline" in lower or "reduce" in lower):
            direction_up = scenario_match.group(1) in {"grow", "increase", "rise"}
            amount = float(scenario_match.group(2))
            metric = None
            if "passenger" in lower or "demand" in lower:
                metric = "annual_passengers"
            elif "seat" in lower:
                metric = "seat_capacity"
            elif "delay" in lower:
                metric = "delays"
            elif "long haul" in lower or "long-haul" in lower:
                metric = "long_haul_share_pct"
            elif "departure" in lower or "flight" in lower:
                metric = "annual_departures"
            if metric:
                args_model = self.tools.registry()["simulate_investment_scenario"][0]
                operation = "increase_pct" if direction_up else "decrease_pct"
                result = self.tools.simulate_investment_scenario(
                    args_model(airport_code=codes[0], changes=[{"metric": metric, "operation": operation, "value": amount}])
                )
                if result.get("status") == "error":
                    text = f"Scenario not simulated: {result.get('message')}"
                else:
                    payload = result["result"]
                    text = (
                        f"Deterministic scenario for {payload['airport_code']}: raw opportunity "
                        f"{payload['baseline']['raw_opportunity_score']} → {payload['scenario']['raw_opportunity_score']} "
                        f"(Δ {payload['score_delta']}). Recommendation: {payload['recommendation_before']} → {payload['recommendation_after']}. "
                        "Changed pillars and the assumption log are in the workspace."
                    )
                return {"mode": "offline", "text": text, "tool_results": [{"name": "simulate_investment_scenario", "output": result}]}

        if codes and ("unmet" in lower or "diagnos" in lower or "opportunity" in lower or "invest" in lower):
            args_model = self.tools.registry()["diagnose_airport_opportunity"][0]
            result = self.tools.diagnose_airport_opportunity(args_model(airport_code=codes[0], focus="all"))
            payload = result.get("result", {})
            if payload.get("unmet_demand_index") is not None:
                text = (
                    f"{payload['airport_code']}: unmet-demand proxy index {payload['unmet_demand_index']:.1f}/100 "
                    f"(confidence {result.get('confidence', 0):.0f}). Primary constraint: {payload.get('primary_constraint') or 'n/a'}; "
                    f"recommendation: {payload.get('recommendation_type')}. "
                    "This is a proxy built from demand momentum, structural pressure and operational friction — not observed rejected demand."
                )
            else:
                text = (
                    "Demand evidence is verified, but a responsible unmet-demand estimate needs the missing capacity evidence listed in the result."
                )
            return {"mode": "offline", "text": text, "tool_results": [{"name": "diagnose_airport_opportunity", "output": result}]}

        if codes:
            requested = []
            if "long haul" in lower or "long-haul" in lower:
                requested.append("long_haul_departure_share")
            if "international" in lower:
                requested.append("international_departure_share")
            if "passenger" in lower or "growth" in lower:
                requested.extend(["annual_enplanements", "passenger_cagr_3y", "demand_momentum_score"])
            if not requested:
                requested = ["annual_enplanements", "passenger_cagr_3y", "demand_momentum_score"]
            args_model = self.tools.registry()["get_airport_metrics"][0]
            result = self.tools.get_airport_metrics(
                args_model(
                    airport_codes=codes,
                    metrics=list(dict.fromkeys(requested)),
                    long_haul_threshold_miles=int(context.get("long_haul_threshold_miles") or config_long_haul_threshold()),
                )
            )
            text = "Airport metrics retrieved. Unsupported dimensions are explicitly marked unavailable rather than inferred."
            return {"mode": "offline", "text": text, "tool_results": [{"name": "get_airport_metrics", "output": result}]}

        return {
            "mode": "offline",
            "text": (
                "Offline mode supports airport codes, nationwide passenger-growth questions and regional ranking. "
                "Set OPENAI_API_KEY to enable conversational tool selection."
            ),
            "tool_results": [],
        }

    def _handle_follow_up(self, message: str, lower: str, codes: list[str]) -> dict[str, Any] | None:
        """Resolve conversational references against structured session state (offline mode)."""
        session = self.session
        explain_model = self.tools.registry()["explain_analysis"][0]

        # "compare the top two" — reuse the last ranking order.
        if "top two" in lower or "top 2" in lower or ("compare" in lower and "top" in lower):
            if len(session.last_ranking_order) >= 2:
                top_two = session.last_ranking_order[:2]
                focus = "congestion" if ("congestion" in lower or "delay" in lower) else "demand"
                result = self.tools.compare_airports(
                    self.tools.registry()["compare_airports"][0](airport_codes=top_two, comparison_focus=focus)
                )
                text = f"Comparing the top two ranked airports ({', '.join(top_two)}) on {focus}."
                return {"mode": "offline", "text": text, "tool_results": [{"name": "compare_airports", "output": result}]}
            return {"mode": "offline", "text": "There is no prior ranking to take the top two from. Run a ranking first.", "tool_results": []}

        # "why did the second (airport) rank lower" — explain the last ranking.
        if session.last_ranking_id and ("rank" in lower or "ranked" in lower) and any(w in lower for w in ("why", "lower", "second", "third", "#2", "#3")):
            ordinal = {"second": 1, "#2": 1, "third": 2, "#3": 2}
            target = None
            for word, index in ordinal.items():
                if word in lower and index < len(session.last_ranking_order):
                    target = session.last_ranking_order[index]
                    break
            if target is None and codes:
                target = codes[0]
            result = self.tools.explain_analysis(
                explain_model(analysis_id=session.last_ranking_id, explanation_type="why_ranked", target_airport=target)
            )
            explanation = result["result"]["explanation"]
            return {"mode": "offline", "text": explanation.get("headline", "Ranking explanation ready."), "tool_results": [{"name": "explain_analysis", "output": result}]}

        # "why not runway/gate/terminal expansion" — explain the last diagnosis.
        if session.last_diagnosis_id and "why not" in lower:
            type_map = {
                "runway": "airfield_expansion", "airfield": "airfield_expansion", "gate": "gate_expansion",
                "terminal": "terminal_expansion", "international": "international_facilities",
                "regional": "regional_access", "optimization": "operational_optimization",
            }
            target_type = next((v for k, v in type_map.items() if k in lower), None)
            result = self.tools.explain_analysis(
                explain_model(analysis_id=session.last_diagnosis_id, explanation_type="why_not", target_investment_type=target_type)
            )
            explanation = result["result"]["explanation"]
            headline = explanation.get("headline", "")
            detail = explanation["findings"][0]["detail"] if explanation.get("findings") else ""
            return {"mode": "offline", "text": f"{headline} {detail}".strip(), "tool_results": [{"name": "explain_analysis", "output": result}]}

        # "why was it recommended" / "explain the recommendation" — last diagnosis.
        if session.last_diagnosis_id and ("why" in lower and ("recommend" in lower or "chosen" in lower)):
            result = self.tools.explain_analysis(
                explain_model(analysis_id=session.last_diagnosis_id, explanation_type="why_recommended")
            )
            explanation = result["result"]["explanation"]
            return {"mode": "offline", "text": explanation.get("headline", ""), "tool_results": [{"name": "explain_analysis", "output": result}]}

        # "explain the recommendation change" — explain the last scenario deterministically.
        if session.last_analysis_id and session.last_analysis_type == "simulate_investment_scenario" and "explain" in lower and ("recommendation" in lower or "change" in lower):
            result = self.tools.explain_analysis(
                explain_model(analysis_id=session.last_analysis_id, explanation_type="scenario_change")
            )
            explanation = result["result"]["explanation"]
            return {"mode": "offline", "text": explanation.get("headline", ""), "tool_results": [{"name": "explain_analysis", "output": result}]}

        # "apply the same scenario to BOS" — reuse the last scenario changes on a new airport.
        if session.last_scenario_changes and ("same scenario" in lower or ("same" in lower and "scenario" in lower) or ("apply" in lower and codes)):
            if codes:
                result = self.tools.simulate_investment_scenario(
                    self.tools.registry()["simulate_investment_scenario"][0](airport_code=codes[0], changes=session.last_scenario_changes)
                )
                if result.get("status") == "error":
                    return {"mode": "offline", "text": f"Scenario not simulated: {result.get('message')}", "tool_results": [{"name": "simulate_investment_scenario", "output": result}]}
                payload = result["result"]
                text = (
                    f"Applied the same scenario to {payload['airport_code']}: raw opportunity "
                    f"{payload['baseline']['raw_opportunity_score']} → {payload['scenario']['raw_opportunity_score']} "
                    f"(Δ {payload['score_delta']})."
                )
                return {"mode": "offline", "text": text, "tool_results": [{"name": "simulate_investment_scenario", "output": result}]}
            return {"mode": "offline", "text": "Name the airport to apply the same scenario to.", "tool_results": []}

        return None
