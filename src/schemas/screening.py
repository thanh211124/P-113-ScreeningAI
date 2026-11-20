"""Pydantic schemas cho luồng Batch CV Screening & Shortlisting.

Dùng CamelModel (camelCase JSON) đồng nhất với src/api/auth.py và src/api/campaigns.py.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from src.models.screening import AIVerdict, ScreeningStage


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class WorkIntervalOut(CamelModel):
    start_year: int
    start_month: int
    end_year: int
    end_month: int
    is_current: bool = False
    raw_label: str = ""


class CVParsedSummaryOut(CamelModel):
    current_title: str | None = None
    total_experience_years: float = 0.0
    highest_education: str | None = None
    skills: list[str] = Field(default_factory=list)
    expected_salary: float | None = None
    salary_currency: str = "VND"
    date_overlap_detected: bool = False
    date_overlap_months: int = 0
    employment_gap_detected: bool = False
    max_employment_gap_years: float = 0.0
    work_timeline: list[WorkIntervalOut] = Field(default_factory=list)


class ScoreBreakdownOut(CamelModel):
    evaluation_engine: str = "hybrid_llm"
    skill_score: float = 0.0
    experience_score: float = 0.0
    education_score: float = 0.0
    domain_score: float = 0.0
    overall_score: float = 0.0
    deterministic_score: float = 0.0
    semantic_score: float = 0.0
    scoring_mode: str = "experienced"
    weights_used: dict[str, float] = Field(default_factory=dict)
    matched_mandatory_skills: list[str] = Field(default_factory=list)
    missing_mandatory_skills: list[str] = Field(default_factory=list)
    matched_preferred_skills: list[str] = Field(default_factory=list)
    evidence_quotes: list[str] = Field(default_factory=list)


class ScreeningFlagsOut(CamelModel):
    knockout_passed: bool = True
    knockout_reasons: list[str] = Field(default_factory=list)
    date_overlap_detected: bool = False
    date_overlap_months: int = 0
    employment_gap_detected: bool = False
    max_employment_gap_years: float = 0.0
    salary_expectation_exceeded: bool = False
    missing_mandatory_skills: list[str] = Field(default_factory=list)
    anomalies: list[str] = Field(default_factory=list)


class CandidatePIIOut(CamelModel):
    """Thông tin định danh ứng viên — tách riêng khỏi luồng chấm điểm ẩn danh."""

    full_name: str
    email: str
    phone: str | None = None
    address: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None


class ResumeAttachmentOut(CamelModel):
    """Metadata chứng chỉ / bằng cấp đính kèm trong bảng `resume_attachments`."""

    id: str | None = None
    file_name: str
    s3_key: str
    file_size: int
    mime_type: str = "application/pdf"
    file_hash: str | None = None
    match_method: str = "folder"
    match_confidence: float = 1.0


class ScreeningSummary(CamelModel):
    id: str
    job_id: str
    candidate_id: str
    resume_id: str
    masked_code: str
    original_filename: str
    stage: ScreeningStage
    rank_position: int | None = None

    # Vòng 1: Hard Gate
    knockout_passed: bool
    knockout_reasons: list[str] = Field(default_factory=list)

    # Vòng 2: 4 cột điểm & điểm tổng (0-100)
    skill_score: float
    experience_score: float
    education_score: float
    domain_score: float
    overall_score: float

    # Kết luận & HITL
    verdict: AIVerdict
    is_shortlisted: bool
    is_rejected: bool
    has_anomalies: bool = False
    attachment_count: int = 0

    created_at: datetime
    updated_at: datetime


class ScreeningDetail(ScreeningSummary):
    deterministic_score: float
    semantic_score: float
    confidence_score: float
    ai_rationale: str
    score_breakdown: ScoreBreakdownOut
    flags: ScreeningFlagsOut
    anonymized_text: str
    s3_key: str | None = None
    attachments: list[ResumeAttachmentOut] = Field(default_factory=list)
    parsed_cv: CVParsedSummaryOut
    reviewer_notes: str | None = None
    reviewed_by_id: str | None = None
    reviewed_at: datetime | None = None
    # Chỉ trả PII khi đã vào shortlist (unbiased screening)
    candidate_pii: CandidatePIIOut | None = None


class ScreeningListResponse(CamelModel):
    items: list[ScreeningSummary]
    total: int
    page: int
    size: int
    shortlisted_count: int = 0
    strong_match_count: int = 0
    potential_match_count: int = 0
    not_fit_count: int = 0


class BatchUploadItemResult(CamelModel):
    filename: str
    status: Literal["processed", "duplicate", "failed"]
    screening_id: str | None = None
    masked_code: str | None = None
    overall_score: float | None = None
    verdict: AIVerdict | None = None
    knockout_passed: bool | None = None
    is_shortlisted: bool | None = None
    attachment_count: int = 0
    error_code: str | None = None
    error_message: str | None = None


class BatchUploadResponse(CamelModel):
    job_id: str
    total_files: int
    processed_count: int
    duplicate_count: int
    failed_count: int
    auto_shortlisted_count: int
    results: list[BatchUploadItemResult]


class ShortlistToggleRequest(CamelModel):
    """Nếu isShortlisted = None thì tự đảo trạng thái hiện tại (HITL toggle)."""

    is_shortlisted: bool | None = None
    reviewer_notes: str | None = Field(default=None, max_length=2000)


class AutoShortlistRequest(CamelModel):
    top_n: int | None = Field(default=None, ge=1, le=500)
    min_score: float = Field(default=80.0, ge=0.0, le=100.0)


class AutoShortlistResponse(CamelModel):
    job_id: str
    shortlisted_count: int
    top_n: int | None = None
    min_score: float


class OriginalFileResponse(CamelModel):
    """Phản hồi Pre-signed URL để tải/xem trực tiếp file CV gốc từ MinIO/S3."""

    download_url: str
    s3_key: str
    file_name: str
    mime_type: str
    expires_in: int


class ScreeningFilterParams(CamelModel):
    verdict: AIVerdict | None = None
    is_shortlisted: bool | None = None
    knockout_passed: bool | None = None
    q: str | None = Field(default=None, max_length=100)
    page: int = Field(default=1, ge=1)
    size: int = Field(default=20, ge=1, le=100)


def safe_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}
