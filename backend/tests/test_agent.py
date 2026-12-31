"""Unit tests for the Mitigation Agent workflow (no database or language model needed)."""

import json

import pytest

from services import agent_service as ag

SHIPMENT = {
    "shipment_id": "SHP-050353", "carrier": "SkyLark", "mode": "sea", "status": "delayed",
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


GOOD_PLAN = json.dumps({"tools": ["get_lane_stats", "get_active_disruptions", "search_playbook"],
                        "query": "port congestion mitigation"})
GOOD_REC = json.dumps({
    "action_type": "reroute",
    "recommendation": "Shipment SHP-050353 is critical (78.2) with active port congestion at Los Angeles; re-route.",
    "expected_impact": "Avoids the congested port.",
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
        ("tool_call", "get_shipment"), ("llm", "choose_tools"), ("tool_call", "get_lane_stats"),
        ("tool_call", "get_active_disruptions"), ("tool_call", "get_active_disruptions"),
        ("tool_call", "search_playbook"), ("llm", "recommend"),
    ]
    assert [t["step"] for t in final["tool_trace"]] == list(range(1, 8))


LOW = dict(SHIPMENT, risk_level="low", risk_score=6.0)
MONITOR = json.dumps({"action_type": "monitor",
                      "recommendation": "Shipment SHP-050353 is low risk (6.0); keep monitoring it.",
                      "expected_impact": "No extra cost."})


def test_only_the_tools_the_model_chose_are_run():
    tools, calls = make_tools(shipment=LOW)
    plan = json.dumps({"tools": ["get_lane_stats"], "query": ""})
    final = run(tools, scripted_llm(plan, MONITOR))
    assert [name for name, _ in calls] == ["get_shipment", "get_lane_stats"]
    assert final["tool_trace"][2]["selected_by"] == "model"
    assert final["result"]["action_type"] == "monitor"


def test_model_may_choose_no_tools_for_a_low_risk_shipment():
    tools, calls = make_tools(shipment=LOW)
    final = run(tools, scripted_llm(json.dumps({"tools": [], "query": ""}), MONITOR))
    assert [name for name, _ in calls] == ["get_shipment"]
    assert final["result"]["action_type"] == "monitor"


def test_guardrail_adds_required_tools_for_critical():
    tools, calls = make_tools()
    final = run(tools, scripted_llm(json.dumps({"tools": ["get_lane_stats"], "query": "x"}), GOOD_REC, GOOD_REC))
    chosen_by = {t["tool_calls"][0]: t["selected_by"] for t in final["tool_trace"] if t["tool_calls"]}
    assert chosen_by["get_lane_stats"] == "model"
    assert chosen_by["get_active_disruptions"] == "guardrail"
    assert chosen_by["search_playbook"] == "guardrail"


def test_invented_tool_names_are_ignored():
    tools, calls = make_tools(shipment=LOW)
    run(tools, scripted_llm(json.dumps({"tools": ["send_email", "get_lane_stats"], "query": ""}), MONITOR))
    assert [name for name, _ in calls] == ["get_shipment", "get_lane_stats"]


def test_invalid_llm_output_falls_back_to_rule_based():
    tools, _ = make_tools(disruptions_by_place={"Los Angeles": [DISRUPTION]})
    final = run(tools, scripted_llm("not json at all", "still not json", "no"))
    assert final["result"]["action_type"] == "reroute"      # critical + disruption
    assert "Rule-based fallback" in final["result"]["recommendation"]


def test_unknown_action_type_is_replaced():
    tools, _ = make_tools()
    bad = json.dumps({"action_type": "do_nothing", "recommendation": "x" * 40, "expected_impact": "n/a"})
    final = run(tools, scripted_llm(GOOD_PLAN, bad, bad))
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


def test_playbook_search_never_returns_other_documents(monkeypatch):
    """Another carrier's contract must not be cited as a source for this shipment."""
    seen = {}

    def fake_retrieve(question, top_k=None, doc_name=None):
        seen["doc_name"] = doc_name
        return []
    monkeypatch.setattr(ag, "_retrieve", fake_retrieve)
    ag._make_tools(None)["search_playbook"].invoke({"query": "critical shipment"})
    assert seen["doc_name"] == "mitigation_playbook"


OTHER = dict(DISRUPTION, type="other", severity=3)


def _rec(action, text, impact="Less risk."):
    return json.dumps({"action_type": action, "recommendation": text, "expected_impact": impact})


def test_action_not_allowed_by_the_playbook_is_corrected():
    """Low risk means monitor only, so a customer notice is sent back to the model once."""
    tools, _ = make_tools(shipment=LOW)
    wrong = _rec("notify_customer", "Shipment SHP-050353 is low risk; notify the customer.")
    final = run(tools, scripted_llm(GOOD_PLAN, wrong, MONITOR))
    assert final["result"]["action_type"] == "monitor"
    assert "allows only monitor" in final["tool_trace"][-2]["problems"][0]
    assert final["tool_trace"][-1]["purpose"] == "correct_draft"


def test_wrong_disruption_type_twice_uses_the_rule_based_draft():
    tools, _ = make_tools(disruptions_by_place={"Los Angeles": [OTHER]})
    wrong = _rec("reroute", "SHP-050353 is critical (78.2) because of port congestion at Los Angeles.")
    final = run(tools, scripted_llm(GOOD_PLAN, wrong, wrong))
    assert "Rule-based fallback" in final["result"]["recommendation"]
    assert "congestion" not in final["result"]["recommendation"].split("Sources:")[0]


def test_invented_figure_is_rejected_and_rounded_fact_is_accepted():
    facts = json.dumps([SHIPMENT, LANE])
    ok = json.loads(_rec("escalate", "SHP-050353 scores 78.2; the lane's p95 delay is 8 days."))
    bad = json.loads(_rec("escalate", "SHP-050353 scores 78.2; escalate it now.", "Saves 1.8 days."))
    assert ag._problems(ok, SHIPMENT, [], facts) == []
    assert "1.8" in ag._problems(bad, SHIPMENT, [], facts)[0]


def test_playbook_sections_about_other_disruptions_are_left_out(monkeypatch):
    names = ["1. Port Congestion", "2. Weather Disruption", "5. Risk Score Thresholds", "6. Escalation Matrix"]
    monkeypatch.setattr(ag, "_retrieve", lambda question, top_k=None, doc_name=None: [
        {"doc_name": doc_name, "section": n, "content": "text"} for n in names])
    search = ag._make_tools(None)["search_playbook"]
    found = search.invoke({"query": "critical shipment", "disruption_types": ["weather"]})
    assert "Port Congestion" not in found
    assert "Weather" in found and "Risk Score Thresholds" in found
