from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.auth import router as auth_router
from src.api.campaigns import register_campaign_error_handlers
from src.api.campaigns import router as campaigns_router
from src.api.routes import router
from src.config import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    print(f"Starting {settings.app_name} in {settings.app_env} mode")
    yield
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
)

app.include_router(auth_router, prefix="/api/auth")
app.include_router(auth_router, prefix="/api/v1/auth")
app.include_router(router, prefix="/api/v1")
# UC-02: frontend gọi qua baseURL "/api" (giống auth) nên mount cả 2 prefix.
app.include_router(campaigns_router, prefix="/api")
app.include_router(campaigns_router, prefix="/api/v1")
register_campaign_error_handlers(app)


@app.get("/health")
async def health():
    return {"status": "ok", "env": settings.app_env}
