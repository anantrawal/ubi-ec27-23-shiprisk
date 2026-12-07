# ShipRisk: Shipment Delay Risk Intelligence

> **UsefulBI Pre-Onboarding Engineering Challenge 2027**
> Assignment ID: UBI-EC27-23 | Candidate: Anant Rawal | NIT-KKR

[![CI](https://github.com/anant-rawal/ubi-ec27-23-shiprisk/actions/workflows/ci.yml/badge.svg)](https://github.com/anant-rawal/ubi-ec27-23-shiprisk/actions)

---

## Business Problem

Logistics control towers discover shipment delays only when customers complain.
Lane-level performance history and live disruption events are never combined into a
proactive risk view, so mitigation decisions are reactive and inconsistent.

**ShipRisk** scores every in-transit shipment for delay risk daily, presents a ranked
at-risk list to analysts, and surfaces a playbook-grounded AI agent that recommends
mitigations — which a control-tower lead must approve before any action is taken.

**KPIs this addresses:**
- Time-to-mitigation-decision (target: same day vs. next-day reactive)
- % of high-risk shipments with a documented mitigation plan
- Audit completeness (100% of approved actions must have an audit trail)

---

## Repository Structure

```
ubi-ec27-23-shiprisk/
├── frontend/          React (Vite) SPA — 4 screens + chat panel
├── backend/           FastAPI — REST API, JWT auth, service layer
├── pipelines/         Bronze → Silver → Gold data pipeline (PySpark / DuckDB)
├── ai/                RAG chain + LangGraph Mitigation Agent
├── infra/             Docker configs, PostgreSQL init SQL
├── docs/              ADRs, architecture diagrams, runbook assets
├── tests/             Integration and end-to-end tests
├── .github/workflows/ GitHub Actions CI
├── docker-compose.yml One-command full-stack startup
├── .env.example       Configuration template (no secrets)
└── README.md          This file
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 18, Vite, Recharts, React Router |
| Backend | FastAPI, Pydantic v2, SQLAlchemy 2, Alembic |
| Database | PostgreSQL 16 + pgvector |
| Data pipeline | PySpark (Databricks) / DuckDB + pandas (local) |
| LLM & embeddings | Ollama (mistral + nomic-embed-text) |
| Agent | LangGraph + LangChain |
| DevOps | Docker Compose, GitHub Actions, ruff, ESLint |

---

## Quick Start (Local — Docker Compose)

> **Prerequisites:** Docker Desktop ≥ 4.x, 8 GB RAM, ~6 GB free disk

```bash
# 1. Clone the repo
git clone https://github.com/anant-rawal/ubi-ec27-23-shiprisk.git
cd ubi-ec27-23-shiprisk

# 2. Configure environment
cp .env.example .env
# Edit .env — set POSTGRES_PASSWORD and SECRET_KEY at minimum

# 3. Pull Ollama models (one-time, ~4 GB download — excluded from 30-min SLA)
docker compose run --rm ollama ollama pull mistral
docker compose run --rm ollama ollama pull nomic-embed-text

# 4. Start the full stack
docker compose up --build

# 5. Generate synthetic data and run the pipeline
docker compose run --rm pipeline python run_pipeline.py

# 6. Open the app
#    Frontend:  http://localhost:5173
#    API docs:  http://localhost:8000/docs
#    Health:    http://localhost:8000/health
```

**Demo credentials:**
| Role | Username | Password |
|---|---|---|
| Analyst | analyst_user | analyst123 |
| Lead (approver) | lead_user | lead123 |

---

## Running Tests

```bash
# Backend tests (with coverage)
cd backend && pytest tests/ -v --cov=. --cov-report=term-missing

# Pipeline unit tests
cd pipelines && pytest tests/ -v

# Frontend lint + build
cd frontend && npm run lint && npm run build
```

---

## Dataset

- **Primary:** Synthetic generator (`pipelines/bronze/generator.py`)
  - 50,000 historical shipments + 2,000 in-transit shipments
  - 300 disruption events (port congestion, weather, strikes)
  - Seeded with `PIPELINE_SEED=42` for reproducibility (AC-01)
- **Optional comparison:** DataCo Smart Supply Chain (Kaggle — confirm licence before use)
- Large data files are excluded from Git via `.gitignore`; the generator script reproduces them

---

## Architecture Decisions

| ADR | Decision |
|---|---|
| [ADR-001](docs/adr/ADR-001-frontend-framework.md) | React (Vite) over Angular |
| [ADR-002](docs/adr/ADR-002-agent-framework.md) | LangGraph for the Mitigation Agent |
| [ADR-003](docs/adr/ADR-003-llm-runtime.md) | Local Ollama over hosted LLM APIs |

---

## Deliverables

| # | Deliverable | Location |
|---|---|---|
| 1 | Source Code | This repository |
| 2 | Project Presentation | `docs/UBI-EC27-23_Presentation.pptx` |
| 3 | Technical Runbook | `docs/UBI-EC27-23_Runbook.docx` |

---

## Submission

- **Deadline:** 2 January 2027
- **Reviewer access:** Repository shared with UsefulBI reviewers
- **No secrets** are committed — all credentials are in `.env` (gitignored)
