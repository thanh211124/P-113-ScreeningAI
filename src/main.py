import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from src.api.admin import router as admin_router
from src.api.auth import router as auth_router
from src.api.campaigns import register_campaign_error_handlers
from src.api.campaigns import router as campaigns_router
from src.api.interview_emails import router as interview_emails_router
from src.api.interviews import router as interviews_router
from src.api.routes import router
from src.api.screenings import candidate_documents_router, register_screening_error_handlers
from src.api.screenings import router as screenings_router
from src.config import get_settings
from src.db.session import async_read_session_factory
from src.db.session import async_session_factory as _default_session_factory
from src.interview_config import get_interview_settings
from src.services.interview_errors import InterviewError
from src.services.interview_jobs import run_interview_worker_loop
from src.services.screening_worker_service import run_screening_worker_loop
from src.services.storage_service import get_storage_service

logger = logging.getLogger(__name__)
async_session_factory = _default_session_factory


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    print(f"Starting {settings.app_name} in {settings.app_env} mode")
    if settings.s3_endpoint_url and (settings.s3_access_key or settings.storage_access_key):
        try:
            await get_storage_service().ensure_bucket_exists()
        except Exception as exc:  # noqa: BLE001 — không chặn khởi động dev server nếu MinIO chưa bật
            logger.warning("Object Storage bucket check skipped on startup: %s", exc)

    worker_stop = asyncio.Event()
    worker_tasks: list[asyncio.Task[None]] = []
    if settings.embedded_screening_worker and settings.app_env != "test":
        worker_tasks.append(
            asyncio.create_task(
                run_screening_worker_loop(async_session_factory, stop_event=worker_stop),
                name="cv-extraction-worker",
            )
        )
    interview_settings = get_interview_settings()
    if interview_settings.enabled and interview_settings.embedded_worker and settings.app_env != "test":
        worker_tasks.append(
            asyncio.create_task(
                run_interview_worker_loop(async_session_factory, stop_event=worker_stop),
                name="interview-plan-worker",
            )
        )
    try:
        yield
    finally:
        if worker_tasks:
            worker_stop.set()
            for task in worker_tasks:
                task.cancel()
            await asyncio.gather(*worker_tasks, return_exceptions=True)
        print("Shutting down...")


app = FastAPI(
    title="AI20K Agent",
    description="AI Agent built with LangGraph",
    version="1.0.0",
    lifespan=lifespan,
)

settings = get_settings()
app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins.split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

app.include_router(auth_router, prefix="/api/auth")
app.include_router(auth_router, prefix="/api/v1/auth")
app.include_router(router, prefix="/api/v1")
# UC-02: frontend gọi qua baseURL "/api" (giống auth) nên mount cả 2 prefix.
app.include_router(campaigns_router, prefix="/api")
app.include_router(campaigns_router, prefix="/api/v1")
app.include_router(screenings_router, prefix="/api")
app.include_router(screenings_router, prefix="/api/v1")
app.include_router(candidate_documents_router, prefix="/api")
app.include_router(candidate_documents_router, prefix="/api/v1")
app.include_router(interviews_router, prefix="/api")
app.include_router(interviews_router, prefix="/api/v1")
app.include_router(interview_emails_router, prefix="/api")
app.include_router(interview_emails_router, prefix="/api/v1")
app.include_router(admin_router, prefix="/api")
app.include_router(admin_router, prefix="/api/v1")
register_campaign_error_handlers(app)
register_screening_error_handlers(app)


def _get_request_id(request: Request) -> str:
    rid = getattr(request.state, "request_id", None)
    if isinstance(rid, str) and rid:
        return rid
    rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    request.state.request_id = rid
    return rid


@app.exception_handler(InterviewError)
async def interview_error_handler(request: Request, exc: InterviewError):
    payload: dict[str, object] = {
        "code": exc.code,
        "message": exc.message,
        "request_id": _get_request_id(request),
    }
    if exc.field:
        payload["field"] = exc.field
    return JSONResponse(status_code=exc.status_code, content=payload)


@app.exception_handler(RequestValidationError)
async def request_validation_error_handler(request: Request, exc: RequestValidationError):
    fields: dict[str, str] = {}
    first_field: str | None = None
    messages: list[str] = []
    for err in exc.errors():
        loc = [str(part) for part in err.get("loc", ()) if part not in ("body", "query", "path")]
        raw_msg = str(err.get("msg") or "Dữ liệu không hợp lệ.")
        if raw_msg.startswith("Value error, "):
            raw_msg = raw_msg[len("Value error, ") :]
        field_name = loc[-1] if loc else ("endUtc" if "kết thúc" in raw_msg.lower() else "payload")
        if first_field is None:
            first_field = field_name
        fields[field_name] = raw_msg
        messages.append(raw_msg)
    request_id = _get_request_id(request)
    payload: dict[str, object] = {
        "code": "VALIDATION_ERROR",
        "message": messages[0] if len(messages) == 1 else "; ".join(dict.fromkeys(messages)),
        "fields": fields,
        "request_id": request_id,
    }
    if first_field:
        payload["field"] = first_field
    return JSONResponse(status_code=422, content=payload, headers={"X-Request-ID": request_id})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = _get_request_id(request)
    logger.exception("Unhandled error [%s] %s %s", request_id, request.method, request.url.path)
    err_text = str(exc)
    if "UndefinedTableError" in err_text or "does not exist" in err_text:
        return JSONResponse(
            status_code=503,
            content={
                "code": "DB_SCHEMA_NOT_READY",
                "message": "Cơ sở dữ liệu chưa được cập nhật bảng dữ liệu mới (migration chưa chạy).",
                "request_id": request_id,
            },
            headers={"X-Request-ID": request_id},
        )
    return JSONResponse(
        status_code=500,
        content={
            "code": "INTERNAL_SERVER_ERROR",
            "message": "Hệ thống gặp sự cố khi xử lý yêu cầu.",
            "request_id": request_id,
        },
        headers={"X-Request-ID": request_id},
    )


@app.middleware("http")
async def private_api_responses(request: Request, call_next):
    request_id = _get_request_id(request)
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health")
async def health():
    """Liveness: process còn sống (không chạm DB) — dùng cho restart policy của container."""
    return {"status": "ok", "env": settings.app_env}


@app.get("/health/ready")
async def health_ready():
    """Readiness: DB trả lời trong 3 s → 200; ngược lại 503 để load balancer / uptime monitor tách instance.

    LLM và object storage chỉ báo trạng thái cấu hình (không gọi mạng): thiếu LLM hệ thống vẫn chạy được nhờ
    fallback rule-based / deterministic, nên không làm instance "not ready".
    """
    from sqlalchemy import text

    from src.services.llm import has_llm_credentials

    checks: dict[str, object] = {}
    db_ok = False
    started = asyncio.get_running_loop().time()
    # Tôn trọng monkeypatch async_session_factory trong test; runtime dùng AUTOCOMMIT giảm RTT tới Neon.
    session_factory = (
        async_read_session_factory
        if async_session_factory is _default_session_factory
        else async_session_factory
    )
    try:
        async with session_factory() as session:
            await asyncio.wait_for(session.execute(text("SELECT 1")), timeout=3.0)
        db_ok = True
        checks["database"] = {"status": "ok"}
    except Exception as exc:  # noqa: BLE001 — readiness chỉ báo trạng thái, không raise
        checks["database"] = {"status": "error", "error": type(exc).__name__}
    checks["database"]["latency_ms"] = int((asyncio.get_running_loop().time() - started) * 1000)  # type: ignore[index]
    checks["llm"] = {"status": "configured" if has_llm_credentials() else "fallback_only"}
    checks["object_storage"] = {
        "status": "configured" if (settings.s3_access_key or settings.storage_access_key) else "not_configured"
    }
    body = {"status": "ready" if db_ok else "not_ready", "env": settings.app_env, "checks": checks}
    return JSONResponse(status_code=200 if db_ok else 503, content=body)
