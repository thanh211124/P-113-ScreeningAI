from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    app_name: str = "AI20K Agent"
    app_env: Literal["development", "production", "test"] = "development"
    app_port: int = Field(default=8000, ge=1, le=65535)
    app_host: str = "0.0.0.0"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    cors_origins: str = "http://localhost:3000"

    # LLM — cascade router: mỗi task type một model (bài học cost-management:
    # không đốt model mạnh cho việc classify). Judge PHẢI khác model generator
    # để tránh self-preference bias (bài học team 002 — eval judge riêng).
    llm_provider: Literal["openai", "anthropic", "google"] = "openai"
    openai_api_key: str = ""
    openai_base_url: str = ""  # Optional: e.g. https://openrouter.ai/api/v1

    @field_validator("openai_api_key", "openai_base_url", "openai_admin_api_key", mode="before")
    @classmethod
    def _strip_env_quotes_and_crlf(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().strip("\"'").strip()
        return value
    model_name: str = "gpt-4o"  # legacy alias cho model_generate
    model_classify: str = "gpt-4o-mini"  # cheap: classify / route / extraction
    model_generate: str = "gpt-4o"  # strong: sinh câu trả lời / câu hỏi phỏng vấn
    model_judge: str = "gpt-4o-mini"  # judge: khác model_generate mặc định
    llm_temperature: float = Field(default=0.2, ge=0.0, le=2.0)

    # Agent loop — escape hatch chống loop vô hạn (bài học team 011:
    # luôn phải có một đường tới END dù LLM cứ đòi gọi tool mãi)
    agent_max_iterations: int = Field(default=8, ge=1, le=50)

    # Database (PostgreSQL)
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/p113"

    # Auth (Email/Password + Google OAuth)
    jwt_secret: str = "eventhub-dev-only-secret-key-2026-doi-truoc-khi-deploy"
    jwt_expire_minutes: int = Field(default=150, ge=1)
    refresh_token_expire_days: int = Field(default=7, ge=1)
    refresh_cookie_name: str = "refresh_token"
    refresh_cookie_path: str = "/api/auth"
    refresh_cookie_secure: bool = False
    refresh_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    google_client_id: str = ""

    # MinIO / S3 Object Storage (BO-01 CV & Document Storage)
    s3_endpoint_url: str = "http://localhost:9000"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_bucket_resumes: str = "bo01-resumes"
    s3_region: str = "us-east-1"
    s3_use_ssl: bool = False

    # Legacy aliases (backward compatibility)
    storage_endpoint: str = "http://localhost:9000"
    storage_access_key: str = ""
    storage_secret_key: str = ""
    storage_bucket: str = "bo01-resumes"
    storage_region: str = "us-east-1"

    # Batch CV & JD Limits
    max_cv_file_size_mb: int = Field(default=10, ge=1, le=50)
    max_cv_batch_size: int = Field(default=100, ge=1, le=200)
    cv_parse_concurrency: int = Field(default=8, ge=1, le=20)
    max_jd_file_size_mb: int = Field(default=10, ge=1, le=50)
    # Dedicated Background CV Extraction Worker
    # - True: tự khởi chạy worker loop bất đồng bộ trong FastAPI lifespan (tiện cho dev / 1 container)
    # - False: chạy process worker độc lập qua `python -m src.workers.screening_worker`
    embedded_screening_worker: bool = True
    screening_worker_poll_seconds: float = Field(default=5.0, ge=0.2, le=30.0)
    # Cô lập hàng đợi worker khi nhiều môi trường (EC2 production vs máy dev đồng đội) trỏ chung Neon DB.
    # Mặc định tự tách theo `app_env` (`prod` vs `dev`); có thể đặt tên riêng (vd: `ec2_main`) nếu muốn cô lập tuyệt đối.
    worker_queue_scope: str = ""

    # JD parser (UC-02): "auto" = rule-based + AI (LLM) khi có OPENAI_API_KEY, tự lùi về
    # rule-based nếu thiếu key / lỗi mạng; "rule_based" = tắt AI (test, chạy offline).
    jd_parser_mode: Literal["auto", "rule_based"] = "auto"
    jd_llm_timeout_seconds: float = Field(default=60.0, ge=5, le=300)
    # Cắt bớt JD quá dài trước khi gửi LLM — kiểm soát chi phí token.
    jd_llm_max_chars: int = Field(default=15_000, ge=2_000, le=100_000)

    # Vector Store & Standard JD RAG
    chroma_persist_dir: str = "./data/chroma"
    rag_enabled: bool = True
    rag_embedding_model: str = "text-embedding-3-small"
    rag_embedding_dim: int = Field(default=1536, ge=64, le=3072)
    rag_top_k: int = Field(default=3, ge=1, le=10)
    screening_evidence_max_repairs: int = Field(default=1, ge=0, le=2)
    # Reliability Stage 2 (chấm CV bằng LLM): timeout mỗi lượt gọi + số lần SDK tự thử lại (429/5xx/timeout).
    # Hết lượt → screening_graph lùi về chấm deterministic (không làm hỏng hồ sơ).
    screening_llm_timeout_seconds: float = Field(default=45.0, ge=5.0, le=300.0)
    screening_llm_max_retries: int = Field(default=2, ge=0, le=5)

    # Hybrid OCR cho PDF dạng scan & ảnh CV (Tesseract cục bộ -> fallback OpenAI Vision)
    ocr_enabled: bool = True
    ocr_engine: Literal["auto", "tesseract", "vision_llm", "off"] = "auto"
    ocr_vision_fallback: bool = True
    ocr_languages: str = "vie+eng"
    ocr_dpi: int = Field(default=160, ge=120, le=300)
    ocr_max_pages: int = Field(default=8, ge=1, le=20)
    ocr_min_page_chars: int = Field(default=40, ge=10, le=200)
    ocr_concurrency: int = Field(default=3, ge=1, le=6)

    # Outbound Interview Invitation Email (SMTP / Dry-run)
    company_name: str = "ScreeningAI"
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str = "no-reply@screeningai.local"
    smtp_from_name: str = "ScreeningAI Recruitment"
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    smtp_timeout_seconds: float = Field(default=15.0, ge=2.0, le=60.0)
    email_send_rate_limit_per_minute: int = Field(default=20, ge=1, le=200)
    email_schedule_config_path: str = "config/interview_schedule.yaml"

    # Admin & Access Governance
    allow_public_registration: bool = False
    ai_monthly_budget_usd: float = Field(default=50.0, ge=0.0, le=100_000.0)
    # OpenAI Organization Admin Key (`sk-admin-...`) để đồng bộ hóa đơn thật từ /v1/organization/costs
    openai_admin_api_key: str = ""
    openai_org_project_id: str = ""
    # Bỏ trống hoặc "auto" = tự động tìm đúng key_... khớp với OPENAI_API_KEY của dự án P-113; "all" = lấy cả tài khoản
    openai_org_api_key_id: str = "auto"


@lru_cache
def get_settings() -> Settings:
    return Settings()
