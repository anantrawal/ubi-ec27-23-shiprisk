"""
ShipRisk – LangGraph Mitigation Agent
Multi-step agent with 4 tools, step limit, and tool-call trace storage (AC-13).
Writes only PENDING records — human approval required (AC-05).
"""

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, TypedDict

from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
from langchain_core.tools import tool
from langchain_ollama import ChatOllama
from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode
from sqlalchemy.orm import Session

from core.config import settings
from models.orm import Shipment, RiskScore, Lane, LanePerformance, Disruption
from services.rag_service import _retrieve

MAX_STEPS = 10


# ── Tool definitions ─────────────────────────────────────────────────

def _make_tools(db: Session):

    @tool
    def get_shipment(shipment_id: str) -> str:
        """Retrieve details of a shipment by its ID (e.g. SHP-000001)."""
        s = db.query(Shipment).filter(Shipment.shipment_id == shipment_id).first()
        if not s:
            return f"Shipment {shipment_id} not found."
        rs = db.query(RiskScore).filter(RiskScore.shipment_id == s.id).first()
        return json.dumps({
            "shipment_id": s.shipment_id,
            "carrier": s.carrier,
            "mode": s.mode.value,
            "status": s.status.value,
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
            return f"Lane {lane_code} not found."
        perf = (
            db.query(LanePerformance)
            .filter(LanePerformance.lane_id == lane.id)
            .order_by(LanePerformance.computed_date.desc())
            .first()
        )
        if not perf:
            return f"No performance data for lane {lane_code}."
        return json.dumps({
            "lane_code": lane.lane_code,
            "on_time_rate": float(perf.on_time_rate),
            "avg_delay_days": float(perf.avg_delay_days) if perf.avg_delay_days else 0,
            "p95_delay_days": float(perf.p95_delay_days) if perf.p95_delay_days else 0,
            "total_shipments": perf.total_shipments,
        })

    @tool
    def get_active_disruptions(location: str) -> str:
        """Get active disruption events at a given location."""
        from datetime import date
        today = date.today()
        disruptions = (
            db.query(Disruption)
            .filter(
                Disruption.location.ilike(f"%{location}%"),
                Disruption.start_date <= today,
            )
            .all()
        )
        active = [d for d in disruptions if d.end_date is None or d.end_date >= today]
        if not active:
            return f"No active disruptions at {location}."
        return json.dumps([{
            "type": d.disruption_type.value,
            "severity": d.severity,
            "start_date": str(d.start_date),
            "end_date": str(d.end_date) if d.end_date else None,
            "description": d.description,
        } for d in active])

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

    return [get_shipment, get_lane_stats, get_active_disruptions, search_playbook]


# ── Agent graph ──────────────────────────────────────────────────────

class AgentState(TypedDict):
    messages: List[Any]
    steps: int
    tool_trace: List[Dict]


def run_mitigation_agent(shipment_id: str, db: Session) -> Dict:
    tools = _make_tools(db)
    llm = ChatOllama(
        model=settings.OLLAMA_LLM_MODEL,
        base_url=settings.OLLAMA_BASE_URL,
    ).bind_tools(tools)

    tool_node = ToolNode(tools)

    def agent_node(state: AgentState) -> AgentState:
        if state["steps"] >= MAX_STEPS:
            # Force stop to prevent runaway loops
            return {**state, "messages": state["messages"] + [
                AIMessage(content="Maximum steps reached. Providing best available recommendation.")
            ]}
        response = llm.invoke(state["messages"])
        trace_entry = {
            "step": state["steps"] + 1,
            "type": "llm",
            "content": response.content[:500] if response.content else "",
            "tool_calls": [tc["name"] for tc in (response.tool_calls or [])],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        return {
            "messages": state["messages"] + [response],
            "steps": state["steps"] + 1,
            "tool_trace": state["tool_trace"] + [trace_entry],
        }

    def tool_executor_node(state: AgentState) -> AgentState:
        result = tool_node.invoke(state)
        trace_entry = {
            "step": state["steps"],
            "type": "tool_result",
            "results": [
                {"tool": m.name, "content": m.content[:300]}
                for m in result["messages"]
                if isinstance(m, ToolMessage)
            ],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        return {
            **result,
            "steps": state["steps"],
            "tool_trace": state["tool_trace"] + [trace_entry],
        }

    def should_continue(state: AgentState) -> str:
        last = state["messages"][-1]
        if state["steps"] >= MAX_STEPS:
            return END
        if hasattr(last, "tool_calls") and last.tool_calls:
            return "tools"
        return END

    graph = StateGraph(AgentState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tool_executor_node)
    graph.set_entry_point("agent")
    graph.add_conditional_edges("agent", should_continue, {"tools": "tools", END: END})
    graph.add_edge("tools", "agent")
    app = graph.compile()

    system_prompt = f"""You are the ShipRisk Mitigation Agent.
Evaluate shipment {shipment_id} for delay risk and recommend ONE mitigation action.
Use your tools in this order:
1. get_shipment — to understand the shipment's current state and risk score
2. get_lane_stats — to check historical lane performance
3. get_active_disruptions — to check for active disruptions on the route
4. search_playbook — to find the correct mitigation per the company playbook

Then provide:
- RECOMMENDATION: a specific mitigation action
- ACTION_TYPE: one of [reroute, notify_customer, escalate, monitor]
- EXPECTED_IMPACT: quantified expected benefit (e.g. "Reduce delay by 2 days")

Remember: your recommendation will be reviewed and approved by a Lead before any action is taken."""

    initial_state = AgentState(
        messages=[HumanMessage(content=system_prompt)],
        steps=0,
        tool_trace=[],
    )

    try:
        final_state = app.invoke(initial_state)
    except Exception as e:
        return {
            "recommendation": f"Agent error: {e}. Manual review required.",
            "action_type": "escalate",
            "expected_impact": "Unknown",
            "tool_trace": [{"error": str(e)}],
        }

    last_message = final_state["messages"][-1]
    content = last_message.content if hasattr(last_message, "content") else str(last_message)

    # Parse action_type from response
    action_type = "monitor"
    for at in ["reroute", "notify_customer", "escalate", "monitor"]:
        if at.lower() in content.lower():
            action_type = at
            break

    # Parse expected_impact
    expected_impact = "See recommendation for details."
    for line in content.split("\n"):
        if "EXPECTED_IMPACT" in line or "expected impact" in line.lower():
            expected_impact = line.split(":", 1)[-1].strip()
            break

    return {
        "recommendation": content,
        "action_type": action_type,
        "expected_impact": expected_impact,
        "tool_trace": final_state["tool_trace"],
    }
