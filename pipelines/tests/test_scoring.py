"""Unit tests for the Gold layer: lane performance and risk scoring (AC-02, AC-03)."""

import json
from datetime import date, timedelta

import pandas as pd
import pytest

from gold import aggregate as agg

TODAY = date.today()


def _shipment(shipment_id, lane_code, delay_hours=0.0):
    return {"shipment_id": shipment_id, "lane_code": lane_code, "is_in_transit": True,
            "delay_hours": delay_hours}


def _lane_perf(on_time_rate=90.0):
    return pd.DataFrame([
        {"lane_code": "SHG-LAX-SEA", "on_time_rate": on_time_rate, "avg_delay_days": 1.0},
        {"lane_code": "MUM-DEL-ROA", "on_time_rate": on_time_rate, "avg_delay_days": 1.0},
    ])


def _disruption(location, start_offset=-2, end_offset=3, severity=3):
    end = None if end_offset is None else (TODAY + timedelta(days=end_offset)).isoformat()
    return {"location": location, "severity": severity,
            "start_date": (TODAY + timedelta(days=start_offset)).isoformat(), "end_date": end}


@pytest.fixture(autouse=True)
def gold_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(agg, "GOLD_DIR", tmp_path)


def _milestones(shipment_id, hours_late):
    """One completed milestone (hours_late behind plan) and one still in the future."""
    planned = pd.Timestamp(TODAY, tz="UTC")
    return [
        {"shipment_id": shipment_id, "planned_time": planned,
         "actual_time": planned + pd.Timedelta(hours=hours_late)},
        {"shipment_id": shipment_id, "planned_time": planned + pd.Timedelta(days=5), "actual_time": pd.NaT},
    ]


def score(shipments, disruptions, on_time_rate=90.0, hours_late=0.0):
    cols = ["location", "severity", "start_date", "end_date"]
    dis = pd.DataFrame(disruptions, columns=cols)
    miles = pd.DataFrame([m for s in shipments for m in _milestones(s["shipment_id"], hours_late)])
    result = agg.compute_risk_scores(pd.DataFrame(shipments), dis, _lane_perf(on_time_rate), miles)
    return result.set_index("shipment_id")


def test_shipment_on_disrupted_lane_scores_higher():
    """AC-02 positive: an active disruption at the lane's port raises the score."""
    r = score([_shipment("A", "SHG-LAX-SEA"), _shipment("B", "MUM-DEL-ROA")],
              [_disruption("Los Angeles")])
    assert r.loc["A", "score"] > r.loc["B", "score"]


def test_no_disruption_adds_no_penalty():
    """AC-02 negative: no disruption and no delay leaves only the lane-history component."""
    r = score([_shipment("A", "SHG-LAX-SEA")], [], on_time_rate=100.0)
    assert r.loc["A", "score"] == 0.0
    assert r.loc["A", "risk_level"] == "low"


def test_expired_disruption_is_ignored():
    """AC-02 negative: a disruption that ended before today does not count."""
    ended = score([_shipment("A", "SHG-LAX-SEA")], [_disruption("Los Angeles", -10, -5)])
    clean = score([_shipment("A", "SHG-LAX-SEA")], [])
    assert ended.loc["A", "score"] == clean.loc["A", "score"]


def test_higher_severity_scores_higher():
    """AC-02 positive: more severe disruption gives a higher score."""
    low = score([_shipment("A", "SHG-LAX-SEA")], [_disruption("Los Angeles", severity=1)])
    high = score([_shipment("A", "SHG-LAX-SEA")], [_disruption("Los Angeles", severity=5)])
    assert high.loc["A", "score"] > low.loc["A", "score"]


def test_worse_lane_history_scores_higher():
    """AC-02 positive: a lane with a lower on-time rate scores higher."""
    good = score([_shipment("A", "SHG-LAX-SEA")], [], on_time_rate=95.0)
    poor = score([_shipment("A", "SHG-LAX-SEA")], [], on_time_rate=40.0)
    assert poor.loc["A", "score"] > good.loc["A", "score"]


def test_worst_case_is_critical_and_capped_at_100():
    r = score([_shipment("A", "SHG-LAX-SEA")],
              [_disruption("Los Angeles", severity=5)], on_time_rate=0.0, hours_late=500)
    assert r.loc["A", "score"] == 100.0
    assert r.loc["A", "risk_level"] == "critical"


def test_observed_delay_raises_score():
    """AC-02 positive: a shipment already running late scores higher."""
    late = score([_shipment("A", "SHG-LAX-SEA")], [], hours_late=24)
    on_time = score([_shipment("A", "SHG-LAX-SEA")], [], hours_late=0)
    assert late.loc["A", "score"] == on_time.loc["A", "score"] + 10


def test_hidden_final_delay_is_not_used():
    """AC-02 negative: the generator's final delay must not leak into the score."""
    leaked = score([_shipment("A", "SHG-LAX-SEA", delay_hours=300)], [])
    clean = score([_shipment("A", "SHG-LAX-SEA", delay_hours=0)], [])
    assert leaked.loc["A", "score"] == clean.loc["A", "score"]


def test_factors_add_up_to_the_score():
    r = score([_shipment("A", "SHG-LAX-SEA")], [_disruption("Los Angeles")], hours_late=12)
    assert sum(json.loads(r.loc["A", "contributing_factors"]).values()) == pytest.approx(r.loc["A", "score"])


def test_only_in_transit_shipments_are_scored():
    done = dict(_shipment("DONE", "SHG-LAX-SEA"), is_in_transit=False)
    r = score([_shipment("A", "SHG-LAX-SEA"), done], [])
    assert list(r.index) == ["A"]


def test_lane_performance_on_time_rate_reconciles():
    """AC-03: counts and rates equal an independent calculation on the same rows."""
    rows = [{"shipment_id": f"S{i}", "lane_code": "SHG-LAX-SEA", "is_in_transit": False,
             "delay_hours": d} for i, d in enumerate([0, 0, 0, 30, 60])]
    ships = pd.DataFrame(rows + [dict(_shipment("T", "SHG-LAX-SEA"))])
    perf = agg.compute_lane_performance(ships, pd.DataFrame()).iloc[0]
    assert perf["total_shipments"] == 5            # the in-transit row is excluded
    assert perf["on_time_count"] == 3
    assert perf["delayed_count"] == 2
    assert perf["on_time_rate"] == 60.0
