"""Unit tests for the Mitigation Agent workflow (no database or language model needed)."""

import json

import pytest

from services import agent_service as ag

SHIPMENT = {
    "shipment_id": "SHP-050353", "carrier": "DHL", "mode": "sea", "status": "delayed",
    "cargo_type": "Electronics", "lane_code": "SHG-LAX-SEA",
    "origin_port": "Shanghai", "destination_port": "Los Angeles",
    "planned_arrival": "2027-01-01T06:15:26+00:00", "actual_arrival": None,
    "risk_score": 78.2, "risk_level": "critical",
}
LANE = {"lane_code": "SHG-LAX-SEA", "on_time_rate": 41.5, "avg_delay_days": 3.1,
        "p95_delay_days": 8.4, "total_shipments": 6200}
DISRUPTION = {"location": "Los Angeles", "type": "port_congestion", "severity": 4,
              "start_date": "2026-12-20", "end_date": None}


class FakeTool:
    def __init__(self, name, handler, calls):
        self.name, self.handler, self.calls = name, handler, calls

    def invoke(self, args):
        self.calls.append((self.name, args))
        return self.handler(args)


def make_tools(shipment=SHIPMENT, disruptions_by_place=None, calls=None):
    calls = calls if calls is not None else []
    disruptions_by_place = disruptions_by_place or {}

    def get_shipment(args):
        if args["shipment_id"] != shipment["shipment_id"]:
            return json.dumps({"error": f"Shipment {args['shipment_id']} not found."})
        return json.dumps(shipment)

    handlers = {
        "get_shipment": get_shipment,
        "get_lane_stats": lambda a: json.dumps(LANE),
        "get_active_disruptions": lambda a: json.dumps(
            {"location": a["location"], "active": disruptions_by_place.get(a["location"], [])}),
        "search_playbook": lambda a: "[mitigation_playbook, 1. Port Congestion]\nRe-route via an alternate port.",
    }
    return {name: FakeTool(name, fn, calls) for name, fn in handlers.items()}, calls


def scripted_llm(*answers):
    queue = list(answers)

    def llm(prompt):
        return queue.pop(0)
    return llm


GOOD_PLAN = json.dumps({"search_playbook": True, "query": "port congestion mitigation"})
GOOD_REC = json.dumps({
    "action_type": "reroute",
    "recommendation": "Shipment SHP-050353 is critical (78.2) with active port congestion at Los Angeles; re-route.",
    "expected_impact": "Reduces expected delay by about 2 days.",
})


def run(tools, llm, shipment_id="SHP-050353"):
    app = ag.build_graph(tools, llm)
    return app.invoke({"shipment_id": shipment_id, "tool_trace": [], "steps": 0})


def test_agent_uses_real_lane_and_ports_not_placeholders():
    tools, calls = make_tools(disruptions_by_place={"Los Angeles": [DISRUPTION]})
    final = run(tools, scripted_llm(GOOD_PLAN, GOOD_REC))
    assert ("get_lane_stats", {"lane_code": "SHG-LAX-SEA"}) in calls
    assert ("get_active_disruptions", {"location": "Shanghai"}) in calls
    assert ("get_active_disruptions", {"location": "Los Angeles"}) in calls
    assert final["result"]["action_type"] == "reroute"
    assert "SHP-050353" in final["result"]["recommendation"]


def test_trace_records_every_step_in_order():
    tools, _ = make_tools(disruptions_by_place={"Los Angeles": [DISRUPTION]})
    final = run(tools, scripted_llm(GOOD_PLAN, GOOD_REC))
    kinds = [(t["type"], (t["tool_calls"] or [t["purpose"]])[0]) for t in final["tool_trace"]]
    assert kinds == [
        ("tool_call", "get_shipment"), ("tool_call", "get_lane_stats"),
        ("tool_call", "get_active_disruptions"), ("tool_call", "get_active_disruptions"),
        ("llm", "plan"), ("tool_call", "search_playbook"), ("llm", "recommend"),
    ]
    assert [t["step"] for t in final["tool_trace"]] == list(range(1, 8))


def test_playbook_skipped_when_low_risk_and_llm_declines():
    low = dict(SHIPMENT, risk_level="low", risk_score=6.0)
    tools, calls = make_tools(shipment=low)
    plan = json.dumps({"search_playbook": False, "query": ""})
    rec = json.dumps({"action_type": "monitor",
                      "recommendation": "Shipment SHP-050353 is low risk (6.0); keep monitoring it.",
                      "expected_impact": "No extra cost."})
    final = run(tools, scripted_llm(plan, rec))
    assert "search_playbook" not in [name for name, _ in calls]
    assert final["result"]["action_type"] == "monitor"


def test_guardrail_forces_playbook_for_critical_even_if_llm_declines():
    tools, calls = make_tools()
    plan = json.dumps({"search_playbook": False, "query": "x"})
    final = run(tools, scripted_llm(plan, GOOD_REC))
    assert "search_playbook" in [name for name, _ in calls]
    assert "guardrail" in final["plan"]["decided_by"]


def test_invalid_llm_output_falls_back_to_rule_based():
    tools, _ = make_tools(disruptions_by_place={"Los Angeles": [DISRUPTION]})
    final = run(tools, scripted_llm("not json at all", "still not json"))
    assert final["result"]["action_type"] == "reroute"      # critical + disruption
    assert "Rule-based fallback" in final["result"]["recommendation"]


def test_unknown_action_type_is_replaced():
    tools, _ = make_tools()
    bad = json.dumps({"action_type": "do_nothing", "recommendation": "x" * 40, "expected_impact": "n/a"})
    final = run(tools, scripted_llm(GOOD_PLAN, bad))
    assert final["result"]["action_type"] in ag.ACTION_TYPES
    assert final["result"]["action_type"] == "escalate"     # critical, no disruption


def test_unknown_shipment_raises_agent_error():
    tools, _ = make_tools()
    with pytest.raises(ag.AgentError):
        run(tools, scripted_llm(GOOD_PLAN, GOOD_REC), shipment_id="SHP-999999")


def test_llm_unavailable_raises_agent_error():
    tools, _ = make_tools()

    def broken_llm(prompt):
        raise ag.AgentError("language model unavailable: connection refused")

    with pytest.raises(ag.AgentError):
        run(tools, broken_llm)


def test_step_limit_stops_the_agent(monkeypatch):
    monkeypatch.setattr(ag, "MAX_STEPS", 3)
    tools, _ = make_tools()
    with pytest.raises(ag.AgentError):
        run(tools, scripted_llm(GOOD_PLAN, GOOD_REC))


def test_recommendation_cites_the_retrieved_playbook_section():
    """AC-04: the citation comes from the retrieved excerpt, not from the model."""
    tools, _ = make_tools(disruptions_by_place={"Los Angeles": [DISRUPTION]})
    final = run(tools, scripted_llm(GOOD_PLAN, GOOD_REC))
    assert "Sources: mitigation_playbook > 1. Port Congestion" in final["result"]["recommendation"]
