from typing import Literal, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from core.dependencies import get_current_user
from db.session import get_db
from models.orm import RiskScore, Shipment, TransportMode, User
from models.schemas import PaginatedResponse, RiskSummary, ShipmentDetail, ShipmentListItem
import math

router = APIRouter(prefix="/shipments", tags=["shipments"])


@router.get("/at-risk", response_model=PaginatedResponse)
def get_at_risk_shipments(
    search: Optional[str] = Query(None, max_length=50, description="Part of a shipment ID"),
    risk_level: Optional[Literal["low", "medium", "high", "critical"]] = Query(None),
    carrier: Optional[str] = Query(None),
    mode: Optional[TransportMode] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """GET /shipments/at-risk — paginated list of in-transit shipments with risk scores."""
    q = (
        db.query(Shipment)
        .options(
            joinedload(Shipment.lane),
            joinedload(Shipment.risk_score),
        )
        .join(RiskScore, Shipment.id == RiskScore.shipment_id)
        .filter(Shipment.is_in_transit.is_(True))
    )

    if search:
        q = q.filter(Shipment.shipment_id.ilike(f"%{search.strip()}%"))
    if risk_level:
        q = q.filter(RiskScore.risk_level == risk_level)
    if carrier:
        q = q.filter(Shipment.carrier.ilike(f"%{carrier}%"))
    if mode:
        q = q.filter(Shipment.mode == mode.value)

    q = q.order_by(RiskScore.score.desc(), Shipment.planned_arrival.asc())

    total = q.count()
    items = q.offset((page - 1) * page_size).limit(page_size).all()

    return PaginatedResponse(
        items=[ShipmentListItem.model_validate(s) for s in items],
        total=total,
        page=page,
        page_size=page_size,
        pages=math.ceil(total / page_size),
    )


@router.get("/summary", response_model=RiskSummary)
def get_risk_summary(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """GET /shipments/summary - in-transit shipment counts per risk level."""
    rows = (
        db.query(RiskScore.risk_level, func.count(RiskScore.id))
        .join(Shipment, Shipment.id == RiskScore.shipment_id)
        .filter(Shipment.is_in_transit.is_(True))
        .group_by(RiskScore.risk_level)
        .all()
    )
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    counts.update({level: n for level, n in rows})
    return {"total": sum(counts.values()), **counts}


@router.get("/{shipment_id}", response_model=ShipmentDetail)
def get_shipment_detail(
    shipment_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """GET /shipments/{shipment_id} — full shipment detail with milestones."""
    s = (
        db.query(Shipment)
        .options(
            joinedload(Shipment.lane),
            joinedload(Shipment.risk_score),
            joinedload(Shipment.milestones),
        )
        .filter(Shipment.shipment_id == shipment_id)
        .first()
    )
    if not s:
        from fastapi import HTTPException, status
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment not found")
    return ShipmentDetail.model_validate(s)
