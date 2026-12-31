"""ShipRisk – FastAPI application entrypoint."""

import logging
import time
import uuid
from contextlib import asynccontextmanager
from http import HTTPStatus

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from db.session import engine
from models.orm import Base
from models.schemas import HealthResponse
from routers import auth, chat, lanes, mitigations, quality, shipments

# Structured JSON logging
logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s","level":"%(levelname)s","msg":"%(message)s"}',
)
logger = logging.getLogger("shiprisk")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("ShipRisk backend starting — creating tables if needed")
    # Always create tables from ORM models (idempotent)
    # This runs before seed.py so tables exist when seed tries to insert
    Base.metadata.create_all(bind=engine)
    logger.info("Tables ready")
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


# Request ID + access log (one JSON line per request, with response time - AC-06)
@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4())[:8])
    request.state.request_id = request_id
    started = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - started) * 1000
    response.headers["X-Request-ID"] = request_id
    if request.url.path != "/health":
        logger.info(
            "request_id=%s method=%s path=%s status=%s duration_ms=%.1f",
            request_id, request.method, request.url.path, response.status_code, duration_ms,
        )
    return response


# One error schema for every failure: {"error", "detail", "request_id"}
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": HTTPStatus(exc.status_code).phrase,
            "detail": exc.detail,
            "request_id": getattr(request.state, "request_id", None),
        },
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    problems = [f"{'.'.join(str(p) for p in e['loc'][1:]) or e['loc'][0]}: {e['msg']}" for e in exc.errors()]
    return JSONResponse(
        status_code=422,
        content={
            "error": "Validation Error",
            "detail": "; ".join(problems),
            "request_id": getattr(request.state, "request_id", None),
        },
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", None)
    logger.error(f"Unhandled exception request_id={request_id}: {exc}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"error": "Internal Server Error", "detail": "Unexpected error", "request_id": request_id},
    )


# Routers
app.include_router(auth.router)
app.include_router(shipments.router)
app.include_router(lanes.router)
app.include_router(mitigations.router)
app.include_router(chat.router)
app.include_router(quality.router)


@app.get("/health", tags=["health"], response_model=HealthResponse)
def health():
    """GET /health — liveness check (AC-07)."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:
        db_status = "error"
    return {"status": "ok", "database": db_status, "version": "1.0.0"}
