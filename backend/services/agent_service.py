"""
ShipRisk – LangGraph Mitigation Agent

Graph:  load_shipment -> choose_tools -> run_tools -> recommend_step -> END

* load_shipment : get_shipment for the ID in the request.
* choose_tools  : the LLM sees the shipment and picks from get_lane_stats,
                  get_active_disruptions and search_playbook, and writes the playbook query.
                  Guardrail: high and critical shipments always get the disruption check and
                  the playbook, so their drafts always rest on evidence and a citation.
* run_tools     : runs the chosen tools. Code fills in the lane and ports from the shipment
                  record, because a small model invents arguments.
                  Playbook sections about a different type of disruption are left out.
* recommend_step: the LLM returns a structured recommendation. Code checks it against the
                  facts and the playbook's risk levels; the LLM gets one retry, and after
                  that a rule-based draft is used.

Every tool call (with who chose it) and LLM call is stored in the trace (AC-13).
A hard step limit stops runaway loops. The agent only ever produces a DRAFT: nothing is
saved when it fails, and a Lead must approve the result (AC-05).
"""

import json
import re
from datetime import date, datetime, timezone
from typing import Callable, Dict, List, Optional, TypedDict

from langchain_core.tools import tool
from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from core.config import settings
from models.orm import Disruption, Lane, LanePerformance, RiskScore, Shipment
from services.rag_service import _retrieve

MAX_STEPS = 10
ACTION_TYPES = ("reroute", "notify_customer", "escalate", "monitor")

# Tools the model can choose from, in the order they run
CHOICES = {
    "get_lane_stats": "historical on-time rate and typical delays of the shipment's lane",
    "get_active_disruptions": "disruptions active today at the origin and destination ports",
    "search_playbook": "company rules: mitigation steps, risk level actions, escalation, notification deadlines",
}
REQUIRED_FOR_HIGH_RISK = ("get_active_disruptions", "search_playbook")

# Actions the playbook allows per risk level (section 5, Risk Score Thresholds)
ALLOWED_ACTIONS = {
    "low": ("monitor",),
    "medium": ("escalate",),
    "high": ("notify_customer", "reroute", "escalate"),
    "critical": ("reroute", "escalate", "notify_customer"),
}
# Words that identify a type of disruption in playbook headings and in drafts
DISRUPTION_WORDS = {"port_congestion": "congestion", "weather": "weather", "strike": "strike",
                    "customs": "customs", "mechanical": "mechanical"}


class AgentError(Exception):
    """Raised when the agent cannot produce a recommendation (nothing is saved)."""


def _applies(section: Optional[str], disruption_types: List[str]) -> bool:
    """False for a playbook section about a type of disruption that is not active."""
    title = (section or "").lower()
    return not any(word in title and kind not in disruption_types for kind, word in DISRUPTION_WORDS.items())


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
    def search_playbook(query: str, disruption_types: Optional[List[str]] = None) -> str:
        """Search the mitigation playbook. Leaves out sections about other types of disruption."""
        # playbook only: a general search could return another carrier's contract terms
        chunks = _retrieve(query, top_k=20, doc_name="mitigation_playbook")
        if disruption_types is not None:
            chunks = [c for c in chunks if _applies(c.get("section"), disruption_types)]
        chunks = chunks[:3]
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


def _call_tool(tools, name: str, args: dict, trace: List[dict], steps: int, selected_by: str):
    if steps >= MAX_STEPS:
        raise AgentError(f"step limit ({MAX_STEPS}) reached")
    steps += 1
    raw = tools[name].invoke(args)
    trace.append({
        "step": steps, "type": "tool_call", "tool_calls": [name], "args": args, "selected_by": selected_by,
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


def _numbers(text: str) -> List[float]:
    return [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))]


def _problems(draft: Optional[dict], shipment: dict, disruptions: Optional[List[dict]], evidence: str) -> List[str]:
    """Why a draft cannot be used. An empty list means it passed every check."""
    draft = draft or {}
    action = str(draft.get("action_type", "")).strip().lower()
    text = draft.get("recommendation")
    if action not in ACTION_TYPES or not isinstance(text, str) or len(text.strip()) < 20:
        return ["the answer was not valid JSON with a known action_type and a recommendation"]
    problems = []
    level = shipment.get("risk_level") or "low"
    allowed = ALLOWED_ACTIONS.get(level, ACTION_TYPES)
    if action not in allowed:
        problems.append(f"the playbook allows only {' or '.join(allowed)} for {level} risk, not {action}")
    if disruptions is not None:
        active = {d["type"] for d in disruptions}
        if action == "reroute" and not active:
            problems.append("reroute needs an active disruption, and there is none")
        everything = f"{text} {draft.get('expected_impact') or ''}".lower()
        for kind, word in DISRUPTION_WORDS.items():
            if word in everything and kind not in active:
                problems.append(f"it mentions {word}, but the active disruption types are: {', '.join(sorted(active)) or 'none'}")
    known = _numbers(evidence)
    claims = re.findall(r"(\d+(?:\.\d+)?)\s*-?\s*(?:days?|hours?|%|percent)", f"{text} {draft.get('expected_impact') or ''}")
    for claim in dict.fromkeys(claims):
        places = len(claim.split(".")[1]) if "." in claim else 0
        if not any(round(n, places) == float(claim) for n in known):
            problems.append(f"the figure {claim} is not in the facts or the playbook excerpts")
    return problems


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
        "reroute": "Avoids the disrupted port. The time saved has not been estimated.",
        "notify_customer": "The customer can plan around the delay.",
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

    def load_shipment(state: AgentState) -> dict:
        trace, steps = list(state["tool_trace"]), state["steps"]
        raw, steps = _call_tool(tools, "get_shipment", {"shipment_id": state["shipment_id"]}, trace, steps, "request")
        shipment = _loads(raw)
        if "error" in shipment:
            raise AgentError(shipment["error"])
        return {"shipment": shipment, "tool_trace": trace, "steps": steps}

    def choose_tools(state: AgentState) -> dict:
        trace, steps = list(state["tool_trace"]), state["steps"]
        shipment = state["shipment"]
        menu = "\n".join(f"- {name}: {purpose}" for name, purpose in CHOICES.items())
        prompt = (
            "You are the planning step of a logistics Mitigation Agent.\n"
            f"SHIPMENT: {json.dumps(shipment)}\n\n"
            f"TOOLS:\n{menu}\n\n"
            "Choose the tools needed to recommend an action for this shipment. Choose only what helps: "
            "a low-risk shipment may need none.\n"
            'Respond ONLY with JSON: {"tools": ["<tool name>", ...], "query": "<short playbook search query, '
            'or empty>"}'
        )
        parsed, steps = _call_llm(llm, "choose_tools", prompt, trace, steps)
        wanted = parsed.get("tools") if parsed else None
        if isinstance(wanted, list):
            selected = {name: "model" for name in CHOICES if name in wanted}
        else:
            selected = {name: "default" for name in CHOICES}     # unusable answer: check everything
        if shipment.get("risk_level") in ("high", "critical"):
            for name in REQUIRED_FOR_HIGH_RISK:
                selected.setdefault(name, "guardrail")
        query = parsed.get("query") if parsed else None
        return {"plan": {"selected": selected, "query": query.strip() if isinstance(query, str) else ""},
                "tool_trace": trace, "steps": steps}

    def route_after_choice(state: AgentState) -> str:
        return "run_tools" if state["plan"]["selected"] else "recommend_step"

    def run_tools(state: AgentState) -> dict:
        trace, steps = list(state["tool_trace"]), state["steps"]
        shipment, selected = state["shipment"], state["plan"]["selected"]
        found: dict = {}
        disruptions: List[dict] = []
        if "get_lane_stats" in selected:
            raw, steps = _call_tool(tools, "get_lane_stats", {"lane_code": shipment["lane_code"]},
                                    trace, steps, selected["get_lane_stats"])
            found["lane_stats"] = _loads(raw)
        if "get_active_disruptions" in selected:
            for place in (shipment["origin_port"], shipment["destination_port"]):
                raw, steps = _call_tool(tools, "get_active_disruptions", {"location": place},
                                        trace, steps, selected["get_active_disruptions"])
                disruptions.extend(_loads(raw).get("active", []))
            found["disruptions"] = disruptions
        if "search_playbook" in selected:
            query = state["plan"]["query"] or _default_query(shipment, disruptions)
            args = {"query": query}
            if "get_active_disruptions" in selected:
                args["disruption_types"] = sorted({d["type"] for d in disruptions})
            raw, steps = _call_tool(tools, "search_playbook", args,
                                    trace, steps, selected["search_playbook"])
            found["playbook"] = str(raw)
        return {**found, "tool_trace": trace, "steps": steps}

    def recommend(state: AgentState) -> dict:
        trace, steps = list(state["tool_trace"]), state["steps"]
        shipment = state["shipment"]
        # LangGraph passes None for a tool that was not chosen
        lane_stats, disruptions = state.get("lane_stats") or {}, state.get("disruptions") or []
        playbook = state.get("playbook") or ""
        prompt = (
            "You are a logistics control-tower Mitigation Agent. Recommend exactly ONE action for this shipment.\n\n"
            f"SHIPMENT: {json.dumps(shipment)}\n"
            f"LANE HISTORY: {json.dumps(lane_stats) if state.get('lane_stats') is not None else '(not checked)'}\n"
            f"ACTIVE DISRUPTIONS ON ROUTE: {json.dumps(disruptions) if state.get('disruptions') is not None else '(not checked)'}\n"
            f"PLAYBOOK EXCERPTS:\n{playbook or '(not consulted)'}\n\n"
            "Rules:\n"
            "- action_type must be one of: reroute, notify_customer, escalate, monitor.\n"
            "- Low risk -> monitor. Medium -> escalate to the team lead. High -> notify_customer. "
            "Critical -> act immediately: reroute if a disruption affects the route, otherwise escalate.\n"
            "- recommendation: 2-4 sentences for the control-tower lead. Mention the shipment id, the risk score "
            "and the evidence used. Do NOT write a customer email.\n"
            "- expected_impact: one short sentence describing the expected benefit.\n"
            "- Name the disruption type exactly as given. Use only figures that appear above; never estimate one.\n"
            'Respond ONLY with JSON: {"action_type": "...", "recommendation": "...", "expected_impact": "..."}'
        )
        evidence = json.dumps([shipment, lane_stats, disruptions]) + playbook
        draft, steps = _call_llm(llm, "recommend", prompt, trace, steps)
        problems = _problems(draft, shipment, state.get("disruptions"), evidence)
        trace[-1]["problems"] = problems
        if problems:
            retry = f"{prompt}\n\nYour previous answer was rejected: {'; '.join(problems)}. Correct this."
            draft, steps = _call_llm(llm, "correct_draft", retry, trace, steps)
            problems = _problems(draft, shipment, state.get("disruptions"), evidence)
            trace[-1]["problems"] = problems
        if not problems:
            impact = draft.get("expected_impact")
            result = {"action_type": draft["action_type"].strip().lower(), "recommendation": draft["recommendation"].strip(),
                      "expected_impact": impact.strip() if isinstance(impact, str) and impact.strip() else "See recommendation."}
        else:
            action, text, impact = _rule_based(shipment, lane_stats, disruptions)
            result = {"action_type": action,
                      "recommendation": text + " (Rule-based fallback: the language model's draft did not pass the checks.)",
                      "expected_impact": impact}
        sources = _citations(playbook)
        if sources:      # added by code, never by the model, so every citation is real (AC-04)
            result["recommendation"] += "\n\nSources: " + "; ".join(sources)
        return {"result": result, "tool_trace": trace, "steps": steps}

    graph = StateGraph(AgentState)
    graph.add_node("load_shipment", load_shipment)
    graph.add_node("choose_tools", choose_tools)
    graph.add_node("run_tools", run_tools)
    graph.add_node("recommend_step", recommend)
    graph.set_entry_point("load_shipment")
    graph.add_edge("load_shipment", "choose_tools")
    graph.add_conditional_edges(
        "choose_tools", route_after_choice,
        {"run_tools": "run_tools", "recommend_step": "recommend_step"},
    )
    graph.add_edge("run_tools", "recommend_step")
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
