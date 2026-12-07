"""
ShipRisk – Pipeline Runner
Single command that executes the full Bronze → Silver → Gold pipeline.
Usage:
    python run_pipeline.py
    python run_pipeline.py --seed 42 --historical 50000 --in-transit 2000
"""

import argparse
import os
import uuid
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()

from bronze.generator import generate
from silver.transform import run as silver_run
from gold.aggregate import (
    compute_lane_performance,
    compute_risk_scores,
    load_to_postgres,
)

import pandas as pd
from pathlib import Path

SILVER_DIR = Path(__file__).parent.parent / "data" / "silver"


def main():
    parser = argparse.ArgumentParser(description="ShipRisk Data Pipeline")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--historical", type=int, default=50_000)
    parser.add_argument("--in-transit", type=int, default=2_000)
    parser.add_argument("--disruptions", type=int, default=300)
    parser.add_argument("--skip-db", action="store_true",
                        help="Skip PostgreSQL load (useful for local testing)")
    args = parser.parse_args()

    run_id = str(uuid.uuid4())[:8]
    started = datetime.now(timezone.utc)
    print(f"\n{'='*60}")
    print(f"  ShipRisk Pipeline Run: {run_id}")
    print(f"  Started: {started.isoformat()}")
    print(f"{'='*60}\n")

    # ── BRONZE ────────────────────────────────────────────────────
    print("── BRONZE ──────────────────────────────────────────────")
    generate(
        n_historical=args.historical,
        n_in_transit=args.in_transit,
        n_disruptions=args.disruptions,
        seed=args.seed,
    )

    # ── SILVER ────────────────────────────────────────────────────
    print("\n── SILVER ──────────────────────────────────────────────")
    qc_results = silver_run(run_id=run_id)

    # ── GOLD ──────────────────────────────────────────────────────
    print("\n── GOLD ────────────────────────────────────────────────")
    ships = pd.read_parquet(SILVER_DIR / "shipments.parquet")
    miles = pd.read_parquet(SILVER_DIR / "milestones.parquet")
    disrs = pd.read_parquet(SILVER_DIR / "disruptions.parquet")
    lns = pd.read_parquet(SILVER_DIR / "lanes.parquet")

    lane_perf = compute_lane_performance(ships, lns)
    risk_scores = compute_risk_scores(ships, disrs, lane_perf)

    if not args.skip_db:
        load_to_postgres(lane_perf, risk_scores, ships, miles, disrs, lns, qc_results)
    else:
        print("[pipeline] --skip-db set; skipping PostgreSQL load")

    elapsed = (datetime.now(timezone.utc) - started).total_seconds()
    passed = sum(1 for q in qc_results if q["passed"])
    failed = sum(1 for q in qc_results if not q["passed"])

    print(f"\n{'='*60}")
    print(f"  Pipeline complete in {elapsed:.1f}s")
    print(f"  Quality checks: {passed} passed, {failed} failed")
    print(f"{'='*60}\n")

    if failed > 0:
        print("WARNING: Some quality checks failed. Review data_quality_results table.")


if __name__ == "__main__":
    main()
