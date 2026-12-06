"""Pydantic schemas cho luồng Batch CV Screening, Blind Shortlist & HITL Maker-Checker (Flow 5).

Dùng CamelModel (camelCase JSON) đồng nhất với src/api/auth.py và src/api/campaigns.py.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from src.models.screening import AIVerdict, ScreeningStage
from src.services.hitl_service import (
    FinalGateDecision,
    HITLStatus,
    OverrideDecision,
    ProposeAction,
)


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


class PillarScoresOut(CamelModel):
    skill_score: float = 0.0
    experience_score: float = 0.0
    education_score: float = 0.0
    domain_score: float = 0.0
    overall_score: float = 0.0


class RAGReferenceOut(CamelModel):
    slug: str
    title: str
    role_family: str = ""
    level: str = ""
    domain: str = ""
    similarity: float = 0.0
    retrieval_mode: str = "lexical_fallback"
    mandatory_skills: list[str] = Field(default_factory=list)
    rubric_notes: str = ""


class AgentTraceStepOut(CamelModel):
    node: str
    status: str
    detail: str = ""
    duration_ms: float = 0.0


class ScoreBreakdownOut(CamelModel):
    evaluation_engine: str = "hybrid_llm"
    orchestrator: str | None = None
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
    verified_evidence_quotes: list[str] = Field(default_factory=list)
    unverified_evidence_quotes: list[str] = Field(default_factory=list)
    pruned_evidence_count: int = 0
    xai_warnings: list[str] = Field(default_factory=list)
    rag_references: list[RAGReferenceOut] = Field(default_factory=list)
    agent_trace: list[AgentTraceStepOut] = Field(default_factory=list)
    score_overridden: bool = False
    original_ai_scores: PillarScoresOut | None = None
    batch_context: str | None = None
    batch_context_mode: Literal["prefer", "strict"] | None = None
    batch_context_status: Literal["matched", "unmatched", "unverified", "skipped"] | None = None
    batch_context_match: bool | None = None
    batch_context_note: str | None = None


class CertificateRequirementItemOut(CamelModel):
    """Đối chiếu 1 yêu cầu chứng chỉ của JD với chứng chỉ ứng viên nộp (tham khảo cho recruiter, không phải hard gate)."""

    name: str
    min_score: float | None = None
    is_mandatory: bool = True
    accept_expired: bool = False
    alternative_group: int | None = None
    status: Literal["met", "needs_review", "score_below", "mentioned_in_cv", "missing"] = "missing"
    attachment_index: int | None = None
    evidence: Literal["attachment", "link", "cv_mention", "none"] = "none"
    note: str = ""


class CertificateRequirementsOut(CamelModel):
    items: list[CertificateRequirementItemOut] = Field(default_factory=list)
    mandatory_unmet: list[str] = Field(default_factory=list)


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
    certificate_issue: bool = False
    certificate_requirements: CertificateRequirementsOut | None = None
    batch_context_applied: bool = False
    batch_context_mode: Literal["prefer", "strict"] | None = None
    batch_context_status: Literal["matched", "unmatched", "unverified", "skipped"] | None = None
    batch_context_passed: bool = True


class CandidatePIIOut(CamelModel):
    """Thông tin định danh ứng viên — tách riêng khỏi luồng chấm điểm ẩn danh."""

    full_name: str
    email: str
    phone: str | None = None
    address: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None


class CertificateCheckOut(CamelModel):
    """Kết quả kiểm tra chứng chỉ (src/services/certificate_verifier.py) — không chứa PII."""

    index: int
    status: Literal["verified", "unconfirmed", "name_mismatch", "unreadable"]
    reasons: list[str] = Field(default_factory=list)
    identifiers_matched: list[str] = Field(default_factory=list)
    holder_name_found: bool = False
    cert_type: str | None = None
    score: float | None = None
    issue_date: str | None = None
    expiry_date: str | None = None
    expiry_inferred: bool = False
    is_expired: bool = False
    credential_id_masked: str | None = None
    has_verification_link: bool = False
    verify_hint: str | None = None
    used_for_scoring: bool = True


class CertificateLinkOut(CamelModel):
    """Link chứng chỉ trong CV — KHÔNG có URL (URL chứa PII, lấy qua endpoint `certificate-links` sau Shortlist)."""

    index: int
    host: str | None = None
    platform: str | None = None
    is_known_platform: bool = False
    is_suspicious: bool = False
    imitates: str | None = None
    source: str = "text"
    context: str = ""
    cert_type: str | None = None


class CvCertificateMentionOut(CamelModel):
    """Chứng chỉ ghi trong thân CV (tự khai)."""

    index: int
    cert_type: str
    line: str = ""
    score: float | None = None
    issue_date: str | None = None
    date_precision: str | None = None
    expiry_date: str | None = None
    expiry_inferred: bool = False
    is_expired: bool = False
    has_link: bool = False
    superseded: bool = False


class CertificateLinkUrlOut(CamelModel):
    index: int
    url: str
    platform: str | None = None
    is_suspicious: bool = False


class CertificateLinkUrlsResponse(CamelModel):
    items: list[CertificateLinkUrlOut] = Field(default_factory=list)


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
    verification: CertificateCheckOut | None = None


class HITLProposalOut(CamelModel):
    action: str
    proposed_by_id: str | None = None
    proposed_by_name: str | None = None
    proposed_at: str | None = None
    reason: str | None = None


class DraftOverrideOut(CamelModel):
    status: Literal["pending", "approved", "rejected"]
    requested_by_id: str | None = None
    requested_by_name: str | None = None
    requested_at: str | None = None
    original_scores: PillarScoresOut
    proposed_scores: PillarScoresOut
    reason: str
    decided_by_id: str | None = None
    decided_by_name: str | None = None
    decided_at: str | None = None
    decision_notes: str | None = None


class HITLFinalDecisionOut(CamelModel):
    decision: str
    decided_by_id: str | None = None
    decided_by_name: str | None = None
    decided_at: str | None = None
    reason: str | None = None


class HITLReviewOut(CamelModel):
    id: str
    screening_id: str
    reviewer_id: str
    reviewer_name: str
    reviewer_role: str
    action: str
    previous_stage: str
    new_stage: str
    original_score: float
    adjusted_score: float | None = None
    feedback_reason: str
    created_at: datetime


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

    # Kết luận & HITL (US-15, US-17, US-18)
    verdict: AIVerdict
    is_shortlisted: bool
    is_rejected: bool
    has_anomalies: bool = False
    warning_flags: list[str] = Field(default_factory=list)
    attachment_count: int = 0
    hitl_status: HITLStatus = HITLStatus.PENDING_REVIEW
    hitl_version: int = 0
    has_pending_override: bool = False
    proposed_score: float | None = None
    is_score_overridden: bool = False
    proposed_by_name: str | None = None
    proposal_reason: str | None = None
    final_decided_by_name: str | None = None
    final_reason: str | None = None
    returned_feedback: str | None = None
    # Ngữ cảnh nhanh cho danh sách Pass vòng CV & chuẩn bị câu hỏi phỏng vấn (Flow 6)
    current_title: str | None = None
    total_experience_years: float = 0.0
    highest_education: str | None = None
    matched_mandatory_skills: list[str] = Field(default_factory=list)
    missing_mandatory_skills: list[str] = Field(default_factory=list)
    matched_preferred_skills: list[str] = Field(default_factory=list)
    evidence_quote_count: int = 0
    # Chỉ trả PII khi đã chốt FINAL_SHORTLISTED và tắt Blind Mode
    candidate_pii: CandidatePIIOut | None = None
    # Trạng thái bản nháp / lịch mời phỏng vấn mới nhất (Flow 5)
    email_draft_status: str | None = None
    email_draft_id: str | None = None
    interview_start_utc: datetime | None = None
    interview_tz: str | None = None
    batch_context_status: Literal["matched", "unmatched", "unverified", "skipped"] | None = None
    batch_context_mode: Literal["prefer", "strict"] | None = None
    batch_context_note: str | None = None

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
    certificate_links: list[CertificateLinkOut] = Field(default_factory=list)
    certificate_mentions: list[CvCertificateMentionOut] = Field(default_factory=list)
    certificate_reference_date: str | None = None
    parsed_cv: CVParsedSummaryOut
    reviewer_notes: str | None = None
    reviewed_by_id: str | None = None
    reviewed_at: datetime | None = None
    # Maker-Checker details (US-17 & US-18)
    proposal: HITLProposalOut | None = None
    draft_override: DraftOverrideOut | None = None
    final_decision: HITLFinalDecisionOut | None = None
    hitl_history: list[HITLReviewOut] = Field(default_factory=list)


class ScreeningListResponse(CamelModel):
    items: list[ScreeningSummary]
    total: int
    total_count: int = 0
    page: int
    size: int
    shortlisted_count: int = 0
    strong_match_count: int = 0
    potential_match_count: int = 0
    not_fit_count: int = 0
    # Extended Flow 5 KPI counters
    pending_review_count: int = 0
    proposed_shortlist_count: int = 0
    proposed_reject_count: int = 0
    awaiting_checker_count: int = 0
    pending_override_count: int = 0
    final_shortlisted_count: int = 0
    final_rejected_count: int = 0
    returned_count: int = 0
    anomaly_count: int = 0


class InterviewFocusPointOut(CamelModel):
    """Chủ đề trọng tâm để sinh câu hỏi phỏng vấn chuyên sâu theo từng ứng viên (handoff Flow 5 -> Flow 6)."""

    kind: Literal["missing_skill", "anomaly", "strength_probe"]
    topic: str
    detail: str


class PassedCVCandidateOut(CamelModel):
    """Hồ sơ ứng viên đã Pass vòng CV (FINAL_SHORTLISTED), sẵn sàng đầu vào tạo câu hỏi phỏng vấn theo từng người."""

    screening_id: str
    candidate_id: str
    resume_id: str
    rank_position: int | None = None
    masked_code: str
    candidate_pii: CandidatePIIOut
    overall_score: float
    skill_score: float
    experience_score: float
    education_score: float
    domain_score: float
    verdict: AIVerdict
    is_score_overridden: bool = False
    current_title: str | None = None
    total_experience_years: float = 0.0
    highest_education: str | None = None
    matched_mandatory_skills: list[str] = Field(default_factory=list)
    missing_mandatory_skills: list[str] = Field(default_factory=list)
    matched_preferred_skills: list[str] = Field(default_factory=list)
    warning_flags: list[str] = Field(default_factory=list)
    anomalies: list[str] = Field(default_factory=list)
    evidence_quotes: list[str] = Field(default_factory=list)
    ai_rationale: str = ""
    final_decided_by_name: str | None = None
    final_reason: str | None = None
    interview_focus_points: list[InterviewFocusPointOut] = Field(default_factory=list)


class PassedCVListResponse(CamelModel):
    job_id: str
    job_code: str
    job_title: str
    total_screened: int
    passed_count: int
    items: list[PassedCVCandidateOut]


class BatchUploadItemResult(CamelModel):
    id: str | None = None
    filename: str
    status: Literal["queued", "processing", "processed", "duplicate", "failed"]
    stage_label: str | None = None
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
    batch_id: str
    job_id: str
    status: Literal["queued", "processing", "completed", "completed_with_errors", "failed"] = "queued"
    total_files: int
    queued_count: int = 0
    processing_count: int = 0
    processed_count: int
    duplicate_count: int
    failed_count: int
    auto_shortlisted_count: int
    progress_percent: int = 0
    batch_context: str | None = None
    batch_context_mode: Literal["prefer", "strict"] = "prefer"
    results: list[BatchUploadItemResult]


class ExtractionBatchStatusResponse(CamelModel):
    """Trạng thái thời gian thực của 1 batch trích xuất CV cho Google Drive-style Progress Widget."""

    batch_id: str
    job_id: str
    campaign_title: str = ""
    status: Literal["queued", "processing", "completed", "completed_with_errors", "failed"]
    total_files: int
    queued_count: int
    processing_count: int
    processed_count: int
    duplicate_count: int
    failed_count: int
    auto_shortlisted_count: int
    progress_percent: int
    batch_context: str | None = None
    batch_context_mode: Literal["prefer", "strict"] = "prefer"
    items: list[BatchUploadItemResult]
    created_at: datetime
    updated_at: datetime


class ShortlistToggleRequest(CamelModel):
    """Nếu isShortlisted = None thì tự đảo trạng thái hiện tại (HITL toggle)."""

    is_shortlisted: bool | None = None
    reviewer_notes: str | None = Field(default=None, max_length=2000)


class ProposeReviewRequest(CamelModel):
    """UC-06: Recruiter sơ duyệt đơn lẻ (PROPOSE_SHORTLIST / PROPOSE_REJECT)."""

    action: ProposeAction
    reason: str | None = Field(default=None, max_length=2000)
    expected_version: int | None = Field(default=None, ge=0)


class BulkProposeRequest(CamelModel):
    """UC-06: Recruiter sơ duyệt hàng loạt nhiều ứng viên."""

    screening_ids: list[str] = Field(..., min_length=1, max_length=100)
    action: ProposeAction
    reason: str | None = Field(default=None, max_length=2000)


class DraftOverrideRequest(CamelModel):
    """UC-07: Recruiter đề xuất sửa điểm kèm lý do giải trình (trình HR Manager)."""

    skill_score: float = Field(..., ge=0.0, le=100.0)
    experience_score: float = Field(..., ge=0.0, le=100.0)
    education_score: float = Field(..., ge=0.0, le=100.0)
    domain_score: float = Field(..., ge=0.0, le=100.0)
    reason: str = Field(..., min_length=10, max_length=2000)
    expected_version: int | None = Field(default=None, ge=0)


class OverrideDecisionRequest(CamelModel):
    """UC-12: HR Manager duyệt hoặc bác bỏ đề xuất sửa điểm."""

    decision: OverrideDecision
    notes: str | None = Field(default=None, max_length=2000)
    expected_version: int | None = Field(default=None, ge=0)


class FinalDecisionRequest(CamelModel):
    """UC-13: HR Manager bấm chốt Final HITL Gate."""

    decision: FinalGateDecision
    reason: str | None = Field(default=None, max_length=2000)
    expected_version: int | None = Field(default=None, ge=0)


class BulkFinalDecisionRequest(CamelModel):
    """UC-13: HR Manager chốt Final HITL Gate hàng loạt."""

    screening_ids: list[str] = Field(..., min_length=1, max_length=100)
    decision: FinalGateDecision
    reason: str | None = Field(default=None, max_length=2000)


class BulkHITLItemResult(CamelModel):
    screening_id: str
    masked_code: str | None = None
    status: Literal["updated", "failed"]
    hitl_status: HITLStatus | None = None
    error_code: str | None = None
    error_message: str | None = None


class BulkHITLResponse(CamelModel):
    job_id: str
    processed_count: int
    failed_count: int
    results: list[BulkHITLItemResult]


class AutoShortlistRequest(CamelModel):
    top_n: int | None = Field(default=None, ge=1, le=500)
    min_score: float = Field(default=80.0, ge=0.0, le=100.0)


class AutoShortlistResponse(CamelModel):
    job_id: str
    shortlisted_count: int
    top_n: int | None = None
    min_score: float


class OriginalFileResponse(CamelModel):
    """Phản hồi Pre-signed URL để tải/xem trực tiếp file CV (bản che PII trước Shortlist hoặc bản gốc sau Shortlist)."""

    download_url: str
    s3_key: str
    file_name: str
    mime_type: str
    expires_in: int
    is_redacted: bool = False
    redaction_mode: Literal["redacted", "original"] = "original"


class ScreeningFilterParams(CamelModel):
    verdict: AIVerdict | None = None
    is_shortlisted: bool | None = None
    knockout_passed: bool | None = None
    min_score: float | None = Field(default=None, ge=0.0, le=100.0)
    max_score: float | None = Field(default=None, ge=0.0, le=100.0)
    hitl_status: HITLStatus | None = None
    has_anomalies: bool | None = None
    flag_type: str | None = None
    has_pending_override: bool | None = None
    q: str | None = Field(default=None, max_length=100)
    page: int = Field(default=1, ge=1)
    size: int = Field(default=20, ge=1, le=100)


def safe_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}
