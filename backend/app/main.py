import time
import uuid
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.core.exceptions import AppException
from app.db.mongodb import MongoDBManager
from app.auth.service import auth_service
from app.policies.service import policy_service
from app.api.v1.api import api_router
from app.ai.orchestration.orchestrator import orchestrator
from app.core.rate_limit import rate_limit_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("universal_ai_analyst")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("Starting Zydrakon AI backend service...")
    settings.validate_runtime()
    await MongoDBManager.connect()
    await rate_limit_service.ensure_indexes()
    await auth_service.ensure_seed_admin()
    await auth_service.ensure_seed_tech_admin()
    await policy_service.ensure_seed_policies()
    # Mark any runs stranded by a previous restart as failed so chats never hang forever.
    try:
        stale_statuses = (
            "queued", "understanding", "retrieving_context", "planning",
            "executing", "verifying", "generating_answer",
        )
        for status in stale_statuses:
            stranded = await orchestrator.analysis_repo.find_many({"status": status}, limit=500)
            for run in stranded:
                ref = f"restart_{run.id[:8]}"
                await orchestrator.analysis_repo.update(run.id, {
                    "status": "failed",
                    "error": f"Analysis failed because the server restarted while it was running. Reference: {ref}",
                })
    except Exception:
        logger.warning("Could not sweep stranded analysis runs at startup", exc_info=True)
    logger.info("Zydrakon AI backend initialization complete.")
    try:
        yield
    finally:
        # Shutdown
        logger.info("Shutting down Zydrakon AI backend service...")
        try:
            await orchestrator.workflow.close()
        finally:
            await MongoDBManager.disconnect()

app = FastAPI(
    title="Zydrakon AI API",
    description="Internal, policy-aware AI data analyst with deterministic calculation engine",
    version="1.0.0",
    lifespan=lifespan
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS if isinstance(settings.CORS_ORIGINS, list) else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-CSRF-Token", "X-Request-ID"],
)

_metrics = {"http_requests_total": 0, "http_errors_total": 0}


@app.middleware("http")
async def request_id_and_metrics(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or f"req_{uuid.uuid4().hex[:10]}"
    started = time.perf_counter()
    _metrics["http_requests_total"] += 1
    response = await call_next(request)
    if response.status_code >= 500:
        _metrics["http_errors_total"] += 1
    duration_ms = round((time.perf_counter() - started) * 1000, 1)
    response.headers["X-Request-ID"] = request_id
    logger.info("http %s %s -> %s (%.1fms) [%s]", request.method, request.url.path, response.status_code, duration_ms, request_id)
    return response


@app.get("/metrics", include_in_schema=False)
async def metrics():
    completed = len(await orchestrator.analysis_repo.find_many({"status": "completed"}, limit=5000))
    failed = len(await orchestrator.analysis_repo.find_many({"status": "failed"}, limit=5000))
    body = "\n".join([
        "# HELP zydrakon_http_requests_total Total HTTP requests handled.",
        "# TYPE zydrakon_http_requests_total counter",
        f"zydrakon_http_requests_total {_metrics['http_requests_total']}",
        "# HELP zydrakon_http_errors_total Total HTTP 5xx responses.",
        "# TYPE zydrakon_http_errors_total counter",
        f"zydrakon_http_errors_total {_metrics['http_errors_total']}",
        "# HELP zydrakon_analysis_runs Analysis runs by terminal status.",
        "# TYPE zydrakon_analysis_runs gauge",
        f'zydrakon_analysis_runs{{status="completed"}} {completed}',
        f'zydrakon_analysis_runs{{status="failed"}} {failed}',
        "",
    ])
    return PlainTextResponse(body, media_type="text/plain; version=0.0.4")

# Standardized Error Handler
@app.exception_handler(AppException)
async def app_exception_handler(request: Request, exc: AppException):
    request_id = request.headers.get("x-request-id", f"req_{uuid.uuid4().hex[:10]}")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "request_id": request_id,
                "details": exc.details
            }
        },
        headers=exc.headers,
    )

@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = request.headers.get("x-request-id", f"req_{uuid.uuid4().hex[:10]}")
    logger.error(f"Unhandled error for request {request_id}: {str(exc)}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected server error occurred.",
                "request_id": request_id
            }
        }
    )

# Include API Router
app.include_router(api_router, prefix="/api/v1")
