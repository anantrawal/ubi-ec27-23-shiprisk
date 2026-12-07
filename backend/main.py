"""ShipRisk – FastAPI application entrypoint."""

import uuid
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from core.config import settings
from db.session import engine
from models.orm import Base
from routers import auth, shipments, lanes, mitigations, chat

# Structured JSON logging
logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s","level":"%(levelname)s","msg":"%(message)s"}',
)
logger = logging.getLogger("shiprisk")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("ShipRisk backend starting")
    # Create tables if they don't exist (init.sql handles production)
    Base.metadata.create_all(bind=engine)
    yield
    logger.info("ShipRisk backend shutting down")


app = FastAPI(
    title="ShipRisk API",
    description="Shipment Delay Risk Intelligence – UBI-EC27-23",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS — allow frontend origin
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Request ID middleware for log correlation
@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4())[:8])
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


# Global exception handler — consistent error schema
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", None)
    logger.error(f"Unhandled exception request_id={request_id}: {exc}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"error": "Internal server error", "request_id": request_id},
    )


# Routers
app.include_router(auth.router)
app.include_router(shipments.router)
app.include_router(lanes.router)
app.include_router(mitigations.router)
app.include_router(chat.router)


@app.get("/health", tags=["health"])
def health():
    """GET /health — liveness check (AC-07)."""
    try:
        from db.session import engine
        with engine.connect() as conn:
            conn.execute(__import__("sqlalchemy").text("SELECT 1"))
        db_status = "ok"
    except Exception:
        db_status = "error"
    return {"status": "ok", "database": db_status, "version": "1.0.0"}
