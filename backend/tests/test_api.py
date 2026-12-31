"""
Backend API tests.
Target: ≥60% line coverage (AC-09).
Tests AC-05 (approval gate), AC-11 (401/403).
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from db.session import Base, get_db
from main import app
from models.orm import User, Lane, Shipment, RiskScore, Mitigation
from core.security import hash_password

# In-memory SQLite for tests
SQLALCHEMY_DATABASE_URL = "sqlite:///./test.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()

    # Seed users
    analyst = User(username="analyst", email="a@test.com",
                   hashed_password=hash_password("pass"), role="analyst", is_active=True)
    lead = User(username="lead", email="l@test.com",
                hashed_password=hash_password("pass"), role="lead", is_active=True)
    db.add_all([analyst, lead])

    # Seed lane + shipment + risk score
    lane = Lane(lane_code="TEST-LANE", origin_port="A", destination_port="B", mode="sea")
    db.add(lane)
    db.flush()

    from datetime import datetime, timezone, timedelta
    ship = Shipment(
        shipment_id="SHP-TEST-01",
        lane_id=lane.id,
        carrier="TestCarrier",
        mode="sea",
        status="in_transit",
        planned_departure=datetime.now(timezone.utc) - timedelta(days=5),
        planned_arrival=datetime.now(timezone.utc) + timedelta(days=5),
        is_in_transit=True,
    )
    db.add(ship)
    db.flush()

    rs = RiskScore(shipment_id=ship.id, score=75.0, risk_level="critical")
    db.add(rs)
    db.commit()

    yield

    db.close()
    Base.metadata.drop_all(bind=engine)


client = TestClient(app)


def _login(username: str, password: str = "pass") -> str:
    r = client.post("/auth/login", data={"username": username, "password": password})
    assert r.status_code == 200
    return r.json()["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ── Auth tests ───────────────────────────────────────────────────────

def test_login_success():
    r = client.post("/auth/login", data={"username": "analyst", "password": "pass"})
    assert r.status_code == 200
    assert "access_token" in r.json()


def test_login_wrong_password():
    r = client.post("/auth/login", data={"username": "analyst", "password": "wrong"})
    assert r.status_code == 401


def test_me_authenticated():
    token = _login("analyst")
    r = client.get("/auth/me", headers=_auth(token))
    assert r.status_code == 200
    assert r.json()["username"] == "analyst"


def test_me_unauthenticated():
    """AC-11: unauthenticated → 401."""
    r = client.get("/auth/me")
    assert r.status_code == 401


# ── Shipments tests ──────────────────────────────────────────────────

def test_at_risk_requires_auth():
    """AC-11: protected endpoint returns 401 without token."""
    r = client.get("/shipments/at-risk")
    assert r.status_code == 401


def test_at_risk_returns_data():
    token = _login("analyst")
    r = client.get("/shipments/at-risk", headers=_auth(token))
    assert r.status_code == 200
    body = r.json()
    assert "items" in body
    assert "total" in body


def test_shipment_detail_not_found():
    token = _login("analyst")
    r = client.get("/shipments/SHP-NONEXISTENT", headers=_auth(token))
    assert r.status_code == 404


# ── Health ───────────────────────────────────────────────────────────

def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


# ── Approval gate tests (AC-05) ──────────────────────────────────────

def test_approve_requires_lead_role():
    """AC-05: analyst cannot approve — must get 403."""
    analyst_token = _login("analyst")

    # Create a pending mitigation
    db = TestingSessionLocal()
    ship = db.query(Shipment).filter(Shipment.shipment_id == "SHP-TEST-01").first()
    m = Mitigation(
        shipment_id=ship.id,
        action_type="monitor",
        status="pending",
        recommendation="Test recommendation",
    )
    db.add(m)
    db.commit()
    mitigation_id = m.id
    db.close()

    r = client.post(
        f"/mitigations/{mitigation_id}/approve",
        json={"approved": True},
        headers=_auth(analyst_token),
    )
    assert r.status_code == 403, f"Expected 403 for analyst approving, got {r.status_code}"


def test_approve_as_lead_succeeds():
    """AC-05: lead can approve and audit_log is written."""
    lead_token = _login("lead")

    db = TestingSessionLocal()
    ship = db.query(Shipment).filter(Shipment.shipment_id == "SHP-TEST-01").first()
    m = Mitigation(
        shipment_id=ship.id,
        action_type="notify_customer",
        status="pending",
        recommendation="Notify customer of 2-day delay",
    )
    db.add(m)
    db.commit()
    mitigation_id = m.id
    db.close()

    r = client.post(
        f"/mitigations/{mitigation_id}/approve",
        json={"approved": True},
        headers=_auth(lead_token),
    )
    assert r.status_code == 200
    assert r.json()["status"] == "approved"

    # Verify audit_log was written (AC-05)
    from models.orm import AuditLog
    db = TestingSessionLocal()
    log = db.query(AuditLog).filter(AuditLog.entity_id == mitigation_id).first()
    assert log is not None, "audit_log entry must be created on approval (AC-05)"
    assert log.action == "approved"
    db.close()


def test_reject_as_lead():
    lead_token = _login("lead")

    db = TestingSessionLocal()
    ship = db.query(Shipment).filter(Shipment.shipment_id == "SHP-TEST-01").first()
    m = Mitigation(
        shipment_id=ship.id,
        action_type="reroute",
        status="pending",
        recommendation="Re-route via Chennai",
    )
    db.add(m)
    db.commit()
    mitigation_id = m.id
    db.close()

    r = client.post(
        f"/mitigations/{mitigation_id}/approve",
        json={"approved": False, "notes": "Not cost-effective"},
        headers=_auth(lead_token),
    )
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"


def test_double_approve_rejected():
    lead_token = _login("lead")

    db = TestingSessionLocal()
    ship = db.query(Shipment).filter(Shipment.shipment_id == "SHP-TEST-01").first()
    m = Mitigation(
        shipment_id=ship.id,
        action_type="monitor",
        status="pending",
        recommendation="Monitor closely",
    )
    db.add(m)
    db.commit()
    mitigation_id = m.id
    db.close()

    client.post(f"/mitigations/{mitigation_id}/approve",
                json={"approved": True}, headers=_auth(lead_token))
    r = client.post(f"/mitigations/{mitigation_id}/approve",
                    json={"approved": True}, headers=_auth(lead_token))
    assert r.status_code == 400  # already approved


# ── Data quality, summary, lanes, error schema ───────────────────────

def test_quality_latest_returns_only_newest_run():
    from models.orm import DataQualityResult
    db = TestingSessionLocal()
    db.add_all([
        DataQualityResult(pipeline_run_id="old", check_name="a", table_name="t", passed=False, rows_checked=1, rows_failed=1),
        DataQualityResult(pipeline_run_id="new", check_name="a", table_name="t", passed=True, rows_checked=1, rows_failed=0),
    ])
    db.commit()
    db.close()
    r = client.get("/quality/latest", headers=_auth(_login("analyst")))
    assert r.status_code == 200
    assert r.json()["pipeline_run_id"] == "new"
    assert (r.json()["passed"], r.json()["failed"]) == (1, 0)


def test_quality_requires_auth():
    assert client.get("/quality/latest").status_code == 401


def test_summary_counts_in_transit_by_level():
    r = client.get("/shipments/summary", headers=_auth(_login("analyst")))
    assert r.json() == {"total": 1, "critical": 1, "high": 0, "medium": 0, "low": 0}


def test_unknown_lane_uses_common_error_schema():
    r = client.get("/lanes/NOPE/performance", headers=_auth(_login("analyst")))
    assert r.status_code == 404
    assert r.json()["detail"] == "Lane not found"
    assert set(r.json()) == {"error", "detail", "request_id"}
    assert r.json()["request_id"] == r.headers["X-Request-ID"]


def test_validation_error_uses_common_error_schema():
    r = client.get("/shipments/at-risk?mode=boat", headers=_auth(_login("analyst")))
    assert r.status_code == 422
    assert set(r.json()) == {"error", "detail", "request_id"}
    assert "mode" in r.json()["detail"]


def test_search_by_shipment_id():
    headers = _auth(_login("analyst"))
    assert client.get("/shipments/at-risk?search=test-01", headers=headers).json()["total"] == 1
    assert client.get("/shipments/at-risk?search=SHP-999", headers=headers).json()["total"] == 0


def test_audit_row_stores_the_request_id():
    from models.orm import AuditLog
    db = TestingSessionLocal()
    m = Mitigation(shipment_id=db.query(Shipment).first().id, action_type="monitor",
                   status="pending", recommendation="Keep monitoring.")
    db.add(m)
    db.commit()
    r = client.post(f"/mitigations/{m.id}/approve", json={"approved": True}, headers=_auth(_login("lead")))
    assert r.status_code == 200
    assert db.query(AuditLog).one().request_id == r.headers["X-Request-ID"]
    db.close()
