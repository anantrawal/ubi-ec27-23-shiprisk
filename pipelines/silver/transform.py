"""
ShipRisk – Silver Layer
Reads Bronze JSON → validates → cleans → writes Silver Parquet files.
Quality check results are stored for the UI.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

BRONZE_DIR = Path(__file__).parent.parent.parent / "data" / "bronze"
SILVER_DIR = Path(__file__).parent.parent.parent / "data" / "silver"
SILVER_DIR.mkdir(parents=True, exist_ok=True)

QC_RESULTS = []  # collected and returned to pipeline runner


def _parse_times(column: pd.Series) -> pd.Series:
    """Parse ISO 8601 times. The format is explicit because pandas otherwise copies the
    first row's format and silently drops times that fall on a whole second."""
    return pd.to_datetime(column, utc=True, format="ISO8601", errors="coerce")


def _record_qc(run_id: str, check: str, table: str, passed: bool,
               rows_checked: int, rows_failed: int, details: str = ""):
    QC_RESULTS.append({
        "pipeline_run_id": run_id,
        "check_name": check,
        "table_name": table,
        "passed": bool(passed),
        "rows_checked": int(rows_checked),
        "rows_failed": int(rows_failed),
        "details": details,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    })
    status = "PASS" if passed else "FAIL"
    print(f"  [QC] {status} | {check} | {table} | failed={rows_failed}/{rows_checked}")


def transform_shipments(run_id: str) -> pd.DataFrame:
    print("[silver] transforming shipments...")
    raw = json.loads((BRONZE_DIR / "shipments.json").read_text())
    df = pd.DataFrame(raw)

    # Parse datetimes
    for col in ["planned_departure", "actual_departure", "planned_arrival", "actual_arrival"]:
        df[col] = _parse_times(df[col])

    # QC-1: No null shipment_id
    null_ids = df["shipment_id"].isna().sum()
    _record_qc(run_id, "no_null_shipment_id", "shipments", null_ids == 0,
               len(df), int(null_ids))

    # QC-2: planned_arrival > planned_departure
    invalid_dates = (df["planned_arrival"] <= df["planned_departure"]).sum()
    _record_qc(run_id, "arrival_after_departure", "shipments", invalid_dates == 0,
               len(df), int(invalid_dates))

    # QC-3: Valid status values
    valid_statuses = {"in_transit", "delivered", "delayed", "cancelled"}
    bad_status = (~df["status"].isin(valid_statuses)).sum()
    _record_qc(run_id, "valid_status", "shipments", bad_status == 0,
               len(df), int(bad_status))

    # Drop rows that fail critical checks
    df = df[df["shipment_id"].notna()]
    df = df[df["planned_arrival"] > df["planned_departure"]]

    # Computed columns
    df["transit_days_planned"] = (
        (df["planned_arrival"] - df["planned_departure"]).dt.total_seconds() / 86400
    ).round(2)

    df["delay_days"] = df["delay_hours"] / 24.0

    out = SILVER_DIR / "shipments.parquet"
    df.to_parquet(out, index=False)
    print(f"[silver] wrote {len(df)} shipments → {out}")
    return df


def transform_milestones(run_id: str, shipments_df: pd.DataFrame) -> pd.DataFrame:
    print("[silver] transforming milestones...")
    raw = json.loads((BRONZE_DIR / "milestones.json").read_text())
    df = pd.DataFrame(raw)

    for col in ["planned_time", "actual_time"]:
        df[col] = _parse_times(df[col])

    # QC-4: Milestones in chronological order per shipment
    df_sorted = df.sort_values(["shipment_id", "sequence"])
    out_of_order = (
        df_sorted.groupby("shipment_id")["planned_time"]
        .apply(lambda x: (x.diff().dropna() < pd.Timedelta(0)).any())
        .sum()
    )
    _record_qc(run_id, "milestones_chronological", "milestones",
               int(out_of_order) == 0, len(df), int(out_of_order))

    # QC-5: Every milestone shipment_id exists in shipments
    valid_ids = set(shipments_df["shipment_id"])
    orphans = (~df["shipment_id"].isin(valid_ids)).sum()
    _record_qc(run_id, "milestone_shipment_exists", "milestones",
               orphans == 0, len(df), int(orphans))

    df = df[df["shipment_id"].isin(valid_ids)]

    out = SILVER_DIR / "milestones.parquet"
    df.to_parquet(out, index=False)
    print(f"[silver] wrote {len(df)} milestones → {out}")
    return df


def transform_disruptions(run_id: str) -> pd.DataFrame:
    print("[silver] transforming disruptions...")
    raw = json.loads((BRONZE_DIR / "disruptions.json").read_text())
    df = pd.DataFrame(raw)

    df["start_date"] = pd.to_datetime(df["start_date"]).dt.date
    df["end_date"] = pd.to_datetime(df["end_date"], errors="coerce").dt.date

    # QC-6: end_date >= start_date where end_date is not null
    mask = df["end_date"].notna()
    invalid_dates = (df.loc[mask, "end_date"] < df.loc[mask, "start_date"]).sum()
    _record_qc(run_id, "disruption_dates_valid", "disruptions",
               invalid_dates == 0, int(mask.sum()), int(invalid_dates))

    # QC-7: Severity between 1 and 5
    bad_severity = (~df["severity"].between(1, 5)).sum()
    _record_qc(run_id, "disruption_severity_range", "disruptions",
               bad_severity == 0, len(df), int(bad_severity))

    out = SILVER_DIR / "disruptions.parquet"
    df.to_parquet(out, index=False)
    print(f"[silver] wrote {len(df)} disruptions → {out}")
    return df


def transform_lanes(run_id: str) -> pd.DataFrame:
    print("[silver] transforming lanes...")
    raw = json.loads((BRONZE_DIR / "lanes.json").read_text())
    df = pd.DataFrame(raw)

    # QC-8: origin != destination
    same = (df["origin"] == df["destination"]).sum()
    _record_qc(run_id, "lane_origin_ne_destination", "lanes",
               same == 0, len(df), int(same))

    out = SILVER_DIR / "lanes.parquet"
    df.to_parquet(out, index=False)
    print(f"[silver] wrote {len(df)} lanes → {out}")
    return df


def run(run_id: str) -> list:
    QC_RESULTS.clear()
    shipments = transform_shipments(run_id)
    transform_milestones(run_id, shipments)
    transform_disruptions(run_id)
    transform_lanes(run_id)
    print(f"[silver] done. {len(QC_RESULTS)} quality checks recorded.")
    return QC_RESULTS


if __name__ == "__main__":
    run(run_id="manual")
