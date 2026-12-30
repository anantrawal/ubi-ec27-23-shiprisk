"""
ShipRisk – Gold Layer
Reads Silver Parquet → computes lane_performance and shipment_risk scores.
Loads both into PostgreSQL.
"""

from datetime import datetime, date, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg2
import psycopg2.extras
import os

SILVER_DIR = Path(__file__).parent.parent.parent / "data" / "silver"
GOLD_DIR   = Path(__file__).parent.parent.parent / "data" / "gold"
GOLD_DIR.mkdir(parents=True, exist_ok=True)


def _db_conn():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", 5432)),
        dbname=os.getenv("POSTGRES_DB", "shiprisk"),
        user=os.getenv("POSTGRES_USER", "shiprisk_user"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
    )


def _val(row, col, default=None):
    """Safe column getter for pandas Series that never returns a method."""
    try:
        v = row[col]
        import pandas as pd
        if pd.isna(v):
            return default
        return v
    except (KeyError, TypeError):
        return default


def compute_lane_performance(shipments: pd.DataFrame, lanes: pd.DataFrame) -> pd.DataFrame:
    print("[gold] computing lane_performance...")
    historical = shipments[~shipments["is_in_transit"]].copy()
    historical["on_time"] = historical["delay_hours"] <= 4

    agg = historical.groupby("lane_code").agg(
        total_shipments=("shipment_id", "count"),
        on_time_count=("on_time", "sum"),
        avg_delay_days=("delay_hours", lambda x: x.mean() / 24),
        p95_delay_days=("delay_hours", lambda x: np.percentile(x, 95) / 24),
    ).reset_index()

    agg["delayed_count"] = agg["total_shipments"] - agg["on_time_count"]
    agg["on_time_rate"]  = (agg["on_time_count"] / agg["total_shipments"] * 100).round(2)
    agg["avg_delay_days"] = agg["avg_delay_days"].round(2)
    agg["p95_delay_days"] = agg["p95_delay_days"].round(2)
    agg["computed_date"]  = date.today()

    out = GOLD_DIR / "lane_performance.parquet"
    agg.to_parquet(out, index=False)
    print(f"[gold] wrote {len(agg)} lane_performance rows → {out}")
    return agg


def compute_risk_scores(shipments: pd.DataFrame, disruptions: pd.DataFrame,
                        lane_perf: pd.DataFrame) -> pd.DataFrame:
    print("[gold] computing shipment risk scores...")
    in_transit = shipments[shipments["is_in_transit"]].copy()
    today = date.today()

    active_dis = disruptions[
        (pd.to_datetime(disruptions["start_date"]).dt.date <= today) &
        (disruptions["end_date"].isna() |
         (pd.to_datetime(disruptions["end_date"]).dt.date >= today))
    ]
    disrupted_locations = set(active_dis["location"].unique())

    in_transit = in_transit.merge(
        lane_perf[["lane_code", "on_time_rate", "avg_delay_days"]],
        on="lane_code", how="left"
    )
    in_transit["on_time_rate"]  = in_transit["on_time_rate"].fillna(80.0)
    in_transit["avg_delay_days"] = in_transit["avg_delay_days"].fillna(0.0)

    lane_map = {
        "MUM": "Mumbai",  "SHG": "Shanghai", "LAX": "Los Angeles",
        "FRA": "Frankfurt","JFK": "New York", "DXB": "Dubai",
        "SIN": "Singapore","DEL": "Delhi",    "ROT": "Rotterdam",
        "HKG": "Hong Kong","SYD": "Sydney",   "ORD": "Chicago", "LHR": "London",
    }

    def score_row(row):
        lane_risk = (100 - float(row["on_time_rate"])) * 0.4
        parts = row["lane_code"].split("-") if "-" in str(row["lane_code"]) else []
        origin_city = lane_map.get(parts[0], "") if len(parts) > 0 else ""
        dest_city   = lane_map.get(parts[1], "") if len(parts) > 1 else ""
        disruption_risk = 30.0 if (origin_city in disrupted_locations or dest_city in disrupted_locations) else 0.0
        dep_delay_h = max(0, float(row["delay_hours"])) if not pd.isna(row["delay_hours"]) else 0.0
        departure_risk = min(dep_delay_h / 24.0 * 10, 20.0)
        sev = active_dis[active_dis["location"].isin([origin_city, dest_city])]["severity"]
        severity_risk = (float(sev.max()) / 5.0 * 10.0) if len(sev) else 0.0
        return min(round(lane_risk + disruption_risk + departure_risk + severity_risk, 2), 100.0)

    in_transit["score"] = in_transit.apply(score_row, axis=1)

    def risk_level(s):
        if s >= 75:
            return "critical"
        if s >= 50:
            return "high"
        if s >= 25:
            return "medium"
        return "low"

    in_transit["risk_level"] = in_transit["score"].apply(risk_level)
    result = in_transit[["shipment_id", "score", "risk_level", "lane_code"]].copy()
    result["computed_at"] = datetime.now(timezone.utc)

    out = GOLD_DIR / "shipment_risk.parquet"
    result.to_parquet(out, index=False)
    print(f"[gold] wrote {len(result)} risk scores → {out}")
    return result


def load_to_postgres(lane_perf, risk_scores, shipments, milestones,
                     disruptions, lanes, qc_results):
    print("[gold] loading data into PostgreSQL...")
    conn = _db_conn()
    cur  = conn.cursor()

    try:
        # Lanes
        for _, row in lanes.iterrows():
            cur.execute("""
                INSERT INTO lanes (lane_code,origin_port,destination_port,
                    origin_lat,origin_lon,dest_lat,dest_lon,mode,avg_transit_days)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (lane_code) DO UPDATE SET avg_transit_days=EXCLUDED.avg_transit_days
            """, (str(row["lane_code"]), str(row["origin"]), str(row["destination"]),
                  float(row["origin_lat"]), float(row["origin_lon"]),
                  float(row["dest_lat"]),   float(row["dest_lon"]),
                  str(row["mode"]), int(row["avg_days"])))

        cur.execute("SELECT lane_code, id FROM lanes")
        lane_id_map = dict(cur.fetchall())

        # Shipments
        shipment_rows = []
        for _, row in shipments.iterrows():
            lane_id = lane_id_map.get(str(row["lane_code"]))
            if not lane_id:
                continue
            actual_arrival = None
            try:
                v = row["actual_arrival"]
                if not pd.isna(v):
                    actual_arrival = v
            except Exception:
                pass
            shipment_rows.append((
                str(row["shipment_id"]), lane_id, str(row["carrier"]),
                str(row["mode"]), str(row["status"]),
                row["planned_departure"], row["actual_departure"],
                row["planned_arrival"], actual_arrival,
                bool(row["is_in_transit"]),
                str(row["cargo_type"]) if not pd.isna(row["cargo_type"]) else None,
                str(row["customer_id"]) if not pd.isna(row["customer_id"]) else None,
            ))

        psycopg2.extras.execute_values(cur, """
            INSERT INTO shipments (shipment_id,lane_id,carrier,mode,status,
                planned_departure,actual_departure,planned_arrival,actual_arrival,
                is_in_transit,cargo_type,customer_id)
            VALUES %s ON CONFLICT (shipment_id) DO UPDATE SET
                lane_id=EXCLUDED.lane_id, carrier=EXCLUDED.carrier, mode=EXCLUDED.mode,
                status=EXCLUDED.status, planned_departure=EXCLUDED.planned_departure,
                actual_departure=EXCLUDED.actual_departure,
                planned_arrival=EXCLUDED.planned_arrival,
                actual_arrival=EXCLUDED.actual_arrival,
                is_in_transit=EXCLUDED.is_in_transit, cargo_type=EXCLUDED.cargo_type,
                customer_id=EXCLUDED.customer_id
        """, shipment_rows, page_size=1000)
        print(f"[gold] upserted {len(shipment_rows)} shipments")

        cur.execute("SELECT shipment_id, id FROM shipments")
        shp_id_map = dict(cur.fetchall())

        # Milestones
        cur.execute("DELETE FROM milestones")  # idempotent reload: no duplicates on re-run
        milestone_rows = []
        for _, row in milestones.iterrows():
            shp_db_id = shp_id_map.get(str(row["shipment_id"]))
            if not shp_db_id:
                continue
            actual_time = None
            try:
                v = row["actual_time"]
                if not pd.isna(v):
                    actual_time = v
            except Exception:
                pass
            milestone_rows.append((
                shp_db_id, str(row["event_name"]),
                row["planned_time"], actual_time,
                str(row["location"]) if not pd.isna(row["location"]) else "",
            ))

        psycopg2.extras.execute_values(cur, """
            INSERT INTO milestones (shipment_id,event_name,planned_time,actual_time,location)
            VALUES %s ON CONFLICT DO NOTHING
        """, milestone_rows, page_size=2000)
        print(f"[gold] inserted {len(milestone_rows)} milestones")

        # Disruptions
        for _, row in disruptions.iterrows():
            end_date = None
            try:
                v = row["end_date"]
                if not pd.isna(v):
                    end_date = v
            except Exception:
                pass
            cur.execute("""
                INSERT INTO disruptions (disruption_id,disruption_type,location,
                    start_date,end_date,severity,description)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (disruption_id) DO UPDATE SET
                    disruption_type=EXCLUDED.disruption_type, location=EXCLUDED.location,
                    start_date=EXCLUDED.start_date, end_date=EXCLUDED.end_date,
                    severity=EXCLUDED.severity, description=EXCLUDED.description
            """, (str(row["disruption_id"]), str(row["disruption_type"]),
                  str(row["location"]), row["start_date"], end_date,
                  int(row["severity"]),
                  str(row["description"]) if not pd.isna(row["description"]) else ""))

        # Lane performance
        today = date.today()
        for _, row in lane_perf.iterrows():
            lane_id = lane_id_map.get(str(row["lane_code"]))
            if not lane_id:
                continue
            cur.execute("""
                INSERT INTO lane_performance
                    (lane_id,computed_date,total_shipments,on_time_count,
                     delayed_count,on_time_rate,avg_delay_days,p95_delay_days)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (lane_id,computed_date) DO UPDATE SET
                    total_shipments=EXCLUDED.total_shipments,
                    on_time_rate=EXCLUDED.on_time_rate,
                    avg_delay_days=EXCLUDED.avg_delay_days
            """, (lane_id, today,
                  int(row["total_shipments"]), int(row["on_time_count"]),
                  int(row["delayed_count"]),   float(row["on_time_rate"]),
                  float(row["avg_delay_days"]) if not pd.isna(row["avg_delay_days"]) else 0.0,
                  float(row["p95_delay_days"]) if not pd.isna(row["p95_delay_days"]) else 0.0))

        # Risk scores
        now_ts = datetime.now(timezone.utc)
        for _, row in risk_scores.iterrows():
            shp_db_id = shp_id_map.get(str(row["shipment_id"]))
            if not shp_db_id:
                continue
            cur.execute("""
                INSERT INTO risk_scores (shipment_id,score,risk_level,computed_at)
                VALUES (%s,%s,%s,%s)
                ON CONFLICT (shipment_id) DO UPDATE SET
                    score=EXCLUDED.score,
                    risk_level=EXCLUDED.risk_level,
                    computed_at=EXCLUDED.computed_at
            """, (shp_db_id, float(row["score"]), str(row["risk_level"]), now_ts))

        # QC results
        for qc in qc_results:
            cur.execute("""
                INSERT INTO data_quality_results
                    (pipeline_run_id,check_name,table_name,passed,
                     rows_checked,rows_failed,details,checked_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """, (qc["pipeline_run_id"], qc["check_name"], qc["table_name"],
                  bool(qc["passed"]), int(qc["rows_checked"]), int(qc["rows_failed"]),
                  qc.get("details",""), qc["checked_at"]))

        conn.commit()
        print("[gold] PostgreSQL load complete.")

    except Exception as e:
        conn.rollback()
        print(f"[gold] ERROR: {e}")
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    ships = pd.read_parquet(SILVER_DIR / "shipments.parquet")
    miles = pd.read_parquet(SILVER_DIR / "milestones.parquet")
    disrs = pd.read_parquet(SILVER_DIR / "disruptions.parquet")
    lns   = pd.read_parquet(SILVER_DIR / "lanes.parquet")
    lp    = compute_lane_performance(ships, lns)
    rs    = compute_risk_scores(ships, disrs, lp)
    load_to_postgres(lp, rs, ships, miles, disrs, lns, [])