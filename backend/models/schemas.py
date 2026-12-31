"""Pydantic v2 schemas for all API request/response models."""

from datetime import date, datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


# ── Auth ─────────────────────────────────────────────────────────────

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TokenData(BaseModel):
    username: Optional[str] = None
    role: Optional[str] = None


# ── Users ────────────────────────────────────────────────────────────

class UserOut(BaseModel):
    id: int
    username: str
    email: str
    role: str
    is_active: bool
    model_config = {"from_attributes": True}


# ── Lanes ────────────────────────────────────────────────────────────

class LaneOut(BaseModel):
    id: int
    lane_code: str
    origin_port: str
    destination_port: str
    mode: str
    avg_transit_days: Optional[int]
    model_config = {"from_attributes": True}


class LanePerformanceOut(BaseModel):
    lane_code: str
    origin_port: str
    destination_port: str
    mode: str
    computed_date: date
    total_shipments: int
    on_time_count: int
    delayed_count: int
    on_time_rate: float
    avg_delay_days: Optional[float]
    p95_delay_days: Optional[float]
    model_config = {"from_attributes": True}


# ── Shipments ────────────────────────────────────────────────────────

class MilestoneOut(BaseModel):
    id: int
    event_name: str
    planned_time: datetime
    actual_time: Optional[datetime]
    location: Optional[str]
    model_config = {"from_attributes": True}


class RiskScoreOut(BaseModel):
    score: float
    risk_level: str
    contributing_factors: Optional[Dict[str, float]] = None
    computed_at: datetime
    model_config = {"from_attributes": True}


class ShipmentListItem(BaseModel):
    id: int
    shipment_id: str
    carrier: str
    mode: str
    status: str
    planned_arrival: datetime
    actual_arrival: Optional[datetime]
    is_in_transit: bool
    cargo_type: Optional[str]
    customer_id: Optional[str]
    lane: LaneOut
    risk_score: Optional[RiskScoreOut]
    model_config = {"from_attributes": True}


class ShipmentDetail(ShipmentListItem):
    planned_departure: datetime
    actual_departure: Optional[datetime]
    milestones: List[MilestoneOut] = []


class RiskSummary(BaseModel):
    total: int
    critical: int
    high: int
    medium: int
    low: int


# ── Data quality ─────────────────────────────────────────────────────

class DataQualityCheck(BaseModel):
    check_name: str
    table_name: str
    passed: bool
    rows_checked: Optional[int]
    rows_failed: Optional[int]
    model_config = {"from_attributes": True}


class DataQualityRun(BaseModel):
    pipeline_run_id: Optional[str] = None
    checked_at: Optional[datetime] = None
    passed: int
    failed: int
    checks: List[DataQualityCheck]


# ── Disruptions ──────────────────────────────────────────────────────

class DisruptionOut(BaseModel):
    id: int
    disruption_id: str
    disruption_type: str
    location: str
    start_date: date
    end_date: Optional[date]
    severity: int
    description: Optional[str]
    model_config = {"from_attributes": True}


# ── Mitigations ──────────────────────────────────────────────────────

class MitigationCreate(BaseModel):
    shipment_id: int
    action_type: str
    recommendation: str
    expected_impact: Optional[str] = None
    tool_trace: Optional[Any] = None


class MitigationOut(BaseModel):
    id: int
    shipment_id: int
    action_type: str
    status: str
    recommendation: str
    expected_impact: Optional[str]
    tool_trace: Optional[Any]
    created_at: datetime
    reviewed_at: Optional[datetime]
    model_config = {"from_attributes": True}


class ApprovalRequest(BaseModel):
    approved: bool
    notes: Optional[str] = None


# ── Chat / RAG ───────────────────────────────────────────────────────

class ChatMessage(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    document: Optional[Literal["mitigation_playbook", "carrier_contracts", "notification_templates"]] = None


class CitationOut(BaseModel):
    doc_name: str
    section: Optional[str]
    chunk_index: int
    content_snippet: str


class ChatResponse(BaseModel):
    answer: str
    citations: List[CitationOut]
    trace: List[Any] = []


# ── Agent ────────────────────────────────────────────────────────────

class AgentRequest(BaseModel):
    shipment_id: str


class AgentResponse(BaseModel):
    recommendation: str
    action_type: str
    expected_impact: str
    tool_trace: List[Any]
    mitigation_id: int


# ── Pagination ───────────────────────────────────────────────────────

class PaginatedResponse(BaseModel):
    items: List[Any]
    total: int
    page: int
    page_size: int
    pages: int


# ── Health ───────────────────────────────────────────────────────────

class HealthResponse(BaseModel):
    status: str
    database: str
    version: str = "1.0.0"


# ── Error ────────────────────────────────────────────────────────────

class ErrorResponse(BaseModel):
    error: str
    detail: Optional[str] = None
    request_id: Optional[str] = None
