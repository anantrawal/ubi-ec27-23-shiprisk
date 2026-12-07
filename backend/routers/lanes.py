from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from core.dependencies import get_current_user
from db.session import get_db
from models.orm import Lane, LanePerformance, User
from models.schemas import LanePerformanceOut, LaneOut
from typing import List

router = APIRouter(prefix="/lanes", tags=["lanes"])


@router.get("/", response_model=List[LaneOut])
def list_lanes(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return db.query(Lane).all()


@router.get("/{lane_code}/performance", response_model=LanePerformanceOut)
def get_lane_performance(
    lane_code: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """GET /lanes/{id}/performance — latest performance metrics for a lane."""
    lane = db.query(Lane).filter(Lane.lane_code == lane_code).first()
    if not lane:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lane not found")

    perf = (
        db.query(LanePerformance)
        .filter(LanePerformance.lane_id == lane.id)
        .order_by(LanePerformance.computed_date.desc())
        .first()
    )
    if not perf:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No performance data yet")

    return LanePerformanceOut(
        lane_code=lane.lane_code,
        origin_port=lane.origin_port,
        destination_port=lane.destination_port,
        mode=lane.mode.value,
        computed_date=perf.computed_date,
        total_shipments=perf.total_shipments,
        on_time_count=perf.on_time_count,
        delayed_count=perf.delayed_count,
        on_time_rate=float(perf.on_time_rate),
        avg_delay_days=float(perf.avg_delay_days) if perf.avg_delay_days else None,
        p95_delay_days=float(perf.p95_delay_days) if perf.p95_delay_days else None,
    )
