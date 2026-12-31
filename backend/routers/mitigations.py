from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from core.dependencies import get_current_user, require_lead
from db.session import get_db
from models.orm import AuditLog, Mitigation, MitigationStatus, Shipment, User
from models.schemas import MitigationOut, ApprovalRequest
from typing import List, Optional

router = APIRouter(prefix="/mitigations", tags=["mitigations"])


@router.post("/{shipment_id}/recommend", response_model=MitigationOut, status_code=201)
def recommend_mitigation(
    shipment_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    POST /mitigations/{shipment_id}/recommend
    Triggers the LangGraph Mitigation Agent and stores its recommendation as PENDING.
    Agent output is a draft only — no action is taken until Lead approves (AC-05).
    """
    from services.agent_service import AgentError, run_mitigation_agent

    shipment = db.query(Shipment).filter(Shipment.shipment_id == shipment_id).first()
    if not shipment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment not found")

    try:
        result = run_mitigation_agent(shipment_id=shipment_id, db=db)
    except AgentError as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Mitigation agent unavailable: {e}",
        )

    mitigation = Mitigation(
        shipment_id=shipment.id,
        action_type=result["action_type"],
        status="pending",
        recommendation=result["recommendation"],
        expected_impact=result.get("expected_impact"),
        tool_trace=result.get("tool_trace"),
        created_by=current_user.id,
    )
    db.add(mitigation)
    db.commit()
    db.refresh(mitigation)
    return mitigation


@router.post("/{mitigation_id}/approve", response_model=MitigationOut)
def approve_mitigation(
    mitigation_id: int,
    body: ApprovalRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_lead),   # 403 if not lead (AC-05)
):
    """
    POST /mitigations/{id}/approve
    Lead approves or rejects. Writes audit_log record on every decision (AC-05).
    """
    mitigation = db.query(Mitigation).filter(Mitigation.id == mitigation_id).first()
    if not mitigation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mitigation not found")
    if mitigation.status != "pending":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Mitigation is already {mitigation.status}")

    old_status = mitigation.status
    new_status = "approved" if body.approved else "rejected"
    mitigation.status = new_status
    mitigation.reviewed_by = current_user.id
    mitigation.reviewed_at = datetime.now(timezone.utc)

    # Audit log — required by AC-05
    audit = AuditLog(
        entity_type="mitigation",
        entity_id=mitigation.id,
        action=new_status,
        old_value=old_status,
        new_value=new_status,
        performed_by=current_user.id,
        request_id=getattr(request.state, "request_id", None),
    )
    db.add(audit)
    db.commit()
    db.refresh(mitigation)
    return mitigation


@router.get("/", response_model=List[MitigationOut])
def list_mitigations(
    status_filter: Optional[MitigationStatus] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(Mitigation)
    if status_filter:
        q = q.filter(Mitigation.status == status_filter.value)
    q = q.order_by(Mitigation.created_at.desc(), Mitigation.id.desc())
    return q.offset((page - 1) * page_size).limit(page_size).all()
