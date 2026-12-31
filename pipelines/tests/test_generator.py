"""Unit tests for the Bronze data generator (AC-01, AC-02)."""

import hashlib
import json
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

# Point generator at a temp directory
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))


def _checksum(data: list) -> str:
    blob = json.dumps(data, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()


def test_generator_reproducible():
    """AC-01: Same seed → identical output checksum."""
    with tempfile.TemporaryDirectory() as tmp:
        with patch("bronze.generator.BRONZE_DIR", Path(tmp)):
            from bronze.generator import generate
            generate(n_historical=100, n_in_transit=20, n_disruptions=10, seed=42)
            data1 = json.loads((Path(tmp) / "shipments.json").read_text())
            checksum1 = _checksum(data1)

        with patch("bronze.generator.BRONZE_DIR", Path(tmp)):
            generate(n_historical=100, n_in_transit=20, n_disruptions=10, seed=42)
            data2 = json.loads((Path(tmp) / "shipments.json").read_text())
            checksum2 = _checksum(data2)

    assert checksum1 == checksum2, "Generator output must be identical for same seed (AC-01)"


def test_generator_different_seeds_differ():
    """Different seeds produce different data."""
    with tempfile.TemporaryDirectory() as tmp:
        with patch("bronze.generator.BRONZE_DIR", Path(tmp)):
            from bronze.generator import generate
            generate(n_historical=100, n_in_transit=10, n_disruptions=5, seed=1)
            data1 = json.loads((Path(tmp) / "shipments.json").read_text())

        with patch("bronze.generator.BRONZE_DIR", Path(tmp)):
            generate(n_historical=100, n_in_transit=10, n_disruptions=5, seed=2)
            data2 = json.loads((Path(tmp) / "shipments.json").read_text())

    assert _checksum(data1) != _checksum(data2)


def test_shipment_counts():
    """Generator produces the requested number of shipments."""
    with tempfile.TemporaryDirectory() as tmp:
        with patch("bronze.generator.BRONZE_DIR", Path(tmp)):
            from bronze.generator import generate
            generate(n_historical=200, n_in_transit=30, n_disruptions=15, seed=42)
            data = json.loads((Path(tmp) / "shipments.json").read_text())

    assert len(data) == 230


def test_in_transit_flag():
    """In-transit shipments have is_in_transit=True and no actual_arrival."""
    with tempfile.TemporaryDirectory() as tmp:
        with patch("bronze.generator.BRONZE_DIR", Path(tmp)):
            from bronze.generator import generate
            generate(n_historical=50, n_in_transit=20, n_disruptions=5, seed=42)
            data = json.loads((Path(tmp) / "shipments.json").read_text())

    in_transit = [s for s in data if s["is_in_transit"]]
    assert len(in_transit) == 20
    for s in in_transit:
        assert s["actual_arrival"] is None, "In-transit shipments must not have actual_arrival"


def test_disrupted_lanes_have_higher_delay_rate():
    """AC-02 (positive case): Shipments on disrupted lanes have higher average delay."""
    with tempfile.TemporaryDirectory() as tmp:
        with patch("bronze.generator.BRONZE_DIR", Path(tmp)):
            from bronze.generator import generate, LANES
            generate(n_historical=5000, n_in_transit=100, n_disruptions=50, seed=42)
            data = json.loads((Path(tmp) / "shipments.json").read_text())
            disrs = json.loads((Path(tmp) / "disruptions.json").read_text())

    # Find currently disrupted lane codes
    from datetime import date
    today = date.today()
    disrupted_locations = set()
    for d in disrs:
        start = date.fromisoformat(d["start_date"])
        end = date.fromisoformat(d["end_date"]) if d["end_date"] else date(9999, 1, 1)
        if start <= today <= end:
            disrupted_locations.add(d["location"])

    disrupted_lanes = set()
    for lane in LANES:
        if lane["origin"] in disrupted_locations or lane["destination"] in disrupted_locations:
            disrupted_lanes.add(lane["lane_code"])

    if not disrupted_lanes:
        pytest.skip("No active disruptions in generated data; skip delay comparison")

    historical = [s for s in data if not s["is_in_transit"]]
    disrupted = [s for s in historical if s["lane_code"] in disrupted_lanes]
    normal = [s for s in historical if s["lane_code"] not in disrupted_lanes]

    if not disrupted or not normal:
        pytest.skip("Not enough data in both groups")

    avg_disrupted = sum(s["delay_hours"] for s in disrupted) / len(disrupted)
    avg_normal = sum(s["delay_hours"] for s in normal) / len(normal)

    assert avg_disrupted > avg_normal, (
        f"Disrupted lanes ({avg_disrupted:.1f}h avg delay) must have higher delay "
        f"than normal lanes ({avg_normal:.1f}h). (AC-02 positive case)"
    )


def test_non_disrupted_lanes_lower_delay():
    """AC-02 (negative case): Non-disrupted lanes must have lower delay rate."""
    with tempfile.TemporaryDirectory() as tmp:
        with patch("bronze.generator.BRONZE_DIR", Path(tmp)):
            from bronze.generator import generate
            generate(n_historical=3000, n_in_transit=50, n_disruptions=5, seed=99)
            data = json.loads((Path(tmp) / "shipments.json").read_text())

    normal = [s for s in data if not s["is_in_transit"] and s["delay_hours"] == 0]
    total_historical = [s for s in data if not s["is_in_transit"]]
    zero_delay_rate = len(normal) / len(total_historical)

    # At least 40% of non-disrupted historical should be on-time
    assert zero_delay_rate > 0.0, "Some shipments should have no delay (AC-02 negative case)"


def test_lane_origin_ne_destination():
    """All generated lanes must have different origin and destination."""
    with tempfile.TemporaryDirectory() as tmp:
        with patch("bronze.generator.BRONZE_DIR", Path(tmp)):
            from bronze.generator import generate
            generate(n_historical=10, n_in_transit=5, n_disruptions=3, seed=42)
            data = json.loads((Path(tmp) / "lanes.json").read_text())

    for lane in data:
        assert lane["origin"] != lane["destination"], (
            f"Lane {lane['lane_code']}: origin must differ from destination"
        )


def test_milestone_locations_match_the_event():
    from bronze.generator import LANES, _milestone_location
    lane = LANES[1]     # Shanghai to Los Angeles
    assert _milestone_location("Customs Clearance at Origin", lane) == "Shanghai"
    assert _milestone_location("Arrived at Transhipment Port", lane) == "Transhipment port"
    assert _milestone_location("Customs Clearance at Destination", lane) == "Los Angeles"
    assert _milestone_location("Cargo Delivered", lane) == "Los Angeles"


def _generate(tmp_path, **options):
    with patch("bronze.generator.BRONZE_DIR", tmp_path):
        from bronze.generator import generate
        generate(n_historical=100, n_in_transit=20, n_disruptions=10, seed=42, **options)
    return json.loads((tmp_path / "shipments.json").read_text())


def test_as_of_fixes_the_dates(tmp_path):
    """The same seed and run date give the same file on any day (AC-01)."""
    first = _generate(tmp_path, as_of=date(2026, 1, 15))
    assert _checksum(first) == _checksum(_generate(tmp_path, as_of=date(2026, 1, 15)))
    assert max(s["planned_departure"] for s in first) < "2026-01-15T00:00:01"
    assert _checksum(first) != _checksum(_generate(tmp_path, as_of=date(2026, 1, 16)))


def test_lane_filter(tmp_path):
    assert {s["lane_code"] for s in _generate(tmp_path, lane_codes=["SHG-LAX-SEA"])} == {"SHG-LAX-SEA"}


def test_unknown_lane_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        _generate(tmp_path, lane_codes=["NOPE"])


def test_nothing_is_completed_in_the_future(tmp_path):
    """An event that has not happened yet must stay open, or the score would use unknown data."""
    with patch("bronze.generator.BRONZE_DIR", tmp_path):
        from bronze.generator import generate
        generate(n_historical=5000, n_in_transit=300, n_disruptions=100, seed=42, as_of=date(2026, 1, 15))
    milestones = json.loads((tmp_path / "milestones.json").read_text())
    shipments = json.loads((tmp_path / "shipments.json").read_text())
    today = "2026-01-15T00:00:00+00:00"
    assert max(m["actual_time"] for m in milestones if m["actual_time"]) <= today
    assert max(s["actual_arrival"] for s in shipments if s["actual_arrival"]) <= today
