"""
ShipRisk – Synthetic Data Generator
Produces:
  - 50,000 historical shipments + milestones
  - 2,000 in-transit shipments + milestones
  - 300 disruption events
All output written to data/bronze/ as JSON files.
Seeded for full reproducibility (AC-01).
"""

import json
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from faker import Faker

# ── Seed everything for reproducibility (AC-01) ──────────────────────
SEED = 42
random.seed(SEED)
np.random.seed(SEED)
fake = Faker()
Faker.seed(SEED)

# ── Output directory ─────────────────────────────────────────────────
BRONZE_DIR = Path(__file__).parent.parent.parent / "data" / "bronze"
BRONZE_DIR.mkdir(parents=True, exist_ok=True)

# ── Reference data ───────────────────────────────────────────────────
LANES = [
    {"lane_code": "MUM-SHG-SEA", "origin": "Mumbai",    "destination": "Shanghai",     "mode": "sea",  "avg_days": 18, "origin_lat": 18.9220,  "origin_lon": 72.8347,  "dest_lat": 31.2304,  "dest_lon": 121.4737},
    {"lane_code": "SHG-LAX-SEA", "origin": "Shanghai",  "destination": "Los Angeles",  "mode": "sea",  "avg_days": 14, "origin_lat": 31.2304,  "origin_lon": 121.4737, "dest_lat": 33.7701,  "dest_lon": -118.1937},
    {"lane_code": "FRA-JFK-AIR", "origin": "Frankfurt", "destination": "New York",     "mode": "air",  "avg_days": 1,  "origin_lat": 50.0379,  "origin_lon": 8.5622,   "dest_lat": 40.6413,  "dest_lon": -73.7781},
    {"lane_code": "DXB-SIN-SEA", "origin": "Dubai",     "destination": "Singapore",    "mode": "sea",  "avg_days": 10, "origin_lat": 25.2532,  "origin_lon": 55.3657,  "dest_lat": 1.3644,   "dest_lon": 103.9915},
    {"lane_code": "MUM-DEL-ROA", "origin": "Mumbai",    "destination": "Delhi",        "mode": "road", "avg_days": 2,  "origin_lat": 18.9220,  "origin_lon": 72.8347,  "dest_lat": 28.5562,  "dest_lon": 77.1000},
    {"lane_code": "ROT-MUM-SEA", "origin": "Rotterdam", "destination": "Mumbai",       "mode": "sea",  "avg_days": 22, "origin_lat": 51.9494,  "origin_lon": 4.1427,   "dest_lat": 18.9220,  "dest_lon": 72.8347},
    {"lane_code": "HKG-SYD-SEA", "origin": "Hong Kong", "destination": "Sydney",      "mode": "sea",  "avg_days": 12, "origin_lat": 22.3089,  "origin_lon": 113.9144, "dest_lat": -33.8688, "dest_lon": 151.2093},
    {"lane_code": "ORD-LHR-AIR", "origin": "Chicago",   "destination": "London",      "mode": "air",  "avg_days": 1,  "origin_lat": 41.9742,  "origin_lon": -87.9073, "dest_lat": 51.4775,  "dest_lon": -0.4614},
]

# Invented names: the assignment asks for fictional companies
CARRIERS = [
    "NorthWake", "Tidemark", "CoralBay", "GreenSail",
    "SilverKeel", "IronGull", "SkyLark", "JetFinch", "QuickHeron", "RedKite",
]

CARGO_TYPES = ["Electronics", "Textiles", "Chemicals", "Automotive", "Food", "Pharma", "Machinery"]

MILESTONE_TEMPLATES = {
    "sea": [
        "Cargo Received at Origin Port",
        "Customs Clearance at Origin",
        "Vessel Departed Origin Port",
        "Arrived at Transhipment Port",
        "Departed Transhipment Port",
        "Arrived at Destination Port",
        "Customs Clearance at Destination",
        "Cargo Delivered",
    ],
    "air": [
        "Cargo Received at Origin Airport",
        "Customs Clearance at Origin",
        "Flight Departed Origin",
        "Arrived at Destination Airport",
        "Customs Clearance at Destination",
        "Cargo Delivered",
    ],
    "road": [
        "Cargo Picked Up",
        "In Transit – Checkpoint 1",
        "In Transit – Checkpoint 2",
        "Arrived at Destination",
        "Cargo Delivered",
    ],
}

DISRUPTION_TYPES = ["port_congestion", "weather", "strike", "customs", "mechanical", "other"]

DISRUPTION_LOCATIONS = [
    "Mumbai", "Shanghai", "Singapore", "Rotterdam", "Los Angeles",
    "Dubai", "Hong Kong", "Sydney", "Frankfurt", "New York", "Chicago", "London",
]


_as_of = None      # set by generate(); None means today


def _now() -> datetime:
    """Anchor 'now' to midnight UTC so the same seed and date give identical output (AC-01)."""
    if _as_of is not None:
        return datetime(_as_of.year, _as_of.month, _as_of.day, tzinfo=timezone.utc)
    n = datetime.now(timezone.utc)
    return n.replace(hour=0, minute=0, second=0, microsecond=0)


def _rand_dt(base: datetime, min_hours: float, max_hours: float) -> datetime:
    offset = timedelta(hours=random.uniform(min_hours, max_hours))
    return base + offset


def _make_shipment(idx: int, is_in_transit: bool, disrupted_lanes: set, lanes: list = None) -> dict:
    lane = random.choice(lanes or LANES)
    carrier = random.choice(CARRIERS)
    cargo = random.choice(CARGO_TYPES)
    avg_days = lane["avg_days"]

    # Historical: departed 1–730 days ago; in-transit: departed 0–avg_days ago
    if is_in_transit:
        days_ago = random.uniform(0, avg_days * 0.7)
    else:
        # 1.6 = planned time plus the longest possible delay, so every one has already arrived
        days_ago = random.uniform(avg_days * 1.6 + 1, 730)

    now = _now()
    planned_departure = now - timedelta(days=days_ago)
    planned_arrival = planned_departure + timedelta(days=avg_days)

    # Delay logic: disrupted lanes have higher delay probability (AC-02)
    base_delay_prob = 0.15
    if lane["lane_code"] in disrupted_lanes:
        base_delay_prob = 0.55

    delayed = random.random() < base_delay_prob
    delay_hours = 0.0
    if delayed:
        delay_hours = random.uniform(12, avg_days * 24 * 0.6)

    actual_departure = _rand_dt(planned_departure, -2, 8)

    if is_in_transit:
        actual_arrival = None
        status = "in_transit"
        if delayed:
            status = "delayed"
    else:
        actual_arrival = planned_arrival + timedelta(hours=delay_hours) + timedelta(hours=random.uniform(-4, 4))
        status = "delayed" if delayed else "delivered"

    return {
        "shipment_id": f"SHP-{idx:06d}",
        "lane_code": lane["lane_code"],
        "carrier": carrier,
        "mode": lane["mode"],
        "status": status,
        "planned_departure": planned_departure.isoformat(),
        "actual_departure": actual_departure.isoformat(),
        "planned_arrival": planned_arrival.isoformat(),
        "actual_arrival": actual_arrival.isoformat() if actual_arrival else None,
        "is_in_transit": is_in_transit,
        "cargo_type": cargo,
        "customer_id": f"CUST-{random.randint(1, 500):04d}",
        "delay_hours": round(delay_hours, 2),
        "origin_lat": lane["origin_lat"],
        "origin_lon": lane["origin_lon"],
        "dest_lat": lane["dest_lat"],
        "dest_lon": lane["dest_lon"],
    }


def _milestone_location(event: str, lane: dict) -> str:
    """City where a milestone happens."""
    if "Destination" in event or "Delivered" in event:
        return lane["destination"]
    if "Transhipment" in event:
        return "Transhipment port"
    if "Checkpoint" in event:
        return "En route"
    return lane["origin"]


def _make_milestones(shipment: dict) -> list:
    mode = shipment["mode"]
    templates = MILESTONE_TEMPLATES.get(mode, MILESTONE_TEMPLATES["road"])
    planned_dep = datetime.fromisoformat(shipment["planned_departure"])
    planned_arr = datetime.fromisoformat(shipment["planned_arrival"])
    total_hours = (planned_arr - planned_dep).total_seconds() / 3600
    step = total_hours / (len(templates) - 1) if len(templates) > 1 else total_hours

    milestones = []
    delay_hours = shipment["delay_hours"]
    lane = next(x for x in LANES if x["lane_code"] == shipment["lane_code"])

    for i, event in enumerate(templates):
        planned_time = planned_dep + timedelta(hours=step * i)

        # For in-transit: only past milestones have actual times
        now = _now()
        if shipment["is_in_transit"] and planned_time > now:
            actual_time = None
        else:
            jitter = random.uniform(-1, 1)
            # Delay accumulates toward the end of the journey
            accumulated_delay = delay_hours * (i / max(len(templates) - 1, 1))
            actual_time = planned_time + timedelta(hours=accumulated_delay + jitter)
            if shipment["is_in_transit"] and actual_time > now:
                actual_time = None      # running late: due already, but it has not happened yet

        milestones.append({
            "shipment_id": shipment["shipment_id"],
            "event_name": event,
            "planned_time": planned_time.isoformat(),
            "actual_time": actual_time.isoformat() if actual_time else None,
            "location": _milestone_location(event, lane),
            "sequence": i,
        })

    return milestones


def _make_disruptions(n: int = 300) -> list:
    disruptions = []
    now = _now()

    for i in range(n):
        d_type = random.choice(DISRUPTION_TYPES)
        location = random.choice(DISRUPTION_LOCATIONS)
        severity = random.randint(1, 5)

        # Mix of past, current and future disruptions
        offset_days = random.uniform(-730, 30)
        start = (now + timedelta(days=offset_days)).date()
        duration = random.randint(1, 7)
        open_ended = offset_days > -2 and random.random() < 0.4  # only just-started events can be ongoing
        end = None if open_ended else start + timedelta(days=duration)

        disruptions.append({
            "disruption_id": f"DIS-{i+1:04d}",
            "disruption_type": d_type,
            "location": location,
            "location_lat": round(random.uniform(-60, 70), 6),
            "location_lon": round(random.uniform(-170, 170), 6),
            "start_date": start.isoformat(),
            "end_date": end.isoformat() if end else None,
            "severity": severity,
            "description": fake.sentence(nb_words=12),
        })

    return disruptions


def generate(
    n_historical: int = 50_000,
    n_in_transit: int = 2_000,
    n_disruptions: int = 300,
    seed: int = SEED,
    as_of: date = None,
    lane_codes: list = None,
) -> dict:
    """Main entry point. Returns paths of written files.

    as_of      : date to generate the data for (default: today, UTC)
    lane_codes : only generate these lanes (default: all)
    """
    global _as_of
    _as_of = as_of
    lanes = [x for x in LANES if not lane_codes or x["lane_code"] in lane_codes]
    unknown = set(lane_codes or []) - {x["lane_code"] for x in LANES}
    if unknown:
        raise ValueError(f"unknown lane codes: {', '.join(sorted(unknown))}")

    # Re-seed in case called with a different seed
    random.seed(seed)
    np.random.seed(seed)
    Faker.seed(seed)

    print(f"[generator] seed={seed}")
    print(f"[generator] generating {n_disruptions} disruptions...")
    disruptions = _make_disruptions(n_disruptions)

    # Which lanes are currently disrupted? (affects delay probability)
    today = _now().date()
    disrupted_lanes = set()
    for d in disruptions:
        end = date.fromisoformat(d["end_date"]) if d["end_date"] else today + timedelta(days=999)
        if date.fromisoformat(d["start_date"]) <= today <= end:
            # Map disruption location to lane codes
            for lane in lanes:
                if d["location"] in (lane["origin"], lane["destination"]):
                    disrupted_lanes.add(lane["lane_code"])

    print(f"[generator] disrupted lanes today: {disrupted_lanes}")

    print(f"[generator] generating {n_historical} historical shipments...")
    historical = []
    milestones = []
    for i in range(1, n_historical + 1):
        s = _make_shipment(i, is_in_transit=False, disrupted_lanes=disrupted_lanes, lanes=lanes)
        historical.append(s)
        milestones.extend(_make_milestones(s))

    print(f"[generator] generating {n_in_transit} in-transit shipments...")
    in_transit = []
    for i in range(n_historical + 1, n_historical + n_in_transit + 1):
        s = _make_shipment(i, is_in_transit=True, disrupted_lanes=disrupted_lanes, lanes=lanes)
        in_transit.append(s)
        milestones.extend(_make_milestones(s))

    all_shipments = historical + in_transit

    # Write files
    files = {}

    path = BRONZE_DIR / "shipments.json"
    path.write_text(json.dumps(all_shipments, indent=2))
    files["shipments"] = str(path)
    print(f"[generator] wrote {len(all_shipments)} shipments → {path}")

    path = BRONZE_DIR / "milestones.json"
    path.write_text(json.dumps(milestones, indent=2))
    files["milestones"] = str(path)
    print(f"[generator] wrote {len(milestones)} milestones → {path}")

    path = BRONZE_DIR / "disruptions.json"
    path.write_text(json.dumps(disruptions, indent=2))
    files["disruptions"] = str(path)
    print(f"[generator] wrote {len(disruptions)} disruptions → {path}")

    path = BRONZE_DIR / "lanes.json"
    path.write_text(json.dumps(lanes, indent=2))
    files["lanes"] = str(path)
    print(f"[generator] wrote {len(lanes)} lanes → {path}")

    return files


if __name__ == "__main__":
    generate()
