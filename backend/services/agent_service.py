"""
ShipRisk – LangGraph Mitigation Agent

Graph:  gather_facts -> plan -> [consult_playbook] -> recommend -> END

* gather_facts  : calls get_shipment, then get_lane_stats and get_active_disruptions
                  with the REAL lane / ports taken from the shipment record.
* plan          : the LLM decides whether to search the playbook and with what query
                  (guardrail: always search for high/critical risk or active disruptions).
* consult_playbook : search_playbook tool (conditional edge).
* recommend     : the LLM returns a structured recommendation; the action type is
                  validated and a rule-based fallback is used if the output is invalid.

Every tool call and LLM call is appended to a trace stored with the mitigation (AC-13).
A hard step limit stops runaway loops. The agent only ever produces a DRAFT: nothing is
saved when it fails, and a Lead must approve the result (AC-05).
"""

import json
import re
from datetime import date, datetime, timezone
from typing import Callable, Dict, List, TypedDict

from langchain_core.tools import tool
from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from core.config import settings
from models.orm import Disruption, Lane, LanePerformance, RiskScore, Shipment
from services.rag_service import _retrieve

MAX_STEPS = 10
ACTION_TYPES = ("reroute", "notify_customer", "escalate", "monitor")


class AgentError(Exception):
    """Raised when the agent cannot produce a recommendation (nothing is saved)."""


# ── Tools ────────────────────────────────────────────────────────────

def _make_tools(db: Session) -> Dict[str, object]:

    @tool
    def get_shipment(shipment_id: str) -> str:
        """Retrieve a shipment by its ID (e.g. SHP-000001) with its lane and risk score."""
        s = db.query(Shipment).filter(Shipment.shipment_id == shipment_id).first()
        if not s:
            return json.dumps({"error": f"Shipment {shipment_id} not found."})
        rs = db.query(RiskScore).filter(RiskScore.shipment_id == s.id).first()
        return json.dumps({
            "shipment_id": s.shipment_id,
            "carrier": s.carrier,
            "mode": s.mode.value,
            "status": s.status.value,
            "cargo_type": s.cargo_type,
            "lane_code": s.lane.lane_code,
            "origin_port": s.lane.origin_port,
            "destination_port": s.lane.destination_port,
            "planned_arrival": s.planned_arrival.isoformat() if s.planned_arrival else None,
            "actual_arrival": s.actual_arrival.isoformat() if s.actual_arrival else None,
            "risk_score": float(rs.score) if rs else None,
            "risk_level": rs.risk_level if rs else None,
        })

    @tool
    def get_lane_stats(lane_code: str) -> str:
        """Get historical on-time rate and delay statistics for a lane code."""
        lane = db.query(Lane).filter(Lane.lane_code == lane_code).first()
        if not lane:
            return json.dumps({"error": f"Lane {lane_code} not found."})
        perf = (
            db.query(LanePerformance)
            .filter(LanePerformance.lane_id == lane.id)
            .order_by(LanePerformance.computed_date.desc())
            .first()
        )
        if not perf:
            return json.dumps({"error": f"No performance data for lane {lane_code}."})
        return json.dumps({
            "lane_code": lane.lane_code,
            "on_time_rate": float(perf.on_time_rate),
            "avg_delay_days": float(perf.avg_delay_days) if perf.avg_delay_days else 0,
            "p95_delay_days": float(perf.p95_delay_days) if perf.p95_delay_days else 0,
            "total_shipments": perf.total_shipments,
        })

    @tool
    def get_active_disruptions(location: str) -> str:
        """Get disruption events that are active today at a location (port or city)."""
        today = date.today()
        rows = (
            db.query(Disruption)
            .filter(Disruption.location.ilike(f"%{location}%"), Disruption.start_date <= today)
            .all()
        )
        active = [d for d in rows if d.end_date is None or d.end_date >= today]
        return json.dumps({
            "location": location,
            "active": [{
                "location": d.location,
                "type": d.disruption_type.value,
                "severity": d.severity,
                "start_date": str(d.start_date),
                "end_date": str(d.end_date) if d.end_date else None,
            } for d in active],
        })

    @tool
    def search_playbook(query: str) -> str:
        """Search the mitigation playbook, carrier contracts and notification templates."""
        chunks = _retrieve(query, top_k=3)
        if not chunks:
            return "No relevant playbook content found."
        return "\n---\n".join(
            f"[{c['doc_name']}" + (f", {c['section']}" if c.get("section") else "") + f"]\n{c['content']}"
            for c in chunks
        )

    return {t.name: t for t in (get_shipment, get_lane_stats, get_active_disruptions, search_playbook)}


# ── LLM access ───────────────────────────────────────────────────────

def _ollama_json(prompt: str) -> str:
    """Ask the local model for a JSON answer. Connection problems raise AgentError."""
    import httpx

    try:
        r = httpx.post(
            f"{settings.OLLAMA_BASE_URL}/api/generate",
            json={
                "model": settings.OLLAMA_LLM_MODEL,
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "keep_alive": "30m",
                # fixed seed and zero temperature: the same facts give the same draft
                "options": {"temperature": 0, "seed": 42, "num_predict": 500},
            },
            timeout=300,
        )
        r.raise_for_status()
        return r.json()["response"].strip()
    except Exception as e:
        raise AgentError(f"language model unavailable: {e}") from e


# ── Helpers ──────────────────────────────────────────────────────────

def _ts() -> str:
    return datetime.now(timezone.utc).isoformat()


def _loads(raw: str) -> dict:
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {"error": str(raw)[:200]}
    except (TypeError, ValueError):
        return {"error": str(raw)[:200]}


def _parse_llm_json(raw: str):
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else None
    except (TypeError, ValueError):
        return None


def _call_tool(tools, name: str, args: dict, trace: List[dict], steps: int):
    if steps >= MAX_STEPS:
        raise AgentError(f"step limit ({MAX_STEPS}) reached")
    steps += 1
    raw = tools[name].invoke(args)
    trace.append({
        "step": steps, "type": "tool_call", "tool_calls": [name], "args": args,
        "results": [{"tool": name, "content": str(raw)[:400]}], "timestamp": _ts(),
    })
    return raw, steps


def _call_llm(llm: Callable[[str], str], purpose: str, prompt: str, trace: List[dict], steps: int):
    if steps >= MAX_STEPS:
        raise AgentError(f"step limit ({MAX_STEPS}) reached")
    steps += 1
    raw = llm(prompt)
    trace.append({
        "step": steps, "type": "llm", "purpose": purpose, "tool_calls": [],
        "content": str(raw)[:500], "timestamp": _ts(),
    })
    return _parse_llm_json(raw), steps


def _citations(playbook: str) -> List[str]:
    """Sources of the retrieved excerpts, e.g. 'mitigation_playbook > 1. Port Congestion'."""
    found = re.findall(r"^\[([^\],]+)(?:, ([^\]]+))?\]$", playbook or "", flags=re.MULTILINE)
    return list(dict.fromkeys(doc + (f" > {section}" if section else "") for doc, section in found))


def _default_query(shipment: dict, disruptions: List[dict]) -> str:
    if disruptions:
        kinds = ", ".join(sorted({d["type"].replace("_", " ") for d in disruptions}))
        return f"mitigation actions for {kinds} affecting a {shipment.get('risk_level')} risk shipment"
    return f"recommended action for a {shipment.get('risk_level')} risk shipment"


def _rule_based(shipment: dict, lane_stats: dict, disruptions: List[dict]):
    """Deterministic fallback following the playbook's risk-level table."""
    level = shipment.get("risk_level") or "low"
    if level == "critical":
        action = "reroute" if disruptions else "escalate"
    elif level == "high":
        action = "notify_customer"
    elif level == "medium":
        action = "escalate"
    else:
        action = "monitor"
    parts = [f"Shipment {shipment.get('shipment_id')} has a {level} delay risk (score {shipment.get('risk_score')})."]
    if disruptions:
        d = disruptions[0]
        parts.append(f"An active {d['type'].replace('_', ' ')} (severity {d['severity']}) affects the route at {d['location']}.")
    if lane_stats.get("on_time_rate") is not None:
        parts.append(f"The lane's historical on-time rate is {lane_stats['on_time_rate']}%.")
    impact = {
        "reroute": "Re-routing could avoid most of the expected delay on this lane.",
        "notify_customer": "Early notification limits customer impact and penalty exposure.",
        "escalate": "Escalation gets a decision owner on the shipment before the delay grows.",
        "monitor": "Monitoring keeps the shipment visible with no extra cost.",
    }[action]
    return action, " ".join(parts), impact


# ── Graph ────────────────────────────────────────────────────────────

class AgentState(TypedDict, total=False):
    shipment_id: str
    shipment: dict
    lane_stats: dict
    disruptions: list
    playbook: str
    plan: dict
    result: dict
    tool_trace: list
    steps: int


def build_graph(tools, llm: Callable[[str], str]):
    """Build the LangGraph workflow. `tools` maps tool name -> object with .invoke(args)."""

    def gather_facts(state: AgentState) -> dict:
        trace, steps = list(state["tool_trace"]), state["steps"]
        raw, steps = _call_tool(tools, "get_shipment", {"shipment_id": state["shipment_id"]}, trace, steps)
        shipment = _loads(raw)
        if "error" in shipment:
            raise AgentError(shipment["error"])
        raw, steps = _call_tool(tools, "get_lane_stats", {"lane_code": shipment["lane_code"]}, trace, steps)
        lane_stats = _loads(raw)
        disruptions: List[dict] = []
        for place in (shipment["origin_port"], shipment["destination_port"]):
            raw, steps = _call_tool(tools, "get_active_disruptions", {"location": place}, trace, steps)
            disruptions.extend(_loads(raw).get("active", []))
        return {"shipment": shipment, "lane_stats": lane_stats, "disruptions": disruptions,
                "tool_trace": trace, "steps": steps}

    def plan(state: AgentState) -> dict:
        trace, steps = list(state["tool_trace"]), state["steps"]
        shipment, disruptions = state["shipment"], state["disruptions"]
        facts = json.dumps({"shipment": shipment, "lane_stats": state["lane_stats"],
                            "active_disruptions": disruptions})
        prompt = (
            "You are the planning step of a logistics Mitigation Agent.\n"
            f"FACTS: {facts}\n\n"
            "Decide whether to search the company mitigation playbook before recommending an action.\n"
            'Respond ONLY with JSON: {"search_playbook": true or false, "query": "<short search query naming '
            'the disruption type or the risk level>"}'
        )
        parsed, steps = _call_llm(llm, "plan", prompt, trace, steps)
        query = parsed.get("query") if parsed else None
        wants_search = bool(parsed.get("search_playbook")) if parsed else True
        decided_by = "llm" if parsed else "default (invalid LLM output)"
        if shipment.get("risk_level") in ("high", "critical") or disruptions:
            if not wants_search:
                decided_by = "guardrail (high risk or active disruption)"
            wants_search = True
        if not isinstance(query, str) or not query.strip():
            query = _default_query(shipment, disruptions)
        return {"plan": {"search_playbook": wants_search, "query": query.strip(), "decided_by": decided_by},
                "tool_trace": trace, "steps": steps}

    def route_after_plan(state: AgentState) -> str:
        return "consult_playbook" if state["plan"]["search_playbook"] else "recommend_step"

    def consult_playbook(state: AgentState) -> dict:
        trace, steps = list(state["tool_trace"]), state["steps"]
        raw, steps = _call_tool(tools, "search_playbook", {"query": state["plan"]["query"]}, trace, steps)
        return {"playbook": str(raw), "tool_trace": trace, "steps": steps}

    def recommend(state: AgentState) -> dict:
        trace, steps = list(state["tool_trace"]), state["steps"]
        shipment, lane_stats, disruptions = state["shipment"], state["lane_stats"], state["disruptions"]
        prompt = (
            "You are a logistics control-tower Mitigation Agent. Recommend exactly ONE action for this shipment.\n\n"
            f"SHIPMENT: {json.dumps(shipment)}\n"
            f"LANE HISTORY: {json.dumps(lane_stats)}\n"
            f"ACTIVE DISRUPTIONS ON ROUTE: {json.dumps(disruptions)}\n"
            f"PLAYBOOK EXCERPTS:\n{state.get('playbook', '(not consulted)')}\n\n"
            "Rules:\n"
            "- action_type must be one of: reroute, notify_customer, escalate, monitor.\n"
            "- Low risk -> monitor. Medium -> escalate to the team lead. High -> notify_customer. "
            "Critical -> act immediately: reroute if a disruption affects the route, otherwise escalate.\n"
            "- recommendation: 2-4 sentences for the control-tower lead. Mention the shipment id, the risk score "
            "and the evidence used. Do NOT write a customer email.\n"
            "- expected_impact: one short sentence describing the expected benefit.\n"
            'Respond ONLY with JSON: {"action_type": "...", "recommendation": "...", "expected_impact": "..."}'
        )
        parsed, steps = _call_llm(llm, "recommend", prompt, trace, steps)
        action = str((parsed or {}).get("action_type", "")).strip().lower()
        text = (parsed or {}).get("recommendation")
        impact = (parsed or {}).get("expected_impact")
        valid = action in ACTION_TYPES and isinstance(text, str) and len(text.strip()) >= 20
        if valid:
            result = {"action_type": action, "recommendation": text.strip(),
                      "expected_impact": impact.strip() if isinstance(impact, str) and impact.strip() else "See recommendation."}
        else:
            action, text, impact = _rule_based(shipment, lane_stats, disruptions)
            result = {"action_type": action,
                      "recommendation": text + " (Rule-based fallback: the language model returned an invalid answer.)",
                      "expected_impact": impact}
        sources = _citations(state.get("playbook", ""))
        if sources:      # added by code, never by the model, so every citation is real (AC-04)
            result["recommendation"] += "\n\nSources: " + "; ".join(sources)
        return {"result": result, "tool_trace": trace, "steps": steps}

    graph = StateGraph(AgentState)
    graph.add_node("gather_facts", gather_facts)
    graph.add_node("plan_step", plan)
    graph.add_node("consult_playbook", consult_playbook)
    graph.add_node("recommend_step", recommend)
    graph.set_entry_point("gather_facts")
    graph.add_edge("gather_facts", "plan_step")
    graph.add_conditional_edges(
        "plan_step", route_after_plan,
        {"consult_playbook": "consult_playbook", "recommend_step": "recommend_step"},
    )
    graph.add_edge("consult_playbook", "recommend_step")
    graph.add_edge("recommend_step", END)
    return graph.compile()


def run_mitigation_agent(shipment_id: str, db: Session) -> Dict:
    """Run the agent for one shipment. Raises AgentError (and saves nothing) on failure."""
    app = build_graph(_make_tools(db), _ollama_json)
    try:
        final = app.invoke({"shipment_id": shipment_id, "tool_trace": [], "steps": 0})
    except AgentError:
        raise
    except Exception as e:
        raise AgentError(str(e)) from e
    result = dict(final["result"])
    result["tool_trace"] = final["tool_trace"]
    return result
