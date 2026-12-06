"""Pydantic schemas for Admin Console APIs (Users, RAG & Documents, AI Costs)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from src.api.auth import AccountEmail
from src.models.user import UserRole


def _to_js_camel(field_name: str) -> str:
    parts = field_name.split("_")
    return parts[0] + "".join(p[:1].upper() + p[1:] for p in parts[1:] if p)


class AdminModel(BaseModel):
    model_config = ConfigDict(alias_generator=_to_js_camel, populate_by_name=True)


# -----------------------------------------------------------------------------
# Overview
# -----------------------------------------------------------------------------


class AdminOverviewOut(AdminModel):
    total_users: int
    active_users: int
    inactive_users: int
    users_by_role: dict[str, int]
    total_campaigns: int
    total_resumes: int
    total_screenings: int
    total_rag_templates: int
    embedded_rag_templates: int
    ai_cost_30d_usd: float
    ai_cost_all_time_usd: float
    ai_tokens_30d: int
    ai_calls_30d: int
    monthly_budget_usd: float
    budget_usage_pct: float
    allow_public_registration: bool
    billing_source: str = "local_telemetry"
    openai_admin_synced: bool = False
    tracked_api_key_name: str | None = None


# -----------------------------------------------------------------------------
# User Management
# -----------------------------------------------------------------------------


class AdminUserOut(AdminModel):
    id: str
    email: str
    full_name: str
    role: str
    department: str | None = None
    is_active: bool
    is_verified: bool
    campaigns_count: int = 0
    active_campaigns_count: int = 0
    reviews_count: int = 0
    created_at: datetime
    updated_at: datetime


class AdminUserListOut(AdminModel):
    items: list[AdminUserOut]
    total: int
    page: int
    size: int


class AdminUserCreateRequest(AdminModel):
    full_name: str = Field(..., min_length=1, max_length=150)
    email: AccountEmail = Field(...)
    password: str = Field(..., min_length=6, max_length=100)
    role: UserRole = Field(default=UserRole.RECRUITER)
    department: str | None = Field(default=None, max_length=100)
    is_active: bool = Field(default=True)


class AdminUserUpdateRequest(AdminModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    role: UserRole | None = None
    department: str | None = Field(default=None, max_length=100)
    is_active: bool | None = None


class AdminResetPasswordRequest(AdminModel):
    new_password: str = Field(..., min_length=6, max_length=100)


# -----------------------------------------------------------------------------
# RAG & Document Management
# -----------------------------------------------------------------------------


class RagTemplateSummaryOut(AdminModel):
    id: str
    slug: str
    title: str
    role_family: str
    level: str
    domain: str
    summary: str
    has_embedding: bool
    embedding_model: str | None = None
    embedding_dim: int = 0
    mandatory_skills_count: int = 0
    updated_at: datetime
    created_at: datetime


class RagTemplateDetailOut(RagTemplateSummaryOut):
    content_text: str
    structured_criteria: dict[str, Any]
    rubric_notes: str


class RagTemplateListOut(AdminModel):
    items: list[RagTemplateSummaryOut]
    total: int
    embedded_total: int
    role_families: list[str]
    levels: list[str]
    embedding_model_config: str


class RagTemplateCreateRequest(AdminModel):
    slug: str | None = Field(default=None, max_length=120)
    title: str = Field(..., min_length=2, max_length=255)
    role_family: str = Field(..., min_length=1, max_length=100)
    level: str = Field(..., min_length=1, max_length=50)
    domain: str = Field(default="general", min_length=1, max_length=120)
    summary: str = Field(..., min_length=5)
    content_text: str = Field(..., min_length=10)
    structured_criteria: dict[str, Any] = Field(default_factory=dict)
    rubric_notes: str = Field(default="")
    compute_embedding: bool = Field(default=True)


class RagTemplateUpdateRequest(AdminModel):
    title: str | None = Field(default=None, min_length=2, max_length=255)
    role_family: str | None = Field(default=None, min_length=1, max_length=100)
    level: str | None = Field(default=None, min_length=1, max_length=50)
    domain: str | None = Field(default=None, min_length=1, max_length=120)
    summary: str | None = None
    content_text: str | None = None
    structured_criteria: dict[str, Any] | None = None
    rubric_notes: str | None = None
    recompute_embedding: bool = Field(default=True)


class RagReindexRequest(AdminModel):
    seed_from_json: bool = Field(default=False)
    force_recompute: bool = Field(default=False)


class RagReindexOut(AdminModel):
    seeded: int
    reindexed: int
    total_templates: int
    embedded_templates: int


class RagSearchTestRequest(AdminModel):
    query: str = Field(..., min_length=3, max_length=4000)
    role_family: str | None = None
    level: str | None = None
    top_k: int = Field(default=5, ge=1, le=10)


class RagSearchMatchOut(AdminModel):
    slug: str
    title: str
    role_family: str
    level: str
    domain: str
    summary: str
    similarity: float
    retrieval_mode: str
    mandatory_skills: list[str]
    rubric_notes: str


class RagSearchTestOut(AdminModel):
    matches: list[RagSearchMatchOut]
    total_searched: int


# -----------------------------------------------------------------------------
# AI Cost & Token Management
# -----------------------------------------------------------------------------


class AICostDailyPointOut(AdminModel):
    date: str
    cost_usd: float
    tokens: int
    calls: int


class AICostFeatureBreakdownOut(AdminModel):
    feature: str
    label: str
    cost_usd: float
    tokens: int
    calls: int
    share_pct: float


class AICostModelBreakdownOut(AdminModel):
    model: str
    cost_usd: float
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    calls: int


class AICostCampaignOut(AdminModel):
    campaign_id: str
    campaign_title: str
    department: str | None = None
    cost_usd: float
    tokens: int
    calls: int


class ModelPricingItemOut(AdminModel):
    model: str
    input_per_1m_usd: float
    output_per_1m_usd: float


class AICostSummaryOut(AdminModel):
    days: int
    total_cost_usd: float
    total_tokens: int
    prompt_tokens: int
    completion_tokens: int
    total_calls: int
    avg_cost_per_call_usd: float
    monthly_budget_usd: float
    budget_usage_pct: float
    historical_resume_cost_usd: float
    historical_resume_tokens: int
    all_time_cost_usd: float = 0.0
    billing_source: str = "local_telemetry"
    openai_admin_configured: bool = False
    openai_admin_synced: bool = False
    openai_key_hint: str | None = None
    openai_sync_error: str | None = None
    tracked_api_key_id: str | None = None
    tracked_api_key_name: str | None = None
    current_month_cost_usd: float = 0.0
    daily_series: list[AICostDailyPointOut]
    by_feature: list[AICostFeatureBreakdownOut]
    by_model: list[AICostModelBreakdownOut]
    top_campaigns: list[AICostCampaignOut]
    pricing_table: list[ModelPricingItemOut]


class AIUsageLogItemOut(AdminModel):
    id: str
    feature: str
    feature_label: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    latency_ms: int | None = None
    status: str
    error_code: str | None = None
    campaign_id: str | None = None
    user_id: str | None = None
    reference_id: str | None = None
    created_at: datetime


class AIUsageLogListOut(AdminModel):
    items: list[AIUsageLogItemOut]
    total: int
    page: int
    size: int


class OpenAIBillingConfigRequest(AdminModel):
    admin_api_key: str | None = Field(default=None, max_length=300)
    project_id: str | None = Field(default=None, max_length=120)
    api_key_id: str | None = Field(default="auto", max_length=120)
    persist_to_env: bool = Field(default=True)


class OpenAIBillingConfigOut(AdminModel):
    configured: bool
    synced: bool
    key_hint: str | None = None
    tracked_api_key_id: str | None = None
    tracked_api_key_name: str | None = None
    total_cost_30d_usd: float = 0.0
    all_time_cost_usd: float = 0.0
    error_message: str | None = None


class OpenAIProjectKeyOut(AdminModel):
    key_id: str
    name: str
    redacted_value: str
    project_id: str
    project_name: str
    matches_app_key: bool = False
