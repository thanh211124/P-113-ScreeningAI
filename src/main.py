import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.auth import router as auth_router
from src.api.campaigns import register_campaign_error_handlers
from src.api.campaigns import router as campaigns_router
from src.api.interviews import router as interviews_router
from src.api.routes import router
from src.api.screenings import candidate_documents_router, register_screening_error_handlers
from src.api.screenings import router as screenings_router
from src.config import get_settings
from src.db.session import async_session_factory
from src.interview_config import get_interview_settings
from src.services.interview_errors import InterviewError
from src.services.interview_jobs import run_interview_worker_loop
from src.services.screening_worker_service import run_screening_worker_loop
from src.services.storage_service import get_storage_service

logger = logging.getLogger(__name__)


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
register_campaign_error_handlers(app)
register_screening_error_handlers(app)


@app.exception_handler(InterviewError)
async def interview_error_handler(request: Request, exc: InterviewError):
    return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": exc.message})


@app.middleware("http")
async def private_api_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health")
async def health():
    return {"status": "ok", "env": settings.app_env}
