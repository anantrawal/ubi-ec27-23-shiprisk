"""SQLAlchemy ORM models mirroring the PostgreSQL schema."""

import enum

from sqlalchemy import (
    BigInteger, Boolean, Column, Date, DateTime,
    Enum, ForeignKey, Integer, JSON, Numeric, String, Text, UniqueConstraint, func,
)
from sqlalchemy.orm import relationship

from db.session import Base


class TransportMode(str, enum.Enum):
    sea = "sea"
    air = "air"
    road = "road"
    rail = "rail"
    multimodal = "multimodal"


class ShipmentStatus(str, enum.Enum):
    in_transit = "in_transit"
    delivered = "delivered"
    delayed = "delayed"
    cancelled = "cancelled"


class DisruptionType(str, enum.Enum):
    port_congestion = "port_congestion"
    weather = "weather"
    strike = "strike"
    customs = "customs"
    mechanical = "mechanical"
    other = "other"


class MitigationStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    executed = "executed"


class UserRole(str, enum.Enum):
    analyst = "analyst"
    lead = "lead"


class ActionType(str, enum.Enum):
    reroute = "reroute"
    notify_customer = "notify_customer"
    escalate = "escalate"
    monitor = "monitor"


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(100), unique=True, nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(Enum(UserRole), nullable=False, default=UserRole.analyst)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Lane(Base):
    __tablename__ = "lanes"
    id = Column(Integer, primary_key=True)
    lane_code = Column(String(50), unique=True, nullable=False)
    origin_port = Column(String(100), nullable=False)
    destination_port = Column(String(100), nullable=False)
    origin_lat = Column(Numeric(9, 6))
    origin_lon = Column(Numeric(9, 6))
    dest_lat = Column(Numeric(9, 6))
    dest_lon = Column(Numeric(9, 6))
    mode = Column(Enum(TransportMode), nullable=False)
    avg_transit_days = Column(Integer)
    shipments = relationship("Shipment", back_populates="lane")
    performance = relationship("LanePerformance", back_populates="lane")


class Shipment(Base):
    __tablename__ = "shipments"
    id = Column(Integer, primary_key=True)
    shipment_id = Column(String(50), unique=True, nullable=False)
    lane_id = Column(Integer, ForeignKey("lanes.id"), nullable=False)
    carrier = Column(String(100), nullable=False)
    mode = Column(Enum(TransportMode), nullable=False)
    status = Column(Enum(ShipmentStatus), nullable=False, default=ShipmentStatus.in_transit)
    planned_departure = Column(DateTime(timezone=True), nullable=False)
    actual_departure = Column(DateTime(timezone=True))
    planned_arrival = Column(DateTime(timezone=True), nullable=False)
    actual_arrival = Column(DateTime(timezone=True))
    is_in_transit = Column(Boolean, nullable=False, default=False)
    cargo_type = Column(String(100))
    customer_id = Column(String(50))
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    lane = relationship("Lane", back_populates="shipments")
    milestones = relationship("Milestone", back_populates="shipment", cascade="all, delete-orphan")
    risk_score = relationship("RiskScore", back_populates="shipment", uselist=False)
    mitigations = relationship("Mitigation", back_populates="shipment")


class Milestone(Base):
    __tablename__ = "milestones"
    id = Column(Integer, primary_key=True)
    shipment_id = Column(Integer, ForeignKey("shipments.id", ondelete="CASCADE"), nullable=False)
    event_name = Column(String(100), nullable=False)
    planned_time = Column(DateTime(timezone=True), nullable=False)
    actual_time = Column(DateTime(timezone=True))
    location = Column(String(100))
    notes = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    shipment = relationship("Shipment", back_populates="milestones")


class Disruption(Base):
    __tablename__ = "disruptions"
    id = Column(Integer, primary_key=True)
    disruption_id = Column(String(50), unique=True, nullable=False)
    disruption_type = Column(Enum(DisruptionType), nullable=False)
    location = Column(String(100), nullable=False)
    location_lat = Column(Numeric(9, 6))
    location_lon = Column(Numeric(9, 6))
    start_date = Column(Date, nullable=False)
    end_date = Column(Date)
    severity = Column(Integer, nullable=False)
    description = Column(Text)


class RiskScore(Base):
    __tablename__ = "risk_scores"
    id = Column(Integer, primary_key=True)
    shipment_id = Column(Integer, ForeignKey("shipments.id", ondelete="CASCADE"), nullable=False, unique=True)
    score = Column(Numeric(5, 2), nullable=False)
    risk_level = Column(String(20), nullable=False)
    contributing_factors = Column(JSON)
    computed_at = Column(DateTime(timezone=True), server_default=func.now())
    shipment = relationship("Shipment", back_populates="risk_score")


class LanePerformance(Base):
    __tablename__ = "lane_performance"
    __table_args__ = (UniqueConstraint("lane_id", "computed_date", name="uq_lane_perf_lane_date"),)
    id = Column(Integer, primary_key=True)
    lane_id = Column(Integer, ForeignKey("lanes.id"), nullable=False)
    computed_date = Column(Date, nullable=False)
    total_shipments = Column(Integer, nullable=False, default=0)
    on_time_count = Column(Integer, nullable=False, default=0)
    delayed_count = Column(Integer, nullable=False, default=0)
    on_time_rate = Column(Numeric(5, 2), nullable=False)
    avg_delay_days = Column(Numeric(6, 2))
    p95_delay_days = Column(Numeric(6, 2))
    lane = relationship("Lane", back_populates="performance")


class Mitigation(Base):
    __tablename__ = "mitigations"
    id = Column(Integer, primary_key=True)
    shipment_id = Column(Integer, ForeignKey("shipments.id"), nullable=False)
    action_type = Column(Enum(ActionType), nullable=False)
    status = Column(Enum(MitigationStatus), nullable=False, default=MitigationStatus.pending)
    recommendation = Column(Text, nullable=False)
    expected_impact = Column(Text)
    tool_trace = Column(JSON)
    created_by = Column(Integer, ForeignKey("users.id"))
    reviewed_by = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    reviewed_at = Column(DateTime(timezone=True))
    shipment = relationship("Shipment", back_populates="mitigations")


class AuditLog(Base):
    __tablename__ = "audit_log"
    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    entity_type = Column(String(50), nullable=False)
    entity_id = Column(Integer, nullable=False)
    action = Column(String(100), nullable=False)
    old_value = Column(Text)
    new_value = Column(Text)
    performed_by = Column(Integer, ForeignKey("users.id"))
    performed_at = Column(DateTime(timezone=True), server_default=func.now())
    request_id = Column(String(100))


class DataQualityResult(Base):
    __tablename__ = "data_quality_results"
    id = Column(Integer, primary_key=True)
    pipeline_run_id = Column(String(100), nullable=False)
    check_name = Column(String(100), nullable=False)
    table_name = Column(String(100), nullable=False)
    passed = Column(Boolean, nullable=False)
    rows_checked = Column(Integer)
    rows_failed = Column(Integer)
    details = Column(Text)
    checked_at = Column(DateTime(timezone=True), server_default=func.now())
