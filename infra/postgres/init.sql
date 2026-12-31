-- ═══════════════════════════════════════════════════════════════════
--  ShipRisk – PostgreSQL Schema Initialization
--  Run automatically by Docker on first container start.
--  Also runnable manually: psql -U shiprisk_user -d shiprisk -f init.sql
-- ═══════════════════════════════════════════════════════════════════

-- Enable pgvector extension (needed for RAG embeddings)
-- The extension is named 'vector'. Embeddings are stored as JSON text today (ADR-004),
-- so a plain PostgreSQL image also works.
DO $$
BEGIN
  CREATE EXTENSION IF NOT EXISTS vector;
EXCEPTION WHEN OTHERS THEN
  RAISE NOTICE 'pgvector not available; continuing with JSON embeddings.';
END;
$$;

-- ── ENUM TYPES ───────────────────────────────────────────────────────

CREATE TYPE transport_mode AS ENUM ('sea', 'air', 'road', 'rail', 'multimodal');
CREATE TYPE shipment_status AS ENUM ('in_transit', 'delivered', 'delayed', 'cancelled');
CREATE TYPE disruption_type AS ENUM ('port_congestion', 'weather', 'strike', 'customs', 'mechanical', 'other');
CREATE TYPE mitigation_status AS ENUM ('pending', 'approved', 'rejected', 'executed');
CREATE TYPE user_role AS ENUM ('analyst', 'lead');
CREATE TYPE action_type AS ENUM ('reroute', 'notify_customer', 'escalate', 'monitor');

-- ── USERS ────────────────────────────────────────────────────────────

CREATE TABLE users (
    id              SERIAL PRIMARY KEY,
    username        VARCHAR(100) NOT NULL UNIQUE,
    email           VARCHAR(255) NOT NULL UNIQUE,
    hashed_password VARCHAR(255) NOT NULL,
    role            user_role    NOT NULL DEFAULT 'analyst',
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- ── LANES ────────────────────────────────────────────────────────────
-- A lane is a named origin→destination route

CREATE TABLE lanes (
    id              SERIAL PRIMARY KEY,
    lane_code       VARCHAR(50)  NOT NULL UNIQUE,   -- e.g. "MUM-SHG-SEA"
    origin_port     VARCHAR(100) NOT NULL,
    destination_port VARCHAR(100) NOT NULL,
    origin_lat      NUMERIC(9,6),
    origin_lon      NUMERIC(9,6),
    dest_lat        NUMERIC(9,6),
    dest_lon        NUMERIC(9,6),
    mode            transport_mode NOT NULL,
    avg_transit_days INTEGER,
    CHECK (origin_port <> destination_port)
);

CREATE INDEX idx_lanes_code ON lanes(lane_code);

-- ── SHIPMENTS ────────────────────────────────────────────────────────

CREATE TABLE shipments (
    id                  SERIAL PRIMARY KEY,
    shipment_id         VARCHAR(50)   NOT NULL UNIQUE,  -- e.g. "SHP-00001"
    lane_id             INTEGER       NOT NULL REFERENCES lanes(id),
    carrier             VARCHAR(100)  NOT NULL,
    mode                transport_mode NOT NULL,
    status              shipment_status NOT NULL DEFAULT 'in_transit',
    planned_departure   TIMESTAMPTZ   NOT NULL,
    actual_departure    TIMESTAMPTZ,
    planned_arrival     TIMESTAMPTZ   NOT NULL,
    actual_arrival      TIMESTAMPTZ,
    is_in_transit       BOOLEAN       NOT NULL DEFAULT FALSE,
    cargo_type          VARCHAR(100),
    customer_id         VARCHAR(50),
    created_at          TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_shipments_lane   ON shipments(lane_id);
CREATE INDEX idx_shipments_status ON shipments(status);
CREATE INDEX idx_shipments_transit ON shipments(is_in_transit);
CREATE INDEX idx_shipments_carrier ON shipments(carrier);

-- ── MILESTONES ───────────────────────────────────────────────────────
-- Events in a shipment's lifecycle

CREATE TABLE milestones (
    id              SERIAL PRIMARY KEY,
    shipment_id     INTEGER      NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
    event_name      VARCHAR(100) NOT NULL,  -- e.g. "Departed Origin", "Customs Cleared"
    planned_time    TIMESTAMPTZ  NOT NULL,
    actual_time     TIMESTAMPTZ,
    location        VARCHAR(100),
    notes           TEXT,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_milestones_shipment ON milestones(shipment_id);

-- ── DISRUPTIONS ──────────────────────────────────────────────────────

CREATE TABLE disruptions (
    id              SERIAL PRIMARY KEY,
    disruption_id   VARCHAR(50)    NOT NULL UNIQUE,
    disruption_type disruption_type NOT NULL,
    location        VARCHAR(100)   NOT NULL,
    location_lat    NUMERIC(9,6),
    location_lon    NUMERIC(9,6),
    start_date      DATE           NOT NULL,
    end_date        DATE,
    severity        INTEGER        NOT NULL CHECK (severity BETWEEN 1 AND 5),
    description     TEXT,
    CHECK (end_date IS NULL OR end_date >= start_date)
);

CREATE INDEX idx_disruptions_location ON disruptions(location);
CREATE INDEX idx_disruptions_dates    ON disruptions(start_date, end_date);

-- ── RISK SCORES ──────────────────────────────────────────────────────
-- One row per in-transit shipment, updated daily by the pipeline

CREATE TABLE risk_scores (
    id              SERIAL PRIMARY KEY,
    shipment_id     INTEGER      NOT NULL REFERENCES shipments(id) ON DELETE CASCADE,
    score           NUMERIC(5,2) NOT NULL CHECK (score BETWEEN 0 AND 100),
    risk_level      VARCHAR(20)  NOT NULL CHECK (risk_level IN ('low', 'medium', 'high', 'critical')),
    contributing_factors JSONB,            -- e.g. {"lane_delay_rate": 0.4, "disruption_nearby": true}
    computed_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    UNIQUE (shipment_id)                   -- one active score per shipment
);

CREATE INDEX idx_risk_scores_level ON risk_scores(risk_level);
CREATE INDEX idx_risk_scores_score ON risk_scores(score DESC);

-- ── LANE PERFORMANCE (Gold table mirror) ────────────────────────────

CREATE TABLE lane_performance (
    id                  SERIAL PRIMARY KEY,
    lane_id             INTEGER      NOT NULL REFERENCES lanes(id),
    computed_date       DATE         NOT NULL,
    total_shipments     INTEGER      NOT NULL DEFAULT 0,
    on_time_count       INTEGER      NOT NULL DEFAULT 0,
    delayed_count       INTEGER      NOT NULL DEFAULT 0,
    on_time_rate        NUMERIC(5,2) NOT NULL CHECK (on_time_rate BETWEEN 0 AND 100),
    avg_delay_days      NUMERIC(6,2),
    p95_delay_days      NUMERIC(6,2),
    UNIQUE (lane_id, computed_date)
);

CREATE INDEX idx_lane_perf_lane ON lane_performance(lane_id);
CREATE INDEX idx_lane_perf_date ON lane_performance(computed_date DESC);

-- ── MITIGATIONS ──────────────────────────────────────────────────────

CREATE TABLE mitigations (
    id              SERIAL PRIMARY KEY,
    shipment_id     INTEGER         NOT NULL REFERENCES shipments(id),
    action_type     action_type     NOT NULL,
    status          mitigation_status NOT NULL DEFAULT 'pending',
    recommendation  TEXT            NOT NULL,   -- agent's full recommendation text
    expected_impact TEXT,
    tool_trace      JSONB,                       -- agent tool call trace (AC-13)
    created_by      INTEGER         REFERENCES users(id),
    reviewed_by     INTEGER         REFERENCES users(id),
    created_at      TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    reviewed_at     TIMESTAMPTZ
);

CREATE INDEX idx_mitigations_shipment ON mitigations(shipment_id);
CREATE INDEX idx_mitigations_status   ON mitigations(status);

-- ── AUDIT LOG ────────────────────────────────────────────────────────
-- Records every approval, rejection and status change (AC-05)

CREATE TABLE audit_log (
    id              BIGSERIAL PRIMARY KEY,
    entity_type     VARCHAR(50)  NOT NULL,   -- 'mitigation', 'shipment', etc.
    entity_id       INTEGER      NOT NULL,
    action          VARCHAR(100) NOT NULL,   -- 'approved', 'rejected', 'status_changed'
    old_value       TEXT,
    new_value       TEXT,
    performed_by    INTEGER      REFERENCES users(id),
    performed_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    request_id      VARCHAR(100)             -- for log correlation
);

CREATE INDEX idx_audit_entity   ON audit_log(entity_type, entity_id);
CREATE INDEX idx_audit_time     ON audit_log(performed_at DESC);
CREATE INDEX idx_audit_user     ON audit_log(performed_by);

-- ── DATA QUALITY CHECKS ──────────────────────────────────────────────
-- Pipeline stores quality check results here (surfaced in the UI)

CREATE TABLE data_quality_results (
    id              SERIAL PRIMARY KEY,
    pipeline_run_id VARCHAR(100) NOT NULL,
    check_name      VARCHAR(100) NOT NULL,
    table_name      VARCHAR(100) NOT NULL,
    passed          BOOLEAN      NOT NULL,
    rows_checked    INTEGER,
    rows_failed     INTEGER,
    details         TEXT,
    checked_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_dq_run ON data_quality_results(pipeline_run_id);

-- ── RAG DOCUMENT CHUNKS ──────────────────────────────────────────────
-- Stores chunked + embedded knowledge corpus

CREATE TABLE document_chunks (
    id              SERIAL PRIMARY KEY,
    doc_name        VARCHAR(255) NOT NULL,  -- e.g. "mitigation_playbook"
    section         VARCHAR(255),
    chunk_index     INTEGER      NOT NULL,
    content         TEXT         NOT NULL,
    embedding       text,                   -- stored as JSON array; cast to vector when pgvector available
    metadata        JSONB,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_chunks_doc ON document_chunks(doc_name);

-- ═══════════════════════════════════════════════════════════════════
--  SEED DATA – demo users and reference lanes
-- ═══════════════════════════════════════════════════════════════════

-- Demo users (passwords are bcrypt hashes; real values set via seed script)
-- Analyst: username=analyst_user  password=analyst123
-- Lead:    username=lead_user     password=lead123
INSERT INTO users (username, email, hashed_password, role) VALUES
    ('analyst_user', 'analyst@shiprisk.local',
     '$2b$12$placeholder_analyst_hash_replace_with_seed_script', 'analyst'),
    ('lead_user', 'lead@shiprisk.local',
     '$2b$12$placeholder_lead_hash_replace_with_seed_script', 'lead')
ON CONFLICT (username) DO NOTHING;

-- Reference lanes (origin ≠ destination enforced by CHECK constraint)
INSERT INTO lanes (lane_code, origin_port, destination_port, origin_lat, origin_lon, dest_lat, dest_lon, mode, avg_transit_days) VALUES
    ('MUM-SHG-SEA', 'Mumbai', 'Shanghai',    18.9220, 72.8347, 31.2304, 121.4737, 'sea', 18),
    ('SHG-LAX-SEA', 'Shanghai', 'Los Angeles', 31.2304, 121.4737, 33.7701, -118.1937, 'sea', 14),
    ('FRA-JFK-AIR', 'Frankfurt', 'New York',  50.0379, 8.5622,  40.6413, -73.7781, 'air', 1),
    ('DXB-SIN-SEA', 'Dubai', 'Singapore',    25.2532, 55.3657, 1.3644,  103.9915, 'sea', 10),
    ('MUM-DEL-ROA', 'Mumbai', 'Delhi',       18.9220, 72.8347, 28.5562, 77.1000,  'road', 2),
    ('ROT-MUM-SEA', 'Rotterdam', 'Mumbai',   51.9494, 4.1427,  18.9220, 72.8347,  'sea', 22),
    ('HKG-SYD-SEA', 'Hong Kong', 'Sydney',   22.3089, 113.9144, -33.8688, 151.2093, 'sea', 12),
    ('ORD-LHR-AIR', 'Chicago', 'London',     41.9742, -87.9073, 51.4775, -0.4614, 'air', 1)
ON CONFLICT (lane_code) DO NOTHING;
