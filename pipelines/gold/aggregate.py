"""
ShipRisk – Gold Layer
Reads Silver Parquet → computes:
  - lane_performance: on-time rate, avg delay, p95 delay per lane
  - shipment_risk: risk score 0–100 for every in-transit shipment
Both are written to Silver/Parquet AND loaded into PostgreSQL.
"""

from datetime import datetime, date, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg2
import psycopg2.extras
import os

SILVER_DIR = Path(__file__).parent.parent.parent / "data" / "silver"
GOLD_DIR = Path(__file__).parent.parent.parent / "data" / "gold"
GOLD_DIR.mkdir(parents=True, exist_ok=True)


def _db_conn():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", 5432)),
        dbname=os.getenv("POSTGRES_DB", "shiprisk"),
        user=os.getenv("POSTGRES_USER", "shiprisk_user"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
    )


def compute_lane_performance(shipments: pd.DataFrame, lanes: pd.DataFrame) -> pd.DataFrame:
    print("[gold] computing lane_performance...")

    historical = shipments[~shipments["is_in_transit"]].copy()
    historical["on_time"] = historical["delay_hours"] <= 4  # ≤4h grace

    agg = historical.groupby("lane_code").agg(
        total_shipments=("shipment_id", "count"),
        on_time_count=("on_time", "sum"),
        avg_delay_days=("delay_days", "mean"),
        p95_delay_days=("delay_days", lambda x: np.percentile(x, 95)),
    ).reset_index()

    agg["delayed_count"] = agg["total_shipments"] - agg["on_time_count"]
    agg["on_time_rate"] = (agg["on_time_count"] / agg["total_shipments"] * 100).round(2)
    agg["avg_delay_days"] = agg["avg_delay_days"].round(2)
    agg["p95_delay_days"] = agg["p95_delay_days"].round(2)
    agg["computed_date"] = date.today()

    out = GOLD_DIR / "lane_performance.parquet"
    agg.to_parquet(out, index=False)
    print(f"[gold] wrote {len(agg)} lane_performance rows → {out}")
    return agg


def compute_risk_scores(
    shipments: pd.DataFrame,
    disruptions: pd.DataFrame,
    lane_perf: pd.DataFrame,
) -> pd.DataFrame:
    print("[gold] computing shipment risk scores...")

    in_transit = shipments[shipments["is_in_transit"]].copy()
    today = date.today()

    # Active disruptions today
    active_dis = disruptions[
        (pd.to_datetime(disruptions["start_date"]) <= pd.Timestamp(today)) &
        (
            disruptions["end_date"].isna() |
            (pd.to_datetime(disruptions["end_date"]) >= pd.Timestamp(today))
        )
    ]
    disrupted_locations = set(active_dis["location"].unique())

    # Join lane on-time rate
    in_transit = in_transit.merge(
        lane_perf[["lane_code", "on_time_rate", "avg_delay_days"]],
        on="lane_code", how="left"
    )
    in_transit["on_time_rate"] = in_transit["on_time_rate"].fillna(80.0)
    in_transit["avg_delay_days"] = in_transit["avg_delay_days"].fillna(0.0)

    def score_shipment(row):
        """
        Risk score 0–100 from 4 weighted factors (AC-02):
          40% lane historical delay rate
          30% active disruption on route
          20% how late departure was
          10% severity of disruptions on route
        """
        # Factor 1: lane delay rate (higher delay rate → higher risk)
        lane_risk = (100 - row["on_time_rate"]) * 0.4

        # Factor 2: active disruption at origin or destination
        origin = row["lane_code"].split("-")[0] if "-" in row["lane_code"] else ""
        dest_parts = row["lane_code"].split("-")
        dest = dest_parts[1] if len(dest_parts) > 1 else ""

        # Map lane codes back to city names for disruption check
        lane_map = {
            "MUM": "Mumbai", "SHG": "Shanghai", "LAX": "Los Angeles",
            "FRA": "Frankfurt", "JFK": "New York", "DXB": "Dubai",
            "SIN": "Singapore", "DEL": "Delhi", "ROT": "Rotterdam",
            "HKG": "Hong Kong", "SYD": "Sydney", "ORD": "Chicago", "LHR": "London",
        }
        origin_city = lane_map.get(origin, origin)
        dest_city = lane_map.get(dest, dest)
        disruption_on_route = origin_city in disrupted_locations or dest_city in disrupted_locations
        disruption_risk = 30.0 if disruption_on_route else 0.0

        # Factor 3: departure delay
        try:
            planned_dep = pd.Timestamp(row["planned_departure"])
            actual_dep = pd.Timestamp(row["actual_departure"])
            dep_delay_h = max(0, (actual_dep - planned_dep).total_seconds() / 3600)
        except Exception:
            dep_delay_h = 0.0
        departure_risk = min(dep_delay_h / 24.0 * 10, 20.0)  # cap at 20

        # Factor 4: max severity of disruptions on route
        relevant_severity = active_dis[
            active_dis["location"].isin([origin_city, dest_city])
        ]["severity"].max()
        if pd.isna(relevant_severity):
            relevant_severity = 0
        severity_risk = (relevant_severity / 5.0) * 10.0

        total = lane_risk + disruption_risk + departure_risk + severity_risk
        return min(round(total, 2), 100.0)

    in_transit["score"] = in_transit.apply(score_shipment, axis=1)

    def risk_level(score):
        if score >= 75:
            return "critical"
        elif score >= 50:
            return "high"
        elif score >= 25:
            return "medium"
        return "low"

    in_transit["risk_level"] = in_transit["score"].apply(risk_level)

    result = in_transit[["shipment_id", "score", "risk_level", "lane_code"]].copy()
    result["computed_at"] = datetime.now(timezone.utc).isoformat()

    out = GOLD_DIR / "shipment_risk.parquet"
    result.to_parquet(out, index=False)
    print(f"[gold] wrote {len(result)} risk scores → {out}")
    return result


def load_to_postgres(lane_perf: pd.DataFrame, risk_scores: pd.DataFrame,
                     shipments: pd.DataFrame, milestones: pd.DataFrame,
                     disruptions: pd.DataFrame, lanes: pd.DataFrame,
                     qc_results: list):
    print("[gold] loading data into PostgreSQL...")
    conn = _db_conn()
    cur = conn.cursor()

    try:
        # Upsert lanes
        for _, row in lanes.iterrows():
            cur.execute("""
                INSERT INTO lanes (lane_code, origin_port, destination_port,
                    origin_lat, origin_lon, dest_lat, dest_lon, mode, avg_transit_days)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (lane_code) DO UPDATE SET
                    avg_transit_days = EXCLUDED.avg_transit_days
            """, (row.lane_code, row.origin, row.destination,
                  row.origin_lat, row.origin_lon, row.dest_lat, row.dest_lon,
                  row.mode, int(row.avg_days)))

        # Get lane_id map
        cur.execute("SELECT lane_code, id FROM lanes")
        lane_id_map = dict(cur.fetchall())

        # Upsert shipments (batch)
        shipment_rows = []
        for _, row in shipments.iterrows():
            lane_id = lane_id_map.get(row.lane_code)
            if not lane_id:
                continue
            shipment_rows.append((
                row.shipment_id, lane_id, row.carrier, row.mode, row.status,
                row.planned_departure, row.actual_departure,
                row.planned_arrival, row.get("actual_arrival"),
                bool(row.is_in_transit), row.cargo_type, row.customer_id,
            ))

        psycopg2.extras.execute_values(cur, """
            INSERT INTO shipments (shipment_id, lane_id, carrier, mode, status,
                planned_departure, actual_departure, planned_arrival, actual_arrival,
                is_in_transit, cargo_type, customer_id)
            VALUES %s
            ON CONFLICT (shipment_id) DO UPDATE SET
                status = EXCLUDED.status,
                actual_arrival = EXCLUDED.actual_arrival
        """, shipment_rows, page_size=1000)
        print(f"[gold] upserted {len(shipment_rows)} shipments")

        # Get shipment_id → db id map
        cur.execute("SELECT shipment_id, id FROM shipments")
        shp_id_map = dict(cur.fetchall())

        # Upsert milestones
        milestone_rows = []
        for _, row in milestones.iterrows():
            shp_db_id = shp_id_map.get(row.shipment_id)
            if not shp_db_id:
                continue
            milestone_rows.append((
                shp_db_id, row.event_name,
                row.planned_time, row.get("actual_time"),
                row.get("location", ""),
            ))

        psycopg2.extras.execute_values(cur, """
            INSERT INTO milestones (shipment_id, event_name, planned_time, actual_time, location)
            VALUES %s
            ON CONFLICT DO NOTHING
        """, milestone_rows, page_size=2000)
        print(f"[gold] inserted {len(milestone_rows)} milestones")

        # Upsert disruptions
        for _, row in disruptions.iterrows():
            cur.execute("""
                INSERT INTO disruptions (disruption_id, disruption_type, location,
                    location_lat, location_lon, start_date, end_date, severity, description)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (disruption_id) DO UPDATE SET
                    end_date = EXCLUDED.end_date, severity = EXCLUDED.severity
            """, (
                row.disruption_id, row.disruption_type, row.location,
                row.get("location_lat"), row.get("location_lon"),
                row.start_date, row.get("end_date"), int(row.severity),
                row.get("description", ""),
            ))

        # Upsert lane_performance
        today = date.today().isoformat()
        for _, row in lane_perf.iterrows():
            lane_id = lane_id_map.get(row.lane_code)
            if not lane_id:
                continue
            cur.execute("""
                INSERT INTO lane_performance
                    (lane_id, computed_date, total_shipments, on_time_count,
                     delayed_count, on_time_rate, avg_delay_days, p95_delay_days)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (lane_id, computed_date) DO UPDATE SET
                    total_shipments = EXCLUDED.total_shipments,
                    on_time_count = EXCLUDED.on_time_count,
                    delayed_count = EXCLUDED.delayed_count,
                    on_time_rate = EXCLUDED.on_time_rate,
                    avg_delay_days = EXCLUDED.avg_delay_days,
                    p95_delay_days = EXCLUDED.p95_delay_days
            """, (lane_id, today, int(row.total_shipments),
                  int(row.on_time_count), int(row.delayed_count),
                  float(row.on_time_rate), float(row.avg_delay_days),
                  float(row.p95_delay_days)))

        # Upsert risk_scores
        for _, row in risk_scores.iterrows():
            shp_db_id = shp_id_map.get(row.shipment_id)
            if not shp_db_id:
                continue
            cur.execute("""
                INSERT INTO risk_scores (shipment_id, score, risk_level, computed_at)
                VALUES (%s,%s,%s,%s)
                ON CONFLICT (shipment_id) DO UPDATE SET
                    score = EXCLUDED.score,
                    risk_level = EXCLUDED.risk_level,
                    computed_at = EXCLUDED.computed_at
            """, (shp_db_id, float(row.score), row.risk_level, row.computed_at))

        # Insert QC results
        for qc in qc_results:
            cur.execute("""
                INSERT INTO data_quality_results
                    (pipeline_run_id, check_name, table_name, passed,
                     rows_checked, rows_failed, details, checked_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """, (qc["pipeline_run_id"], qc["check_name"], qc["table_name"],
                  qc["passed"], qc["rows_checked"], qc["rows_failed"],
                  qc.get("details", ""), qc["checked_at"]))

        conn.commit()
        print("[gold] PostgreSQL load complete.")

    except Exception as e:
        conn.rollback()
        print(f"[gold] ERROR loading to PostgreSQL: {e}")
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    ships = pd.read_parquet(SILVER_DIR / "shipments.parquet")
    miles = pd.read_parquet(SILVER_DIR / "milestones.parquet")
    disrs = pd.read_parquet(SILVER_DIR / "disruptions.parquet")
    lns = pd.read_parquet(SILVER_DIR / "lanes.parquet")
    lp = compute_lane_performance(ships, lns)
    rs = compute_risk_scores(ships, disrs, lp)
    load_to_postgres(lp, rs, ships, miles, disrs, lns, [])
