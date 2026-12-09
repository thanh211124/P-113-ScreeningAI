"""Batch CV Screening, Blind Shortlist & HITL Maker-Checker API (Flow 5: US-15..US-18).

Mount dưới /api/campaigns và /api/v1/campaigns:
- POST   /campaigns/{target_id}/resumes/batch                               upload mảng CV (PDF/DOCX/TXT) hoặc .zip lên MinIO/S3
- GET    /campaigns/{target_id}/screenings                                  bảng xếp hạng Blind Mode (lọc điểm/trạng thái/cờ/sắp xếp/phân trang)
- GET    /campaigns/{target_id}/screenings/export                           xuất bảng xếp hạng CSV / Excel (.xlsx) theo bộ lọc & Blind Mode
- POST   /campaigns/{target_id}/screenings/bulk-propose                     UC-06: Recruiter sơ duyệt hàng loạt (PROPOSE_SHORTLIST / PROPOSE_REJECT)
- POST   /campaigns/{target_id}/screenings/bulk-final-decision              UC-13: HR Manager chốt Final HITL Gate hàng loạt
- POST   /campaigns/{target_id}/screenings/auto-shortlist                   xếp hạng & lọc tự động top ứng viên
- GET    /campaigns/{target_id}/screenings/{screening_id}                   chi tiết Side-by-Side XAI, bảng điểm, trích dẫn & lịch sử HITL
- GET    /campaigns/{target_id}/screenings/{screening_id}/original-file     Pre-signed URL tải/xem file CV gốc (PDF/Ảnh/DOCX) từ MinIO/S3
- GET    /campaigns/{target_id}/screenings/{screening_id}/hitl-history      lịch sử Audit / HITL Maker-Checker
- POST   /campaigns/{target_id}/screenings/{screening_id}/propose           UC-06: Recruiter sơ duyệt đơn lẻ
- POST   /campaigns/{target_id}/screenings/{screening_id}/override-draft    UC-07: Recruiter gửi yêu cầu Draft Override điểm kèm giải trình
- POST   /campaigns/{target_id}/screenings/{screening_id}/override-decision UC-12: HR Manager duyệt/bác bỏ đề xuất sửa điểm
- POST   /campaigns/{target_id}/screenings/{screening_id}/final-decision    UC-13: HR Manager chốt Final HITL Gate (FINAL_SHORTLISTED/FINAL_REJECTED/RETURN_TO_PENDING)
- POST   /campaigns/{target_id}/screenings/{screening_id}/shortlist         tương thích ngược HITL toggle is_shortlisted
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal, TypeAlias

from fastapi import APIRouter, Body, Depends, FastAPI, File, Form, Query, Request, UploadFile, status
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer, joinedload

from src.api.campaigns import CampaignError, CampaignUser, _can_see_all, _ensure_editable, _get_campaign
from src.config import get_settings
from src.db.session import get_db, get_read_db
from src.models.candidate import Resume
from src.models.extraction_job import CVExtractionBatch, CVExtractionItem
from src.models.hitl import HITLReview
from src.models.screening import AIVerdict, Screening
from src.models.user import User
from src.schemas.screening import (
    AutoShortlistRequest,
    AutoShortlistResponse,
    BatchUploadItemResult,
    BatchUploadResponse,
    BulkFinalDecisionRequest,
    BulkHITLItemResult,
    BulkHITLResponse,
    BulkProposeRequest,
    CandidatePIIOut,
    CertificateCheckOut,
    CertificateLinkOut,
    CertificateLinkUrlOut,
    CertificateLinkUrlsResponse,
    CertificateRequirementsOut,
    CvCertificateMentionOut,
    CVParsedSummaryOut,
    DraftOverrideOut,
    DraftOverrideRequest,
    ExtractionBatchStatusResponse,
    FinalDecisionRequest,
    HITLFinalDecisionOut,
    HITLProposalOut,
    HITLReviewOut,
    InterviewFocusPointOut,
    OriginalFileResponse,
    OverrideDecisionRequest,
    PassedCVCandidateOut,
    PassedCVListResponse,
    PillarScoresOut,
    ProposeReviewRequest,
    ResumeAttachmentOut,
    ScoreBreakdownOut,
    ScreeningDetail,
    ScreeningFlagsOut,
    ScreeningListResponse,
    ScreeningSummary,
    ShortlistToggleRequest,
    WorkIntervalOut,
    safe_dict,
)
from src.services.batch_context_service import BatchContextValidationError, validate_batch_context
from src.services.certificate_verifier import collect_certificate_links
from src.services.cv_parser import (
    MAX_BATCH_ZIP_FILES,
    MAX_SINGLE_CV_BYTES,
    CandidateFileBundle,
    CandidatePII,
    CVParseError,
    MatchedAttachment,
    clean_anonymized_display_text,
    compute_file_hash,
    group_flat_files_into_bundles,
    unpack_cv_zip_bundles,
)
from src.services.export_service import build_export_rows, render_csv_bytes, render_xlsx_bytes
from src.services.hitl_service import (
    FinalGateDecision,
    HITLError,
    HITLStatus,
    ProposeAction,
    apply_draft_override,
    apply_final_gate_decision,
    apply_override_decision,
    apply_propose_review,
    can_reveal_pii,
    compute_warning_flags,
    derive_hitl_status,
    fetch_hitl_history,
    get_draft_override,
    get_hitl_version,
    has_pending_override,
    is_checker,
    is_score_overridden,
    mask_filename,
    record_pii_access_audit,
    withdraw_draft_override,
)
from src.services.pdf_redactor import (
    extract_redacted_s3_key,
    get_redaction_semaphore,
    redact_pdf_pii,
    render_anonymized_text_to_pdf,
)
from src.services.pii_vault import (
    access_contact,
    batch_access_contacts,
    batch_contacts_for_candidates,
    contact_for_candidate,
    private_raw_text,
    resolve_private_storage_key,
    vault_mode,
)
from src.services.screening_service import STRONG_MATCH_THRESHOLD, verify_evidence_quotes
from src.services.screening_worker_service import (
    is_processing_status,
    is_queued_status,
    resolve_queue_statuses,
    wake_screening_worker,
)
from src.services.shortlist_service import rerank_campaign_screenings
from src.services.storage_service import (
    StorageError,
    StorageService,
    build_redacted_s3_key,
    cache_staged_file_bytes,
    get_storage_service,
)

router = APIRouter(prefix="/campaigns", tags=["Batch CV Screening & Shortlist"])
candidate_documents_router = APIRouter(tags=["Candidate Document Preview"])
DB: TypeAlias = Annotated[AsyncSession, Depends(get_db)]
ReadDB: TypeAlias = Annotated[AsyncSession, Depends(get_read_db)]
Storage: TypeAlias = Annotated[StorageService, Depends(get_storage_service)]

_SCREENING_CACHE_TTL_SECONDS = 20.0
_SCREENING_LIST_CACHE: dict[tuple[Any, ...], tuple[float, str, ScreeningListResponse]] = {}


def invalidate_screening_cache(job_id: uuid.UUID | str | None = None) -> None:
    """Xoá cache bảng sàng lọc khi có upload CV, duyệt HITL hoặc chấm điểm xong."""
    if job_id is None:
        _SCREENING_LIST_CACHE.clear()
        return
    target = str(job_id)
    for k in [key for key in _SCREENING_LIST_CACHE if key[0] == target]:
        _SCREENING_LIST_CACHE.pop(k, None)

MAX_BATCH_FILES = MAX_BATCH_ZIP_FILES


# -----------------------------------------------------------------------------
# Exception handlers
# -----------------------------------------------------------------------------


async def _cv_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, CVParseError)
    status_code = 422
    if exc.code in ("CV_FILE_TOO_LARGE", "TOO_MANY_FILES_IN_ZIP"):
        status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    elif exc.code == "UNSUPPORTED_CV_FORMAT":
        status_code = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
    return JSONResponse(status_code=status_code, content={"code": exc.code, "message": exc.message})


async def _storage_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StorageError)
    status_code = status.HTTP_404_NOT_FOUND if exc.code == "STORAGE_KEY_MISSING" else status.HTTP_502_BAD_GATEWAY
    return JSONResponse(status_code=status_code, content={"code": exc.code, "message": exc.message})


async def _hitl_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HITLError)
    return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": exc.message})


def register_screening_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(CVParseError, _cv_error_handler)
    app.add_exception_handler(StorageError, _storage_error_handler)
    app.add_exception_handler(HITLError, _hitl_error_handler)


# -----------------------------------------------------------------------------
# Serialization Helpers
# -----------------------------------------------------------------------------


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, ua


def _guess_mime(filename: str) -> str:
    lower = filename.lower()
    if lower.endswith(".pdf"):
        return "application/pdf"
    if lower.endswith(".docx"):
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if lower.endswith(".png"):
        return "image/png"
    if lower.endswith((".jpg", ".jpeg")):
        return "image/jpeg"
    if lower.endswith(".webp"):
        return "image/webp"
    if lower.endswith(".gif"):
        return "image/gif"
    return "text/plain"


def _to_pillar_scores(raw: Any) -> PillarScoresOut | None:
    if not isinstance(raw, dict):
        return None
    return PillarScoresOut(
        skill_score=float(raw.get("skill_score", 0.0)),
        experience_score=float(raw.get("experience_score", 0.0)),
        education_score=float(raw.get("education_score", 0.0)),
        domain_score=float(raw.get("domain_score", 0.0)),
        overall_score=float(raw.get("overall_score", 0.0)),
    )


def _to_certificate_check(raw: Any) -> CertificateCheckOut | None:
    """Dữ liệu JSONB cũ/hỏng không được làm hỏng cả trang chi tiết → trả None."""
    if not isinstance(raw, dict):
        return None
    try:
        return CertificateCheckOut.model_validate(raw)
    except ValueError:
        return None


def _validated_list(model: Any, raw: Any) -> list[Any]:
    out: list[Any] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            out.append(model.model_validate(item))
        except ValueError:
            continue
    return out


def _to_certificate_requirements(raw: Any) -> CertificateRequirementsOut | None:
    if not isinstance(raw, dict):
        return None
    try:
        return CertificateRequirementsOut.model_validate(raw)
    except ValueError:
        return None


def _to_draft_override(raw: dict[str, Any] | None) -> DraftOverrideOut | None:
    if not raw:
        return None
    orig = _to_pillar_scores(raw.get("original_scores"))
    prop = _to_pillar_scores(raw.get("proposed_scores"))
    if not orig or not prop:
        return None
    status_val = raw.get("status")
    if status_val not in ("pending", "approved", "rejected"):
        return None
    return DraftOverrideOut(
        status=status_val,
        requested_by_id=raw.get("requested_by_id"),
        requested_by_name=raw.get("requested_by_name"),
        requested_at=raw.get("requested_at"),
        original_scores=orig,
        proposed_scores=prop,
        reason=str(raw.get("reason") or ""),
        decided_by_id=raw.get("decided_by_id"),
        decided_by_name=raw.get("decided_by_name"),
        decided_at=raw.get("decided_at"),
        decision_notes=raw.get("decision_notes"),
    )


def _to_review_out(r: HITLReview) -> HITLReviewOut:
    return HITLReviewOut(
        id=str(r.id),
        screening_id=str(r.screening_id),
        reviewer_id=str(r.reviewer_id),
        reviewer_name=r.reviewer.full_name if r.reviewer else "Hệ thống",
        reviewer_role=r.reviewer_role,
        action=r.action.value if hasattr(r.action, "value") else str(r.action),
        previous_stage=r.previous_stage,
        new_stage=r.new_stage,
        original_score=float(r.original_score),
        adjusted_score=float(r.adjusted_score) if r.adjusted_score is not None else None,
        feedback_reason=r.feedback_reason,
        created_at=r.created_at,
    )


def _build_interview_focus_points(s: Screening) -> list[InterviewFocusPointOut]:
    """Tổng hợp các điểm trọng tâm xác định từ CV & XAI làm đầu vào tạo câu hỏi phỏng vấn theo từng người (Flow 6)."""
    bd = safe_dict(s.score_breakdown)
    fl = safe_dict(s.flags)
    points: list[InterviewFocusPointOut] = []

    for skill in bd.get("missing_mandatory_skills") or []:
        points.append(
            InterviewFocusPointOut(
                kind="missing_skill",
                topic=str(skill),
                detail="Kỹ năng bắt buộc trên JD chưa có bằng chứng rõ trên CV — cần hỏi kiểm chứng kinh nghiệm thực tế hoặc khả năng tiếp cận nhanh.",
            )
        )

    for anomaly in fl.get("anomalies") or []:
        points.append(
            InterviewFocusPointOut(
                kind="anomaly",
                topic="Xác minh hồ sơ / Timeline",
                detail=str(anomaly),
            )
        )
    if bool(fl.get("date_overlap_detected")) and not (fl.get("anomalies") or []):
        months = int(fl.get("date_overlap_months") or 0)
        points.append(
            InterviewFocusPointOut(
                kind="anomaly",
                topic="Trùng thời gian công tác",
                detail=f"Phát hiện chồng lấn {months} tháng giữa các mốc làm việc — cần làm rõ hình thức làm việc (full-time/freelance).",
            )
        )
    if bool(fl.get("employment_gap_detected")) and not (fl.get("anomalies") or []):
        gap_years = float(fl.get("max_employment_gap_years") or 0.0)
        points.append(
            InterviewFocusPointOut(
                kind="anomaly",
                topic="Khoảng trống việc làm",
                detail=f"Có khoảng trống công tác {gap_years:g} năm — cần hỏi thêm về hoạt động chuyên môn trong giai đoạn này.",
            )
        )
    if bool(fl.get("salary_expectation_exceeded")):
        points.append(
            InterviewFocusPointOut(
                kind="anomaly",
                topic="Kỳ vọng lương vượt ngân sách",
                detail="Mức lương kỳ vọng vượt trần JD — cần trao đổi lại tổng thu nhập và phạm vi ngân sách vị trí.",
            )
        )

    for skill in (bd.get("matched_mandatory_skills") or [])[:4]:
        points.append(
            InterviewFocusPointOut(
                kind="strength_probe",
                topic=str(skill),
                detail="Kỹ năng cốt lõi ứng viên đạt — đặt câu hỏi chuyên sâu về kiến trúc, trade-off và tình huống xử lý thực tế.",
            )
        )
    return points


def _to_summary(
    s: Screening,
    *,
    blind_mode: bool = False,
    contact: dict | None = None,
    email_summary: tuple[str, str, datetime | None, str | None] | None = None,
) -> ScreeningSummary:
    flags = safe_dict(s.flags)
    bd = safe_dict(s.score_breakdown)
    pd = safe_dict(getattr(s.resume, "parsed_data", None) if s.resume else None)
    anomalies = flags.get("anomalies") or []
    warning_flags = compute_warning_flags(s)
    ov = get_draft_override(s)
    pending_ov = has_pending_override(s)
    proposed_score: float | None = None
    if pending_ov and ov:
        raw_p = (ov.get("proposed_scores") or {}).get("overall_score")
        if raw_p is not None:
            proposed_score = float(raw_p)

    proposal_raw = flags.get("proposal") if isinstance(flags.get("proposal"), dict) else None
    final_raw = flags.get("final_decision") if isinstance(flags.get("final_decision"), dict) else None
    hitl_status = derive_hitl_status(s)
    masked_code = s.candidate.masked_code if s.candidate else "UNKNOWN"
    raw_filename = s.resume.original_filename if s.resume else ""
    safe_filename = mask_filename(masked_code, raw_filename) if blind_mode else raw_filename

    returned_feedback: str | None = None
    if hitl_status == HITLStatus.RETURNED_TO_PENDING and final_raw:
        returned_feedback = final_raw.get("reason")

    summary_pii: CandidatePIIOut | None = None
    if not blind_mode and hitl_status == HITLStatus.FINAL_SHORTLISTED and s.candidate is not None:
        summary_pii = CandidatePIIOut(**contact) if contact is not None else (None if vault_mode() else CandidatePIIOut(
            full_name=s.candidate.full_name,
            email=s.candidate.email,
            phone=getattr(s.candidate, "phone", None),
            address=getattr(s.candidate, "address", None),
            linkedin_url=getattr(s.candidate, "linkedin_url", None),
            github_url=getattr(s.candidate, "github_url", None),
        ))

    current_title = pd.get("current_title") or (getattr(s.candidate, "current_title", None) if s.candidate else None)
    exp_years = float(
        pd.get(
            "total_experience_years",
            getattr(s.candidate, "total_experience_years", 0.0) if s.candidate else 0.0,
        )
        or 0.0
    )
    highest_edu = pd.get("highest_education") or (
        getattr(s.candidate, "highest_education", None) if s.candidate else None
    )

    return ScreeningSummary(
        id=str(s.id),
        job_id=str(s.job_id),
        candidate_id=str(s.candidate_id),
        resume_id=str(s.resume_id),
        masked_code=masked_code,
        original_filename=safe_filename,
        stage=s.stage,
        rank_position=s.rank_position,
        knockout_passed=s.knockout_passed,
        knockout_reasons=s.knockout_reasons,
        skill_score=float(s.skill_score),
        experience_score=float(s.experience_score),
        education_score=float(s.education_score),
        domain_score=s.domain_score,
        overall_score=float(s.overall_score),
        verdict=s.ai_verdict,
        is_shortlisted=bool(s.is_shortlisted),
        is_rejected=bool(s.is_rejected),
        has_anomalies=bool(
            anomalies
            or flags.get("date_overlap_detected")
            or flags.get("employment_gap_detected")
            or flags.get("salary_expectation_exceeded")
        ),
        warning_flags=warning_flags,
        attachment_count=len(s.resume.attachments) if s.resume else 0,
        hitl_status=hitl_status,
        hitl_version=get_hitl_version(s),
        has_pending_override=pending_ov,
        proposed_score=proposed_score,
        is_score_overridden=is_score_overridden(s),
        proposed_by_name=proposal_raw.get("proposed_by_name") if proposal_raw else None,
        proposal_reason=proposal_raw.get("reason") if proposal_raw else None,
        final_decided_by_name=final_raw.get("decided_by_name") if final_raw else None,
        final_reason=final_raw.get("reason") if final_raw else None,
        returned_feedback=returned_feedback,
        current_title=str(current_title) if current_title else None,
        total_experience_years=exp_years,
        highest_education=str(highest_edu) if highest_edu else None,
        matched_mandatory_skills=[str(x) for x in (bd.get("matched_mandatory_skills") or [])],
        missing_mandatory_skills=[str(x) for x in (bd.get("missing_mandatory_skills") or [])],
        matched_preferred_skills=[str(x) for x in (bd.get("matched_preferred_skills") or [])],
        evidence_quote_count=len(bd.get("evidence_quotes") or []),
        candidate_pii=summary_pii,
        email_draft_status=email_summary[0] if email_summary else None,
        email_draft_id=email_summary[1] if email_summary else None,
        interview_start_utc=email_summary[2] if email_summary else None,
        interview_tz=email_summary[3] if email_summary else None,
        batch_context_status=bd.get("batch_context_status") or flags.get("batch_context_status"),
        batch_context_mode=bd.get("batch_context_mode") or flags.get("batch_context_mode"),
        batch_context_note=str(bd["batch_context_note"]) if bd.get("batch_context_note") else None,
        created_at=s.created_at,
        updated_at=s.updated_at,
    )


def _to_detail(
    s: Screening,
    *,
    reveal_pii: bool,
    hitl_history: list[HITLReview] | None = None,
    contact: dict | None = None,
) -> ScreeningDetail:
    summary = _to_summary(s, blind_mode=not reveal_pii, contact=contact)
    bd = safe_dict(s.score_breakdown)
    fl = safe_dict(s.flags)
    pd = safe_dict(s.resume.parsed_data if s.resume else {})

    timeline_raw = pd.get("work_timeline") or []
    timeline = [
        WorkIntervalOut(**item)
        for item in timeline_raw
        if isinstance(item, dict) and "start_year" in item and "end_year" in item
    ]

    parsed_cv = CVParsedSummaryOut(
        current_title=pd.get("current_title") or (getattr(s.candidate, "current_title", None) if s.candidate else None),
        total_experience_years=float(
            pd.get(
                "total_experience_years",
                getattr(s.candidate, "total_experience_years", 0.0) if s.candidate else 0.0,
            )
            or 0.0
        ),
        highest_education=pd.get("highest_education")
        or (getattr(s.candidate, "highest_education", None) if s.candidate else None),
        skills=[str(x) for x in (pd.get("skills") or [])],
        expected_salary=pd.get("expected_salary"),
        salary_currency=str(pd.get("salary_currency") or "VND"),
        date_overlap_detected=bool(pd.get("date_overlap_detected", fl.get("date_overlap_detected", False))),
        date_overlap_months=int(pd.get("date_overlap_months", fl.get("date_overlap_months", 0))),
        employment_gap_detected=bool(pd.get("employment_gap_detected", fl.get("employment_gap_detected", False))),
        max_employment_gap_years=float(pd.get("max_employment_gap_years", fl.get("max_employment_gap_years", 0.0))),
        work_timeline=timeline,
    )

    raw_quotes = [str(x) for x in (bd.get("evidence_quotes") or [])]
    raw_anon_text = s.resume.anonymized_text if s.resume else ""
    cand_full_name = getattr(s.candidate, "full_name", None) if s.candidate else None
    anon_text = clean_anonymized_display_text(
        raw_anon_text,
        full_name=cand_full_name,
        masked_code=summary.masked_code,
    )
    if "verified_evidence_quotes" in bd or "unverified_evidence_quotes" in bd:
        verified_quotes = [str(x) for x in (bd.get("verified_evidence_quotes") or [])]
        unverified_quotes = [str(x) for x in (bd.get("unverified_evidence_quotes") or [])]
    else:
        verified_quotes, unverified_quotes = verify_evidence_quotes(raw_quotes, anon_text)

    raw_rag_refs = [item for item in (bd.get("rag_references") or []) if isinstance(item, dict)]
    raw_agent_trace = [item for item in (bd.get("agent_trace") or []) if isinstance(item, dict)]

    breakdown = ScoreBreakdownOut(
        evaluation_engine=str(bd.get("evaluation_engine") or "hybrid_llm"),
        orchestrator=str(bd.get("orchestrator")) if bd.get("orchestrator") else None,
        skill_score=float(bd.get("skill_score", s.skill_score)),
        experience_score=float(bd.get("experience_score", s.experience_score)),
        education_score=float(bd.get("education_score", s.education_score)),
        domain_score=float(bd.get("domain_score", s.domain_score)),
        overall_score=float(bd.get("overall_score", s.overall_score)),
        deterministic_score=float(bd.get("deterministic_score", s.deterministic_score)),
        semantic_score=float(bd.get("semantic_score", s.semantic_score)),
        scoring_mode=str(bd.get("scoring_mode") or "experienced"),
        weights_used={str(k): float(v) for k, v in safe_dict(bd.get("weights_used")).items()},
        matched_mandatory_skills=[str(x) for x in (bd.get("matched_mandatory_skills") or [])],
        missing_mandatory_skills=[str(x) for x in (bd.get("missing_mandatory_skills") or [])],
        matched_preferred_skills=[str(x) for x in (bd.get("matched_preferred_skills") or [])],
        evidence_quotes=raw_quotes,
        verified_evidence_quotes=verified_quotes,
        unverified_evidence_quotes=unverified_quotes,
        pruned_evidence_count=int(bd.get("pruned_evidence_count") or 0),
        xai_warnings=[str(x) for x in (bd.get("xai_warnings") or [])],
        rag_references=raw_rag_refs,
        agent_trace=raw_agent_trace,
        score_overridden=is_score_overridden(s),
        original_ai_scores=_to_pillar_scores(bd.get("original_ai_scores")),
        batch_context=str(bd["batch_context"]) if bd.get("batch_context") else None,
        batch_context_mode=bd.get("batch_context_mode"),
        batch_context_status=bd.get("batch_context_status"),
        batch_context_match=bd.get("batch_context_match") if isinstance(bd.get("batch_context_match"), bool) else None,
        batch_context_note=str(bd["batch_context_note"]) if bd.get("batch_context_note") else None,
    )

    flags_out = ScreeningFlagsOut(
        knockout_passed=bool(fl.get("knockout_passed", True)),
        knockout_reasons=[str(x) for x in (fl.get("knockout_reasons") or [])],
        date_overlap_detected=bool(fl.get("date_overlap_detected", False)),
        date_overlap_months=int(fl.get("date_overlap_months", 0)),
        employment_gap_detected=bool(fl.get("employment_gap_detected", False)),
        max_employment_gap_years=float(fl.get("max_employment_gap_years", 0.0)),
        salary_expectation_exceeded=bool(fl.get("salary_expectation_exceeded", False)),
        missing_mandatory_skills=[str(x) for x in (fl.get("missing_mandatory_skills") or [])],
        anomalies=[str(x) for x in (fl.get("anomalies") or [])],
        certificate_issue=bool(fl.get("certificate_issue", False)),
        certificate_requirements=_to_certificate_requirements(fl.get("certificate_requirements")),
        batch_context_applied=bool(fl.get("batch_context_applied", False)),
        batch_context_mode=fl.get("batch_context_mode"),
        batch_context_status=fl.get("batch_context_status"),
        batch_context_passed=bool(fl.get("batch_context_passed", True)),
    )

    pii_out: CandidatePIIOut | None = None
    if reveal_pii and s.candidate is not None:
        pii_out = CandidatePIIOut(**contact) if contact is not None else (None if vault_mode() else CandidatePIIOut(
            full_name=s.candidate.full_name,
            email=s.candidate.email,
            phone=getattr(s.candidate, "phone", None),
            address=getattr(s.candidate, "address", None),
            linkedin_url=getattr(s.candidate, "linkedin_url", None),
            github_url=getattr(s.candidate, "github_url", None),
        ))

    attachments_raw = s.resume.attachments if s.resume else []
    valid_attachments = [
        att for att in attachments_raw if isinstance(att, dict) and (att.get("s3Key") or att.get("s3_key"))
    ]
    resume_pd = safe_dict(s.resume.parsed_data if s.resume else None)
    checks_by_hash = {
        str(c.get("fileHash")): c
        for c in (resume_pd.get("certificate_checks") or [])
        if isinstance(c, dict) and c.get("fileHash")
    }
    attachments_out = [
        ResumeAttachmentOut(
            id=str(att["id"]) if att.get("id") else None,
            file_name=(
                str(att.get("fileName") or att.get("file_name") or "")
                if reveal_pii
                else mask_filename(
                    f"{summary.masked_code}_ATT{idx + 1}",
                    str(att.get("fileName") or att.get("file_name") or "attachment.pdf"),
                )
            ),
            s3_key=(
                str(att.get("s3Key") or att.get("s3_key") or "")
                if reveal_pii
                else f"att:{idx}"
            ),
            file_size=int(att.get("fileSize") or att.get("file_size") or 0),
            mime_type=str(att.get("mimeType") or att.get("mime_type") or "application/pdf"),
            file_hash=att.get("fileHash") or att.get("file_hash"),
            match_method=str(att.get("matchMethod") or att.get("match_method") or "folder"),
            match_confidence=float(att.get("matchConfidence", att.get("match_confidence", 1.0))),
            verification=_to_certificate_check(checks_by_hash.get(str(att.get("fileHash") or att.get("file_hash")))),
        )
        for idx, att in enumerate(valid_attachments)
    ]

    proposal_raw = fl.get("proposal") if isinstance(fl.get("proposal"), dict) else None
    proposal_out = HITLProposalOut(**proposal_raw) if proposal_raw and proposal_raw.get("action") else None

    final_raw = fl.get("final_decision") if isinstance(fl.get("final_decision"), dict) else None
    final_out = HITLFinalDecisionOut(**final_raw) if final_raw and final_raw.get("decision") else None

    safe_s3_key: str | None = None
    if s.resume and s.resume.s3_key:
        safe_s3_key = s.resume.s3_key if reveal_pii else "primary"

    return ScreeningDetail(
        **summary.model_dump(exclude={"candidate_pii"}),
        deterministic_score=float(s.deterministic_score),
        semantic_score=float(s.semantic_score),
        confidence_score=float(s.confidence_score),
        ai_rationale=s.ai_rationale or "",
        score_breakdown=breakdown,
        flags=flags_out,
        anonymized_text=anon_text,
        s3_key=safe_s3_key,
        attachments=attachments_out,
        certificate_links=_validated_list(CertificateLinkOut, resume_pd.get("certificate_links")),
        certificate_mentions=_validated_list(CvCertificateMentionOut, resume_pd.get("certificate_mentions")),
        certificate_reference_date=resume_pd.get("certificate_reference_date"),
        parsed_cv=parsed_cv,
        reviewer_notes=s.reviewer_notes,
        reviewed_by_id=str(s.reviewed_by_id) if s.reviewed_by_id else None,
        reviewed_at=s.reviewed_at,
        proposal=proposal_out,
        draft_override=_to_draft_override(get_draft_override(s)),
        final_decision=final_out,
        hitl_history=[_to_review_out(r) for r in (hitl_history or [])],
        candidate_pii=pii_out,
    )


async def _detail_with_access(db, record, user, history=None, reason="legacy_detail"):
    reveal = can_reveal_pii(record, user)
    contact = None
    if reveal:
        contact, _ = await access_contact(db, record, user, reason, "legacy_detail")
        await db.commit()
    return _to_detail(record, reveal_pii=reveal, hitl_history=history, contact=contact)


async def _get_screening(
    db: AsyncSession,
    job_id: uuid.UUID,
    screening_id: uuid.UUID,
    *,
    for_update: bool = False,
) -> Screening:
    stmt = (
        select(Screening)
        .options(
            joinedload(Screening.candidate),
            joinedload(Screening.resume).selectinload(Resume.attachment_records),
        )
        .where(Screening.id == screening_id, Screening.job_id == job_id)
        .execution_options(populate_existing=True)
    )
    if for_update:
        stmt = stmt.with_for_update(of=Screening)
    record = (await db.execute(stmt)).unique().scalar_one_or_none()
    if not record:
        raise CampaignError(404, "SCREENING_NOT_FOUND", "Không tìm thấy hồ sơ sàng lọc trong đợt tuyển dụng này.")
    return record


# -----------------------------------------------------------------------------
# Endpoints
# -----------------------------------------------------------------------------


def _serialize_extraction_item(it: CVExtractionItem) -> BatchUploadItemResult:
    verdict_val: AIVerdict | None = None
    if it.verdict:
        try:
            verdict_val = AIVerdict(it.verdict)
        except ValueError:
            verdict_val = None
    public_status = (
        "queued"
        if is_queued_status(it.status)
        else ("processing" if is_processing_status(it.status) else it.status)
    )
    return BatchUploadItemResult(
        id=str(it.id),
        filename=it.filename,
        status=public_status,  # type: ignore[arg-type]
        stage_label=it.stage_label,
        screening_id=str(it.screening_id) if it.screening_id else None,
        masked_code=it.masked_code,
        overall_score=it.overall_score,
        verdict=verdict_val,
        knockout_passed=it.knockout_passed,
        is_shortlisted=it.is_shortlisted,
        attachment_count=it.attachment_count,
        error_code=it.error_code,
        error_message=it.error_message,
    )


def _serialize_extraction_batch(
    batch: CVExtractionBatch,
    items: list[CVExtractionItem],
    campaign_title: str = "",
) -> ExtractionBatchStatusResponse:
    queued_count = sum(1 for it in items if is_queued_status(it.status))
    processing_count = sum(1 for it in items if is_processing_status(it.status))
    processed_count = sum(1 for it in items if it.status == "processed")
    duplicate_count = sum(1 for it in items if it.status == "duplicate")
    failed_count = sum(1 for it in items if it.status == "failed")
    total = max(batch.total_files, len(items))
    done_count = processed_count + duplicate_count + failed_count
    # Cho thêm 50% trọng số cho file đang processing để thanh tiến độ mượt như Google Drive
    progress_pct = 100 if total == 0 else min(100, round(((done_count + processing_count * 0.4) / total) * 100))
    if done_count >= total and total > 0:
        progress_pct = 100

    effective_status = batch.status
    if effective_status in ("queued", "processing") and len(items) > 0 and queued_count == 0 and processing_count == 0:
        if processed_count == 0 and duplicate_count == 0 and failed_count > 0:
            effective_status = "failed"
        elif failed_count > 0:
            effective_status = "completed_with_errors"
        else:
            effective_status = "completed"

    return ExtractionBatchStatusResponse(
        batch_id=str(batch.id),
        job_id=str(batch.job_id),
        campaign_title=campaign_title,
        status=effective_status,  # type: ignore[arg-type]
        total_files=total,
        queued_count=queued_count,
        processing_count=processing_count,
        processed_count=processed_count,
        duplicate_count=duplicate_count,
        failed_count=failed_count,
        auto_shortlisted_count=batch.auto_shortlisted_count,
        progress_percent=progress_pct,
        batch_context=batch.batch_context,
        batch_context_mode="strict" if batch.batch_context_mode == "strict" else "prefer",
        items=[_serialize_extraction_item(it) for it in items],
        created_at=batch.created_at,
        updated_at=batch.updated_at,
    )


@router.post("/{target_id}/resumes/batch", response_model=BatchUploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_resumes_batch(
    target_id: uuid.UUID,
    current_user: CampaignUser,
    db: DB,
    storage: Storage,
    files: Annotated[list[UploadFile], File(description="Mảng file CV (PDF/DOCX/TXT) hoặc file nén .zip")],
    auto_shortlist: Annotated[bool, Query(alias="autoShortlist")] = True,
    min_shortlist_score: Annotated[float, Query(alias="minShortlistScore", ge=0.0, le=100.0)] = STRONG_MATCH_THRESHOLD,
    batch_context: Annotated[str | None, Form(alias="batchContext")] = None,
    batch_context_mode: Annotated[str, Form(alias="batchContextMode")] = "prefer",
) -> BatchUploadResponse:
    """Tiếp nhận batch CV, tải file thô lên Object Storage và đưa vào hàng đợi Background Worker (trả 202 ngay lập tức)."""
    job = await _get_campaign(db, target_id, current_user)
    _ensure_editable(job)

    try:
        validated_context, validated_mode = validate_batch_context(batch_context, batch_context_mode)
    except BatchContextValidationError as exc:
        raise CampaignError(422, exc.code, exc.message) from exc

    if not files:
        raise CampaignError(422, "CV_FILES_REQUIRED", "Vui lòng chọn ít nhất 1 file CV (PDF/DOCX/TXT) hoặc file .zip.")

    # 1. Thu thập file & gom bundle (CV + chứng chỉ) trên RAM
    bundles: list[CandidateFileBundle] = []
    flat_files: list[tuple[str, bytes]] = []
    unmatched_certs: list[tuple[str, bytes]] = []
    total_ingested_files = 0

    for upload in files:
        fname = upload.filename or "resume.txt"
        data = await upload.read(MAX_SINGLE_CV_BYTES * 8 + 1)
        if fname.lower().endswith(".zip"):
            zip_bundles, zip_unmatched = await asyncio.to_thread(
                unpack_cv_zip_bundles, data, max_files=max(1, MAX_BATCH_FILES - total_ingested_files)
            )
            for b in zip_bundles:
                total_ingested_files += 1 + len(b.attachments)
                if b.folder_name:
                    bundles.append(b)
                else:
                    flat_files.append(b.primary_file)
                    for att in b.attachments:
                        flat_files.append((att.filename, att.content))
            for u_name, u_bytes in zip_unmatched:
                total_ingested_files += 1
                flat_files.append((u_name, u_bytes))
        else:
            if len(data) > MAX_SINGLE_CV_BYTES:
                raise CVParseError(
                    "CV_FILE_TOO_LARGE",
                    f"File '{fname}' vượt quá giới hạn {MAX_SINGLE_CV_BYTES // (1024 * 1024)} MB.",
                )
            total_ingested_files += 1
            flat_files.append((fname, data))
        if total_ingested_files > MAX_BATCH_FILES:
            raise CVParseError(
                "TOO_MANY_FILES_IN_ZIP",
                f"Tổng số file vượt quá giới hạn tối đa {MAX_BATCH_FILES} file mỗi đợt upload.",
            )

    ambiguous_certs: set[str] = set()
    if flat_files:
        ambiguous_list: list[str] = []
        flat_bundles, flat_unmatched = await asyncio.to_thread(
            group_flat_files_into_bundles, flat_files, ambiguous=ambiguous_list
        )
        ambiguous_certs.update(ambiguous_list)
        bundles.extend(flat_bundles)
        unmatched_certs.extend(flat_unmatched)

    if not bundles and not unmatched_certs:
        raise CampaignError(422, "CV_FILES_REQUIRED", "Không tìm thấy file CV hợp lệ để xử lý.")

    # 2. Kiểm tra file_hash đã có trong đợt (cả Resume đã lưu lẫn item đang queued/processing)
    existing_hash_rows = (
        await db.execute(
            select(Resume.file_hash)
            .join(Screening, Screening.resume_id == Resume.id)
            .where(Screening.job_id == job.id)
        )
    ).scalars().all()
    queued_hash_rows = (
        await db.execute(
            select(CVExtractionItem.file_hash).where(
                CVExtractionItem.job_id == job.id,
                or_(
                    CVExtractionItem.status.like("queued%"),
                    CVExtractionItem.status.like("processing%"),
                ),
                CVExtractionItem.file_hash.is_not(None),
            )
        )
    ).scalars().all()
    existing_hashes: set[str] = {h for h in existing_hash_rows if h} | {h for h in queued_hash_rows if h}

    # 3. Chỉ upload file nhị phân lên R2/S3 song song (KHÔNG parse PDF / KHÔNG gọi LLM trong HTTP request)
    settings = get_settings()
    should_cache_staged = settings.embedded_screening_worker and settings.app_env != "test"
    semaphore = asyncio.Semaphore(settings.cv_parse_concurrency)
    batch_seen_hashes: set[str] = set()
    work_items: list[tuple[CandidateFileBundle, str, bool]] = []
    for bundle in bundles:
        _, primary_bytes = bundle.primary_file
        file_hash = compute_file_hash(primary_bytes)
        is_dup = file_hash in existing_hashes or file_hash in batch_seen_hashes
        if not is_dup:
            batch_seen_hashes.add(file_hash)
        work_items.append((bundle, file_hash, is_dup))

    async def _upload_attachment(att: MatchedAttachment) -> dict[str, Any]:
        att_hash = compute_file_hash(att.content)
        att_mime = _guess_mime(att.filename)
        meta = await storage.upload_resume_file(
            file_bytes=att.content,
            file_name=att.filename,
            content_type=att_mime,
            campaign_id=job.id,
            file_hash=att_hash,
        )
        if should_cache_staged:
            cache_staged_file_bytes(meta["s3_key"], att.content)
        return {
            "fileName": att.filename[-255:],
            "s3Key": meta["s3_key"],
            "fileSize": meta["file_size"],
            "mimeType": att_mime,
            "fileHash": att_hash,
            "matchMethod": att.match_method,
            "matchConfidence": att.match_confidence,
        }

    async def _stage_one(bundle: CandidateFileBundle, file_hash: str, is_dup: bool) -> dict[str, Any]:
        filename, content = bundle.primary_file
        if is_dup:
            return {"filename": filename, "status": "duplicate", "file_hash": file_hash}
        mime_type = _guess_mime(filename)
        async with semaphore:
            try:
                primary_upload_task = storage.upload_resume_file(
                    file_bytes=content,
                    file_name=filename,
                    content_type=mime_type,
                    campaign_id=job.id,
                    file_hash=file_hash,
                )
                att_upload_tasks = [_upload_attachment(att) for att in bundle.attachments]
                upload_meta, *uploaded_attachments = await asyncio.gather(
                    primary_upload_task,
                    *att_upload_tasks,
                )
                if should_cache_staged:
                    cache_staged_file_bytes(upload_meta["s3_key"], content)
                return {
                    "filename": filename,
                    "status": "queued",
                    "s3_key": upload_meta["s3_key"],
                    "content_len": upload_meta["file_size"],
                    "mime_type": mime_type,
                    "file_hash": file_hash,
                    "attachments": list(uploaded_attachments),
                }
            except (CVParseError, StorageError) as exc:
                return {
                    "filename": filename,
                    "status": "failed",
                    "error_code": exc.code,
                    "error_message": exc.message,
                }
            except Exception as exc:  # noqa: BLE001
                return {
                    "filename": filename,
                    "status": "failed",
                    "error_code": "UPLOAD_STAGE_ERROR",
                    "error_message": f"Lỗi tải file lên Object Storage: {exc}",
                }

    staged_outcomes = await asyncio.gather(*(_stage_one(*item) for item in work_items))

    # 4. Tạo bản ghi CVExtractionBatch & CVExtractionItem trong DB để Background Worker nhận xử lý
    total_files = len(bundles) + len(unmatched_certs)
    queued_count = sum(1 for o in staged_outcomes if o["status"] == "queued")
    duplicate_count = sum(1 for o in staged_outcomes if o["status"] == "duplicate")
    failed_count = sum(1 for o in staged_outcomes if o["status"] == "failed") + len(unmatched_certs)

    initial_batch_status = (
        "queued"
        if queued_count > 0
        else ("failed" if duplicate_count == 0 and failed_count > 0 else ("completed_with_errors" if failed_count > 0 else "completed"))
    )

    batch = CVExtractionBatch(
        job_id=job.id,
        uploaded_by_id=current_user.id,
        status=initial_batch_status,
        auto_shortlist=auto_shortlist,
        min_shortlist_score=min_shortlist_score,
        batch_context=validated_context,
        batch_context_mode=validated_mode,
        total_files=total_files,
        processed_count=0,
        duplicate_count=duplicate_count,
        failed_count=failed_count,
        auto_shortlisted_count=0,
    )
    db.add(batch)
    await db.flush()

    queued_st, _ = resolve_queue_statuses()
    created_items: list[CVExtractionItem] = []
    for o in staged_outcomes:
        fname = o["filename"][-255:]
        if o["status"] == "queued":
            item_row = CVExtractionItem(
                batch_id=batch.id,
                job_id=job.id,
                filename=fname,
                s3_key=o["s3_key"],
                file_hash=o["file_hash"],
                file_size_bytes=o["content_len"],
                mime_type=o["mime_type"],
                attachments_meta=o["attachments"],
                status=queued_st,
                stage_label="Đang chờ worker xử lý...",
                attachment_count=len(o["attachments"]),
            )
        elif o["status"] == "duplicate":
            item_row = CVExtractionItem(
                batch_id=batch.id,
                job_id=job.id,
                filename=fname,
                file_hash=o.get("file_hash"),
                status="duplicate",
                stage_label="Trùng lặp",
                error_code="DUPLICATE_CV_HASH",
                error_message="File CV này đã được tải lên trong đợt tuyển dụng hiện tại.",
            )
        else:
            item_row = CVExtractionItem(
                batch_id=batch.id,
                job_id=job.id,
                filename=fname,
                status="failed",
                stage_label="Lỗi tải lên",
                error_code=o.get("error_code") or "UPLOAD_STAGE_ERROR",
                error_message=o.get("error_message") or "Không thể tải file lên Object Storage.",
            )
        db.add(item_row)
        created_items.append(item_row)

    for cert_name, _ in unmatched_certs:
        is_ambiguous = cert_name in ambiguous_certs
        item_row = CVExtractionItem(
            batch_id=batch.id,
            job_id=job.id,
            filename=cert_name[-255:],
            status="failed",
            stage_label="Khớp nhiều CV" if is_ambiguous else "Chưa khớp CV",
            error_code="AMBIGUOUS_CERTIFICATE" if is_ambiguous else "UNMATCHED_CERTIFICATE",
            error_message=(
                "Chứng chỉ khớp ngang nhau với nhiều CV (vd trùng họ tên) nên không tự gán — "
                "hãy đặt chứng chỉ vào thư mục riêng của ứng viên rồi tải lại."
                if is_ambiguous
                else "Không tìm thấy CV trùng tên người hoặc PII khớp với chứng chỉ này trong batch."
            ),
        )
        db.add(item_row)
        created_items.append(item_row)

    await db.flush()
    await db.commit()
    invalidate_screening_cache(job.id)
    if queued_count > 0:
        wake_screening_worker()

    done_now = duplicate_count + failed_count
    progress_pct = 100 if total_files == 0 or done_now >= total_files else round((done_now / total_files) * 100)

    return BatchUploadResponse(
        batch_id=str(batch.id),
        job_id=str(job.id),
        status=batch.status,  # type: ignore[arg-type]
        total_files=total_files,
        queued_count=queued_count,
        processing_count=0,
        processed_count=0,
        duplicate_count=duplicate_count,
        failed_count=failed_count,
        auto_shortlisted_count=0,
        progress_percent=progress_pct,
        batch_context=batch.batch_context,
        batch_context_mode=validated_mode,
        results=[_serialize_extraction_item(it) for it in created_items],
    )


@router.get("/{target_id}/resumes/batches/{batch_id}", response_model=ExtractionBatchStatusResponse)
async def get_extraction_batch_status(
    target_id: uuid.UUID,
    batch_id: uuid.UUID,
    current_user: CampaignUser,
    db: ReadDB,
) -> ExtractionBatchStatusResponse:
    """Polling endpoint trả tiến độ thời gian thực của 1 batch trích xuất CV."""
    job = await _get_campaign(db, target_id, current_user, defer_raw_text=True)
    batch = await db.scalar(
        select(CVExtractionBatch).where(
            CVExtractionBatch.id == batch_id,
            CVExtractionBatch.job_id == job.id,
        )
    )
    if batch is None:
        raise CampaignError(404, "EXTRACTION_BATCH_NOT_FOUND", "Không tìm thấy lô trích xuất CV.")

    items = list(
        (
            await db.scalars(
                select(CVExtractionItem)
                .where(CVExtractionItem.batch_id == batch.id)
                .order_by(CVExtractionItem.created_at, CVExtractionItem.id)
            )
        ).all()
    )
    return _serialize_extraction_batch(batch, items, campaign_title=job.title)


@router.get("/{target_id}/resumes/batches", response_model=list[ExtractionBatchStatusResponse])
async def list_extraction_batches(
    target_id: uuid.UUID,
    current_user: CampaignUser,
    db: ReadDB,
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
) -> list[ExtractionBatchStatusResponse]:
    """Lấy danh sách các lô trích xuất gần nhất của đợt tuyển dụng (hỗ trợ khôi phục Progress Widget)."""
    job = await _get_campaign(db, target_id, current_user, defer_raw_text=True)
    batches = list(
        (
            await db.scalars(
                select(CVExtractionBatch)
                .where(CVExtractionBatch.job_id == job.id)
                .order_by(CVExtractionBatch.created_at.desc())
                .limit(limit)
            )
        ).all()
    )
    if not batches:
        return []
    batch_ids = [b.id for b in batches]
    all_items = list(
        (
            await db.scalars(
                select(CVExtractionItem)
                .where(CVExtractionItem.batch_id.in_(batch_ids))
                .order_by(CVExtractionItem.created_at, CVExtractionItem.id)
            )
        ).all()
    )
    items_by_batch: dict[uuid.UUID, list[CVExtractionItem]] = {b.id: [] for b in batches}
    for it in all_items:
        items_by_batch.setdefault(it.batch_id, []).append(it)

    return [_serialize_extraction_batch(b, items_by_batch.get(b.id, []), campaign_title=job.title) for b in batches]


SortByField: TypeAlias = Literal[
    "rank", "overall_score", "skill_score", "experience_score", "education_score", "created_at"
]
FlagFilterField: TypeAlias = Literal[
    "any", "date_overlap", "employment_gap", "salary_exceeded", "knockout_failed", "pending_override",
    "certificate_issue",
]
HITLQueueField: TypeAlias = Literal["awaiting_checker", "awaiting_maker", "finalized"]


async def _load_campaign_screenings(
    db: AsyncSession,
    job_id: uuid.UUID,
    *,
    include_rationale: bool = False,
) -> list[Screening]:
    """Tải danh sách Screening cho bảng xếp hạng / KPI / Export.
    Tối ưu hiệu năng (OPT-01): dùng `defer()` để không tải các cột văn bản lớn (`ocr_raw_text`, `anonymized_text`, `ai_rationale`) vào RAM.
    """
    stmt = select(Screening).options(
        joinedload(Screening.candidate),
        joinedload(Screening.resume)
        .defer(Resume.ocr_raw_text)
        .defer(Resume.anonymized_text),
    )
    if not include_rationale:
        stmt = stmt.options(defer(Screening.ai_rationale))
    stmt = stmt.where(Screening.job_id == job_id).execution_options(populate_existing=True)
    return list((await db.execute(stmt)).unique().scalars().all())


def _filter_and_sort_screenings(
    rows: list[Screening],
    *,
    verdict: AIVerdict | None = None,
    is_shortlisted: bool | None = None,
    knockout_passed: bool | None = None,
    min_score: float | None = None,
    max_score: float | None = None,
    hitl_status: HITLStatus | None = None,
    hitl_queue: HITLQueueField | None = None,
    has_anomalies: bool | None = None,
    flag_type: FlagFilterField | None = None,
    has_pending_override_filter: bool | None = None,
    batch_context_status: Literal["matched", "unmatched", "unverified"] | None = None,
    q: str | None = None,
    blind_mode: bool = True,
    search_contacts: dict | None = None,
    sort_by: SortByField = "rank",
    sort_order: Literal["asc", "desc"] = "asc",
) -> list[Screening]:
    needle = (q or "").strip().lower()
    filtered: list[Screening] = []
    for s in rows:
        if verdict is not None and s.ai_verdict != verdict:
            continue
        if is_shortlisted is not None and bool(s.is_shortlisted) != is_shortlisted:
            continue
        if knockout_passed is not None and s.knockout_passed != knockout_passed:
            continue
        score = float(s.overall_score)
        if min_score is not None and score < min_score:
            continue
        if max_score is not None and score > max_score:
            continue
        hs = derive_hitl_status(s)
        if hitl_status is not None and hs != hitl_status:
            continue
        if hitl_queue is not None:
            if hitl_queue == "awaiting_checker":
                if hs not in (HITLStatus.PROPOSED_SHORTLIST, HITLStatus.PROPOSED_REJECT) and not has_pending_override(s):
                    continue
            elif hitl_queue == "awaiting_maker":
                if hs not in (HITLStatus.PENDING_REVIEW, HITLStatus.RETURNED_TO_PENDING):
                    continue
            elif hitl_queue == "finalized":
                if hs not in (HITLStatus.FINAL_SHORTLISTED, HITLStatus.FINAL_REJECTED):
                    continue
        warning_flags = compute_warning_flags(s)
        if has_anomalies is not None:
            has_any_flag = bool(warning_flags)
            if has_any_flag != has_anomalies:
                continue
        if flag_type is not None:
            if flag_type == "any":
                if not warning_flags:
                    continue
            elif flag_type not in warning_flags:
                continue
        if has_pending_override_filter is not None and has_pending_override(s) != has_pending_override_filter:
            continue
        if batch_context_status is not None:
            bd_item = safe_dict(s.score_breakdown)
            fl_item = safe_dict(s.flags)
            item_bc_status = bd_item.get("batch_context_status") or fl_item.get("batch_context_status")
            if item_bc_status != batch_context_status:
                continue
        if needle:
            code = (s.candidate.masked_code if s.candidate else "").lower()
            # Khi Blind Mode bật, chỉ tìm trên maskedCode để không thể dò họ tên thật qua tên file gốc
            if blind_mode:
                if needle not in code:
                    continue
            else:
                fname = (s.resume.original_filename if s.resume else "").lower()
                full_name = (
                    ((search_contacts or {}).get(s.id, {}).get("full_name") or s.candidate.full_name or "").lower()
                    if hs == HITLStatus.FINAL_SHORTLISTED and s.candidate is not None
                    else ""
                )
                email = (
                    ((search_contacts or {}).get(s.id, {}).get("email") or s.candidate.email or "").lower()
                    if hs == HITLStatus.FINAL_SHORTLISTED and s.candidate is not None
                    else ""
                )
                if needle not in code and needle not in fname and needle not in full_name and needle not in email:
                    continue
        filtered.append(s)

    reverse = sort_order == "desc"
    if sort_by == "rank":
        filtered.sort(
            key=lambda s: (
                s.rank_position if s.rank_position is not None else 10**9,
                -float(s.overall_score),
            ),
            reverse=reverse,
        )
    elif sort_by == "overall_score":
        filtered.sort(key=lambda s: float(s.overall_score), reverse=reverse)
    elif sort_by == "skill_score":
        filtered.sort(key=lambda s: float(s.skill_score), reverse=reverse)
    elif sort_by == "experience_score":
        filtered.sort(key=lambda s: float(s.experience_score), reverse=reverse)
    elif sort_by == "education_score":
        filtered.sort(key=lambda s: float(s.education_score), reverse=reverse)
    elif sort_by == "created_at":
        filtered.sort(key=lambda s: s.created_at.timestamp() if s.created_at else 0.0, reverse=reverse)

    return filtered


def _compute_kpi_stats(rows: list[Screening]) -> dict[str, int]:
    stats = {
        "shortlisted_count": 0,
        "strong_match_count": 0,
        "potential_match_count": 0,
        "not_fit_count": 0,
        "pending_review_count": 0,
        "proposed_shortlist_count": 0,
        "proposed_reject_count": 0,
        "awaiting_checker_count": 0,
        "pending_override_count": 0,
        "final_shortlisted_count": 0,
        "final_rejected_count": 0,
        "returned_count": 0,
        "anomaly_count": 0,
    }
    for s in rows:
        if s.is_shortlisted:
            stats["shortlisted_count"] += 1
        if s.ai_verdict == AIVerdict.STRONG_MATCH:
            stats["strong_match_count"] += 1
        elif s.ai_verdict == AIVerdict.POTENTIAL_MATCH:
            stats["potential_match_count"] += 1
        elif s.ai_verdict == AIVerdict.NOT_FIT:
            stats["not_fit_count"] += 1

        hs = derive_hitl_status(s)
        pending_ov = has_pending_override(s)
        if hs == HITLStatus.PENDING_REVIEW:
            stats["pending_review_count"] += 1
        elif hs == HITLStatus.PROPOSED_SHORTLIST:
            stats["proposed_shortlist_count"] += 1
        elif hs == HITLStatus.PROPOSED_REJECT:
            stats["proposed_reject_count"] += 1
        elif hs == HITLStatus.FINAL_SHORTLISTED:
            stats["final_shortlisted_count"] += 1
        elif hs == HITLStatus.FINAL_REJECTED:
            stats["final_rejected_count"] += 1
        elif hs == HITLStatus.RETURNED_TO_PENDING:
            stats["returned_count"] += 1

        if hs in (HITLStatus.PROPOSED_SHORTLIST, HITLStatus.PROPOSED_REJECT) or pending_ov:
            stats["awaiting_checker_count"] += 1
        if pending_ov:
            stats["pending_override_count"] += 1
        if compute_warning_flags(s):
            stats["anomaly_count"] += 1
    return stats


@router.get("/{target_id}/screenings/passed-cv", response_model=PassedCVListResponse)
async def list_passed_cv_candidates(
    target_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
) -> PassedCVListResponse:
    """Danh sách ứng viên đã Pass vòng CV (FINAL_SHORTLISTED) xếp theo thứ hạng, kèm trọng tâm chuẩn bị câu hỏi phỏng vấn."""
    job = await _get_campaign(db, target_id, current_user, defer_raw_text=True)
    all_rows = await _load_campaign_screenings(db, job.id, include_rationale=True)
    passed_rows = _filter_and_sort_screenings(
        all_rows,
        hitl_status=HITLStatus.FINAL_SHORTLISTED,
        blind_mode=False,
        sort_by="rank",
        sort_order="asc",
    )

    ip, ua = _request_meta(request)
    passed_with_cand = [s for s in passed_rows if s.candidate is not None]
    contacts_by_cand = await batch_contacts_for_candidates(db, [s.candidate for s in passed_with_cand if s.candidate is not None])
    items: list[PassedCVCandidateOut] = []
    for s in passed_with_cand:
        contact = contacts_by_cand.get(s.candidate_id, {})
        await record_pii_access_audit(
            db,
            user=current_user,
            screening=s,
            reason="list_passed_cv_candidates",
            ip_address=ip,
            user_agent=ua,
        )
        bd = safe_dict(s.score_breakdown)
        fl = safe_dict(s.flags)
        pd = safe_dict(getattr(s.resume, "parsed_data", None) if s.resume else None)
        final_raw = fl.get("final_decision") if isinstance(fl.get("final_decision"), dict) else None

        current_title = pd.get("current_title") or getattr(s.candidate, "current_title", None)
        exp_years = float(
            pd.get("total_experience_years", getattr(s.candidate, "total_experience_years", 0.0)) or 0.0
        )
        highest_edu = pd.get("highest_education") or getattr(s.candidate, "highest_education", None)

        items.append(
            PassedCVCandidateOut(
                screening_id=str(s.id),
                candidate_id=str(s.candidate_id),
                resume_id=str(s.resume_id),
                rank_position=s.rank_position,
                masked_code=s.candidate.masked_code,
                candidate_pii=CandidatePIIOut(**contact),
                overall_score=float(s.overall_score),
                skill_score=float(s.skill_score),
                experience_score=float(s.experience_score),
                education_score=float(s.education_score),
                domain_score=s.domain_score,
                verdict=s.ai_verdict,
                is_score_overridden=is_score_overridden(s),
                current_title=str(current_title) if current_title else None,
                total_experience_years=exp_years,
                highest_education=str(highest_edu) if highest_edu else None,
                matched_mandatory_skills=[str(x) for x in (bd.get("matched_mandatory_skills") or [])],
                missing_mandatory_skills=[str(x) for x in (bd.get("missing_mandatory_skills") or [])],
                matched_preferred_skills=[str(x) for x in (bd.get("matched_preferred_skills") or [])],
                warning_flags=compute_warning_flags(s),
                anomalies=[str(x) for x in (fl.get("anomalies") or [])],
                evidence_quotes=[str(x) for x in (bd.get("evidence_quotes") or [])],
                ai_rationale=s.ai_rationale or "",
                final_decided_by_name=final_raw.get("decided_by_name") if final_raw else None,
                final_reason=final_raw.get("reason") if final_raw else None,
                interview_focus_points=_build_interview_focus_points(s),
            )
        )

    if items:
        await db.commit()

    return PassedCVListResponse(
        job_id=str(job.id),
        job_code=job.code,
        job_title=job.title,
        total_screened=len(all_rows),
        passed_count=len(items),
        items=items,
    )


@router.get("/{target_id}/screenings", response_model=ScreeningListResponse)
async def list_screenings(
    target_id: uuid.UUID,
    current_user: CampaignUser,
    db: DB,
    verdict: Annotated[AIVerdict | None, Query()] = None,
    is_shortlisted: Annotated[bool | None, Query(alias="isShortlisted")] = None,
    knockout_passed: Annotated[bool | None, Query(alias="knockoutPassed")] = None,
    min_score: Annotated[float | None, Query(alias="minScore", ge=0.0, le=100.0)] = None,
    max_score: Annotated[float | None, Query(alias="maxScore", ge=0.0, le=100.0)] = None,
    hitl_status: Annotated[HITLStatus | None, Query(alias="hitlStatus")] = None,
    hitl_queue: Annotated[HITLQueueField | None, Query(alias="hitlQueue")] = None,
    has_anomalies: Annotated[bool | None, Query(alias="hasAnomalies")] = None,
    flag_type: Annotated[FlagFilterField | None, Query(alias="flagType")] = None,
    has_pending_override_param: Annotated[bool | None, Query(alias="hasPendingOverride")] = None,
    batch_context_status: Annotated[
        Literal["matched", "unmatched", "unverified"] | None,
        Query(alias="batchContextStatus"),
    ] = None,
    blind_mode: Annotated[bool, Query(alias="blindMode")] = True,
    q: Annotated[str | None, Query(max_length=100)] = None,
    sort_by: Annotated[SortByField, Query(alias="sortBy")] = "rank",
    sort_order: Annotated[Literal["asc", "desc"], Query(alias="sortOrder")] = "asc",
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ScreeningListResponse:
    """UC-04 (US-15): Bảng xếp hạng Shortlist chế độ ẩn danh — lọc điểm, trạng thái HITL, cờ cảnh báo & sắp xếp."""
    settings = get_settings()
    can_view_unlocked = is_checker(current_user) or hitl_status == HITLStatus.FINAL_SHORTLISTED
    effective_blind = True if not can_view_unlocked else blind_mode
    list_cache_key = (
        str(target_id),
        verdict.value if verdict else "",
        is_shortlisted,
        knockout_passed,
        min_score,
        max_score,
        hitl_status.value if hitl_status else "",
        hitl_queue or "",
        has_anomalies,
        flag_type or "",
        has_pending_override_param,
        batch_context_status or "",
        effective_blind,
        (q or "").strip().lower(),
        sort_by,
        sort_order,
        page,
        size,
    )
    now_mono = time.monotonic()
    if settings.app_env != "test" and effective_blind:
        cached = _SCREENING_LIST_CACHE.get(list_cache_key)
        if cached is not None and now_mono < cached[0]:
            exp, owner_id_str, cached_resp = cached
            if _can_see_all(current_user) or owner_id_str == str(current_user.id):
                return cached_resp

    job = await _get_campaign(db, target_id, current_user, defer_raw_text=True)
    all_rows = await _load_campaign_screenings(db, job.id)
    stats = _compute_kpi_stats(all_rows)
    can_view_unlocked = is_checker(current_user) or hitl_status == HITLStatus.FINAL_SHORTLISTED
    effective_blind = True if not can_view_unlocked else blind_mode

    search_contacts = {}
    if q and not effective_blind and vault_mode():
        revealable_cands = [
            item.candidate
            for item in all_rows
            if item.candidate is not None and can_reveal_pii(item, current_user)
        ]
        by_cand = await batch_contacts_for_candidates(db, revealable_cands)
        search_contacts = {
            item.id: by_cand[item.candidate_id]
            for item in all_rows
            if item.candidate_id in by_cand and can_reveal_pii(item, current_user)
        }

    filtered = _filter_and_sort_screenings(
        all_rows,
        verdict=verdict,
        is_shortlisted=is_shortlisted,
        knockout_passed=knockout_passed,
        min_score=min_score,
        max_score=max_score,
        hitl_status=hitl_status,
        hitl_queue=hitl_queue,
        has_anomalies=has_anomalies,
        flag_type=flag_type,
        has_pending_override_filter=has_pending_override_param,
        batch_context_status=batch_context_status,
        q=q,
        blind_mode=effective_blind,
        search_contacts=search_contacts,
        sort_by=sort_by,
        sort_order=sort_order,
    )

    total = len(filtered)
    start = (page - 1) * size
    page_rows = filtered[start : start + size]

    contacts = {}
    if not effective_blind:
        reveal_rows = [row for row in page_rows if can_reveal_pii(row, current_user)]
        if reveal_rows:
            contacts = await batch_access_contacts(
                db, reveal_rows, current_user, "legacy_contact_view", "legacy_list"
            )
            await db.commit()

    out = ScreeningListResponse(
        items=[
            _to_summary(
                row,
                blind_mode=effective_blind,
                contact=contacts.get(row.id),
            )
            for row in page_rows
        ],
        total=total,
        total_count=len(all_rows),
        page=page,
        size=size,
        **stats,
    )
    if settings.app_env != "test" and effective_blind:
        if len(_SCREENING_LIST_CACHE) >= 128:
            _SCREENING_LIST_CACHE.clear()
        _SCREENING_LIST_CACHE[list_cache_key] = (
            time.monotonic() + _SCREENING_CACHE_TTL_SECONDS,
            str(job.created_by_id or ""),
            out,
        )
    return out


@router.get("/{target_id}/screenings/export")
async def export_screenings(
    target_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
    export_format: Annotated[Literal["csv", "xlsx"], Query(alias="format")] = "xlsx",
    blind_mode: Annotated[bool, Query(alias="blindMode")] = True,
    verdict: Annotated[AIVerdict | None, Query()] = None,
    is_shortlisted: Annotated[bool | None, Query(alias="isShortlisted")] = None,
    knockout_passed: Annotated[bool | None, Query(alias="knockoutPassed")] = None,
    min_score: Annotated[float | None, Query(alias="minScore", ge=0.0, le=100.0)] = None,
    max_score: Annotated[float | None, Query(alias="maxScore", ge=0.0, le=100.0)] = None,
    hitl_status: Annotated[HITLStatus | None, Query(alias="hitlStatus")] = None,
    hitl_queue: Annotated[HITLQueueField | None, Query(alias="hitlQueue")] = None,
    has_anomalies: Annotated[bool | None, Query(alias="hasAnomalies")] = None,
    flag_type: Annotated[FlagFilterField | None, Query(alias="flagType")] = None,
    has_pending_override_param: Annotated[bool | None, Query(alias="hasPendingOverride")] = None,
    batch_context_status: Annotated[
        Literal["matched", "unmatched", "unverified"] | None,
        Query(alias="batchContextStatus"),
    ] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    sort_by: Annotated[SortByField, Query(alias="sortBy")] = "rank",
    sort_order: Annotated[Literal["asc", "desc"], Query(alias="sortOrder")] = "asc",
) -> Response:
    """UC-04 (US-15): Xuất bảng xếp hạng ra Excel (.xlsx) hoặc CSV (UTF-8 BOM), tuân thủ Blind Mode."""
    job = await _get_campaign(db, target_id, current_user)
    all_rows = await _load_campaign_screenings(db, job.id)
    can_view_unlocked = is_checker(current_user) or hitl_status == HITLStatus.FINAL_SHORTLISTED
    effective_blind = True if not can_view_unlocked else blind_mode
    search_contacts = {}
    if q and not effective_blind and vault_mode():
        revealable_cands = [
            item.candidate
            for item in all_rows
            if item.candidate is not None and can_reveal_pii(item, current_user)
        ]
        by_cand = await batch_contacts_for_candidates(db, revealable_cands)
        search_contacts = {
            item.id: by_cand[item.candidate_id]
            for item in all_rows
            if item.candidate_id in by_cand and can_reveal_pii(item, current_user)
        }
    filtered = _filter_and_sort_screenings(
        all_rows,
        verdict=verdict,
        is_shortlisted=is_shortlisted,
        knockout_passed=knockout_passed,
        min_score=min_score,
        max_score=max_score,
        hitl_status=hitl_status,
        hitl_queue=hitl_queue,
        has_anomalies=has_anomalies,
        flag_type=flag_type,
        has_pending_override_filter=has_pending_override_param,
        batch_context_status=batch_context_status,
        q=q,
        blind_mode=effective_blind,
        search_contacts=search_contacts,
        sort_by=sort_by,
        sort_order=sort_order,
    )

    contacts = {}
    if not effective_blind:
        for item in filtered:
            if can_reveal_pii(item, current_user):
                contacts[item.id] = await contact_for_candidate(db, item.candidate)
    headers, rows = build_export_rows(filtered, blind_mode=effective_blind, contacts=contacts)

    if not effective_blind:
        ip, ua = _request_meta(request)
        for s in filtered:
            if derive_hitl_status(s) == HITLStatus.FINAL_SHORTLISTED:
                await record_pii_access_audit(
                    db,
                    user=current_user,
                    screening=s,
                    reason=f"export_{export_format}",
                    ip_address=ip,
                    user_agent=ua,
                )
        await db.commit()

    safe_code = (job.code or str(job.id)[:8]).replace(" ", "_")
    suffix = "blind" if effective_blind else "full"
    if export_format == "csv":
        content = render_csv_bytes(headers, rows)
        filename = f"shortlist_{safe_code}_{suffix}.csv"
        return Response(
            content=content,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    content = render_xlsx_bytes(headers, rows, sheet_name=f"Shortlist {safe_code}")
    filename = f"shortlist_{safe_code}_{suffix}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{target_id}/screenings/bulk-propose", response_model=BulkHITLResponse)
async def bulk_propose_screenings(
    target_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
    payload: BulkProposeRequest,
) -> BulkHITLResponse:
    """UC-06 (US-17): Recruiter sơ duyệt hàng loạt (PROPOSE_SHORTLIST / PROPOSE_REJECT)."""
    job = await _get_campaign(db, target_id, current_user)
    _ensure_editable(job)
    ip, ua = _request_meta(request)

    results: list[BulkHITLItemResult] = []
    processed = 0
    failed = 0
    unique_ids = list(dict.fromkeys(payload.screening_ids))

    for raw_id in unique_ids:
        try:
            sid = uuid.UUID(raw_id)
        except ValueError:
            failed += 1
            results.append(
                BulkHITLItemResult(
                    screening_id=raw_id,
                    status="failed",
                    error_code="INVALID_UUID",
                    error_message="Mã hồ sơ không hợp lệ.",
                )
            )
            continue

        try:
            record = await _get_screening(db, job.id, sid, for_update=True)
            await apply_propose_review(
                db,
                screening=record,
                actor=current_user,
                action=payload.action,
                reason=payload.reason,
                ip_address=ip,
                user_agent=ua,
            )
            processed += 1
            results.append(
                BulkHITLItemResult(
                    screening_id=str(record.id),
                    masked_code=record.masked_code,
                    status="updated",
                    hitl_status=derive_hitl_status(record),
                )
            )
        except (CampaignError, HITLError) as exc:
            failed += 1
            results.append(
                BulkHITLItemResult(
                    screening_id=raw_id,
                    status="failed",
                    error_code=exc.code,
                    error_message=exc.message,
                )
            )

    if processed > 0:
        await db.commit()
        invalidate_screening_cache(job.id)
    return BulkHITLResponse(
        job_id=str(job.id),
        processed_count=processed,
        failed_count=failed,
        results=results,
    )


@router.post("/{target_id}/screenings/bulk-final-decision", response_model=BulkHITLResponse)
async def bulk_final_decision_screenings(
    target_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
    payload: BulkFinalDecisionRequest,
) -> BulkHITLResponse:
    """UC-13 (US-18): HR Manager bấm chốt Final HITL Gate hàng loạt."""
    if not is_checker(current_user):
        raise HITLError(
            403,
            "CHECKER_ROLE_REQUIRED",
            "Chỉ HR Manager hoặc Admin mới có quyền chốt phê duyệt cuối cùng (Final HITL Gate).",
        )
    job = await _get_campaign(db, target_id, current_user)
    _ensure_editable(job)
    ip, ua = _request_meta(request)

    results: list[BulkHITLItemResult] = []
    processed = 0
    failed = 0
    unique_ids = list(dict.fromkeys(payload.screening_ids))

    for raw_id in unique_ids:
        try:
            sid = uuid.UUID(raw_id)
        except ValueError:
            failed += 1
            results.append(
                BulkHITLItemResult(
                    screening_id=raw_id,
                    status="failed",
                    error_code="INVALID_UUID",
                    error_message="Mã hồ sơ không hợp lệ.",
                )
            )
            continue

        try:
            record = await _get_screening(db, job.id, sid, for_update=True)
            await apply_final_gate_decision(
                db,
                screening=record,
                checker=current_user,
                decision=payload.decision,
                reason=payload.reason,
                ip_address=ip,
                user_agent=ua,
            )
            processed += 1
            results.append(
                BulkHITLItemResult(
                    screening_id=str(record.id),
                    masked_code=record.masked_code,
                    status="updated",
                    hitl_status=derive_hitl_status(record),
                )
            )
        except (CampaignError, HITLError) as exc:
            failed += 1
            results.append(
                BulkHITLItemResult(
                    screening_id=raw_id,
                    status="failed",
                    error_code=exc.code,
                    error_message=exc.message,
                )
            )

    if processed > 0:
        await db.commit()
        invalidate_screening_cache(job.id)
    return BulkHITLResponse(
        job_id=str(job.id),
        processed_count=processed,
        failed_count=failed,
        results=results,
    )


@router.post("/{target_id}/screenings/auto-shortlist", response_model=AutoShortlistResponse)
async def run_auto_shortlist(
    target_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
    payload: Annotated[AutoShortlistRequest | None, Body()] = None,
) -> AutoShortlistResponse:
    """Xếp hạng lại toàn đợt và đưa nhanh ứng viên đạt ngưỡng điểm sang Chờ HR duyệt (PROPOSE_SHORTLIST)."""
    job = await _get_campaign(db, target_id, current_user)
    _ensure_editable(job)
    req = payload or AutoShortlistRequest()
    ip, ua = _request_meta(request)

    ranked = await rerank_campaign_screenings(db, job.id)
    proposed = 0
    for record in ranked:
        if req.top_n is not None and proposed >= req.top_n:
            break
        if derive_hitl_status(record) not in (HITLStatus.PENDING_REVIEW, HITLStatus.RETURNED_TO_PENDING):
            continue
        if not record.knockout_passed or record.is_rejected:
            continue
        if not bool((record.flags or {}).get("batch_context_passed", True)):
            continue
        if float(record.overall_score) < req.min_score:
            continue
        await apply_propose_review(
            db,
            screening=record,
            actor=current_user,
            action=ProposeAction.PROPOSE_SHORTLIST,
            reason=f"Đề xuất tự động từ bộ lọc ngưỡng điểm ≥ {req.min_score:g}.",
            is_auto=True,
            ip_address=ip,
            user_agent=ua,
        )
        proposed += 1

    await db.commit()
    invalidate_screening_cache(job.id)
    return AutoShortlistResponse(
        job_id=str(job.id),
        shortlisted_count=proposed,
        top_n=req.top_n,
        min_score=req.min_score,
    )


@router.get("/{target_id}/screenings/{screening_id}", response_model=ScreeningDetail)
async def get_screening_detail(
    target_id: uuid.UUID,
    screening_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
    include_pii: Annotated[bool, Query(alias="includePii")] = False,
) -> ScreeningDetail:
    """UC-05 (US-16): Chi tiết Side-by-Side XAI, bảng điểm, dẫn chứng CV, cờ bất thường & lịch sử HITL."""
    job = await _get_campaign(db, target_id, current_user, defer_raw_text=True)
    record = await _get_screening(db, job.id, screening_id)
    history = await fetch_hitl_history(db, record.id)

    return await _detail_with_access(db, record, current_user, history,
                                     "manual_pii_reveal_in_xai_viewer" if include_pii else "legacy_detail")


@router.get("/{target_id}/screenings/{screening_id}/hitl-history", response_model=list[HITLReviewOut])
async def get_screening_hitl_history(
    target_id: uuid.UUID,
    screening_id: uuid.UUID,
    current_user: CampaignUser,
    db: ReadDB,
) -> list[HITLReviewOut]:
    """Lấy lịch sử các thao tác Maker-Checker HITL của một hồ sơ sàng lọc."""
    job = await _get_campaign(db, target_id, current_user, defer_raw_text=True)
    record = await _get_screening(db, job.id, screening_id)
    history = await fetch_hitl_history(db, record.id)
    return [_to_review_out(item) for item in history]


def _pii_from_screening(record: Screening) -> CandidatePII:
    cand = record.candidate
    return CandidatePII(
        full_name=getattr(cand, "full_name", "") or "Ứng viên ẩn danh",
        email=getattr(cand, "email", "") or "",
        phone=getattr(cand, "phone", None),
        address=getattr(cand, "address", None),
        linkedin_url=getattr(cand, "linkedin_url", None),
        github_url=getattr(cand, "github_url", None),
        gender=getattr(cand, "gender", None),
    )


@dataclass(slots=True)
class _RefCountedLock:
    """Lock kèm bộ đếm tham chiếu cho single-flight: tránh memory leak & race condition khi dọn dict."""

    lock: asyncio.Lock
    refs: int = 0


# Single-flight locks per (resume_id, cache_field) để chống chạy trùng redact & upload khi có nhiều request đồng thời
_REDACTION_LOCKS: dict[tuple[uuid.UUID, str], _RefCountedLock] = {}


async def _ensure_redacted_pdf_key(
    db: AsyncSession,
    record: Screening,
    storage: StorageService,
    *,
    source_s3_key: str,
    is_source_pdf: bool = True,
    cache_field: str = "redacted_s3_key",
    redacted_key: str | None = None,
) -> str:
    """Trả về S3/R2 key của bản PDF đã che PII; tự sinh & lưu cache (single-flight, chống race condition).

    - Nếu file gốc là PDF: che vĩnh viễn PII bằng PyMuPDF (`redact_pdf_pii`), fallback sang render văn bản ẩn danh nếu PDF lỗi.
    - Nếu file gốc không phải PDF (DOCX/TXT/Ảnh): render trực tiếp bản PDF ẩn danh sạch từ `anonymized_text`.
    """
    parsed_data = dict(record.resume.parsed_data or {})
    existing = parsed_data.get(cache_field)
    if isinstance(existing, str) and existing.strip():
        return existing.strip()

    lock_key = (record.resume.id, cache_field)
    # Dùng setdefault nguyên tử (atomic ở mức CPython dict) + tăng refs đồng bộ trước mọi điểm await
    lock_entry = _REDACTION_LOCKS.setdefault(lock_key, _RefCountedLock(lock=asyncio.Lock(), refs=0))
    lock_entry.refs += 1
    try:
        async with lock_entry.lock:
            # Double-check sau khi lấy lock: request đồng thời trước đó có thể đã lưu cache vào DB
            fresh_resume = await db.get(Resume, record.resume.id)
            if fresh_resume is not None:
                fresh_data = dict(fresh_resume.parsed_data or {})
                fresh_existing = fresh_data.get(cache_field)
                if isinstance(fresh_existing, str) and fresh_existing.strip():
                    record.resume.parsed_data = fresh_data
                    return fresh_existing.strip()

            is_scanned_ocr = bool(parsed_data.get("ocr_used"))
            redacted_bytes: bytes | None = None
            if is_source_pdf and not is_scanned_ocr:
                raw_key = await resolve_private_storage_key(db, record.resume.id, source_s3_key)
                raw_bytes = await storage.download_file_bytes(raw_key)
                if raw_bytes.lstrip().startswith(b"%PDF"):
                    try:
                        async with get_redaction_semaphore():
                            redacted_bytes = await asyncio.to_thread(
                                redact_pdf_pii,
                                raw_bytes,
                                _pii_from_screening(record),
                                masked_code=record.masked_code or "CAND",
                            )
                    except Exception:  # noqa: BLE001 — fallback sang render PDF từ anonymized_text
                        redacted_bytes = None

            if redacted_bytes is None:
                async with get_redaction_semaphore():
                    redacted_bytes = await asyncio.to_thread(
                        render_anonymized_text_to_pdf,
                        record.resume.anonymized_text or "",
                        masked_code=record.masked_code or "CAND",
                    )

            target_redacted_key = redacted_key or build_redacted_s3_key(record.job_id, record.candidate_id)
            await storage.upload_file_at_key(redacted_bytes, target_redacted_key, "application/pdf")

            # Khóa hàng Resume trước khi merge JSONB để tránh ghi đè dữ liệu đồng thời từ tiến trình khác
            locked_resume = await db.get(Resume, record.resume.id, with_for_update=True)
            target_resume = locked_resume or record.resume
            merged_data = dict(target_resume.parsed_data or {})
            merged_data[cache_field] = target_redacted_key
            target_resume.parsed_data = merged_data
            record.resume.parsed_data = merged_data
            await db.commit()
            return target_redacted_key
    finally:
        lock_entry.refs -= 1
        if lock_entry.refs == 0 and _REDACTION_LOCKS.get(lock_key) is lock_entry:
            _REDACTION_LOCKS.pop(lock_key, None)


async def _resolve_screening_document_url(
    *,
    db: AsyncSession,
    record: Screening,
    current_user: User,
    storage: StorageService,
    request: Request,
    s3_key: str | None = None,
    expires_in: int = 3600,
    redirect: bool = False,
) -> OriginalFileResponse | RedirectResponse:
    """Resolver dùng chung cấp Pre-signed GET URL từ Cloudflare R2/S3 theo trạng thái HITL:

    - Trước Shortlist (`hitl_status != final_shortlisted`): trả về Pre-signed URL tới bản `redacted.pdf`
      đã xóa vĩnh viễn PII & avatar bằng PyMuPDF (không chặn 403).
    - Sau Shortlist (`hitl_status == final_shortlisted`): trả về Pre-signed URL tới bản gốc `original.pdf`
      kèm ghi nhận AuditLog `PII_DE_ANONYMIZED`.
    """
    if not record.resume or not record.resume.s3_key:
        raise StorageError("STORAGE_KEY_MISSING", "Hồ sơ không có file gốc trên Object Storage.")

    is_shortlist_approved = derive_hitl_status(record) == HITLStatus.FINAL_SHORTLISTED
    reveal_file_name = can_reveal_pii(record, current_user)
    target_key = record.resume.s3_key
    response_key = target_key if reveal_file_name else "primary"
    target_name = (
        record.resume.original_filename
        if reveal_file_name
        else mask_filename(record.masked_code, record.resume.original_filename)
    )
    target_mime = record.resume.mime_type
    matched_att_idx: int | None = None

    if s3_key and s3_key not in (record.resume.s3_key, "primary"):
        valid_attachments = [
            att
            for att in record.resume.attachments
            if isinstance(att, dict) and (att.get("s3Key") or att.get("s3_key"))
        ]
        matched_att: dict[str, Any] | None = None
        matched_idx = 0
        if s3_key.startswith("att:"):
            try:
                att_idx = int(s3_key.split(":", 1)[1])
                if 0 <= att_idx < len(valid_attachments):
                    matched_att = valid_attachments[att_idx]
                    matched_idx = att_idx
            except ValueError:
                matched_att = None
        else:
            for idx, att in enumerate(valid_attachments):
                if (
                    att.get("s3Key") == s3_key
                    or att.get("s3_key") == s3_key
                    or str(att.get("id") or "") == s3_key
                ):
                    matched_att = att
                    matched_idx = idx
                    break

        if not matched_att:
            raise StorageError("STORAGE_KEY_MISSING", "Không tìm thấy tệp đính kèm tương ứng trong hồ sơ ứng viên.")
        target_key = str(matched_att.get("s3Key") or matched_att.get("s3_key"))
        matched_att_idx = matched_idx
        response_key = target_key if reveal_file_name else f"att:{matched_idx}"
        raw_att_name = str(matched_att.get("fileName") or matched_att.get("file_name") or "attachment.pdf")
        target_name = (
            raw_att_name
            if reveal_file_name
            else mask_filename(f"{record.masked_code}_ATT{matched_idx + 1}", raw_att_name)
        )
        target_mime = str(matched_att.get("mimeType") or matched_att.get("mime_type") or _guess_mime(raw_att_name))

    if is_shortlist_approved:
        ip, ua = _request_meta(request)
        await record_pii_access_audit(
            db,
            user=current_user,
            screening=record,
            reason="view_original_resume_file",
            ip_address=ip,
            user_agent=ua,
        )
        await db.commit()
        download_url = await storage.generate_presigned_download_url(
            await resolve_private_storage_key(db, record.resume.id, target_key),
            expires_in=expires_in,
            filename=target_name,
        )
        if redirect:
            return RedirectResponse(url=download_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
        return OriginalFileResponse(
            download_url=download_url,
            s3_key=response_key,
            file_name=target_name,
            mime_type=target_mime,
            expires_in=expires_in,
            is_redacted=False,
            redaction_mode="original",
        )

    # Pre-shortlist / In Review: luôn cấp Pre-signed URL của bản PDF đã che PII vĩnh viễn (hỗ trợ cả PDF, DOCX, TXT, Ảnh)
    is_pdf = "pdf" in (target_mime or "").lower() or target_name.lower().endswith(".pdf")

    if matched_att_idx is None:
        cache_field = "redacted_s3_key"
        redacted_key = extract_redacted_s3_key(record.resume.parsed_data) or build_redacted_s3_key(
            record.job_id, record.candidate_id
        )
    else:
        cache_field = f"redacted_att_{matched_att_idx}_s3_key"
        redacted_key = f"resumes/{record.job_id}/{record.candidate_id}/redacted_att_{matched_att_idx}.pdf"

    resolved_redacted_key = await _ensure_redacted_pdf_key(
        db,
        record,
        storage,
        source_s3_key=target_key,
        is_source_pdf=is_pdf,
        cache_field=cache_field,
        redacted_key=redacted_key,
    )
    redacted_filename = mask_filename(
        f"{record.masked_code or 'CAND'}_REDACTED"
        if matched_att_idx is None
        else f"{record.masked_code}_ATT{matched_att_idx + 1}_REDACTED",
        "redacted.pdf",
    )
    download_url = await storage.generate_presigned_download_url(
        resolved_redacted_key,
        expires_in=expires_in,
        filename=redacted_filename,
    )
    if redirect:
        return RedirectResponse(url=download_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)

    return OriginalFileResponse(
        download_url=download_url,
        s3_key=response_key,
        file_name=redacted_filename,
        mime_type="application/pdf",
        expires_in=expires_in,
        is_redacted=True,
        redaction_mode="redacted",
    )


@router.get("/{target_id}/screenings/{screening_id}/original-file", response_model=OriginalFileResponse)
async def get_original_resume_file(
    target_id: uuid.UUID,
    screening_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
    storage: Storage,
    s3_key: Annotated[str | None, Query(alias="s3Key")] = None,
    expires_in: Annotated[int, Query(alias="expiresIn", ge=60, le=86400)] = 3600,
    redirect: Annotated[bool, Query()] = False,
) -> OriginalFileResponse | RedirectResponse:
    """Sinh Pre-signed URL tạm thời từ Cloudflare R2 / S3:
    - Trước khi HR Manager chốt `FINAL_SHORTLISTED`: trả bản `redacted.pdf` đã xóa vĩnh viễn PII & avatar.
    - Sau khi chốt `FINAL_SHORTLISTED`: trả bản gốc `original.pdf` đầy đủ PII và ghi AuditLog.
    """
    job = await _get_campaign(db, target_id, current_user)
    record = await _get_screening(db, job.id, screening_id)
    return await _resolve_screening_document_url(
        db=db,
        record=record,
        current_user=current_user,
        storage=storage,
        request=request,
        s3_key=s3_key,
        expires_in=expires_in,
        redirect=redirect,
    )


@router.get(
    "/{target_id}/screenings/{screening_id}/certificate-links",
    response_model=CertificateLinkUrlsResponse,
)
async def get_certificate_links(
    target_id: uuid.UUID,
    screening_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
) -> CertificateLinkUrlsResponse:
    """URL đầy đủ của link chứng chỉ trong CV (Credly, Coursera...) — chỉ mở sau `FINAL_SHORTLISTED`, có ghi AuditLog.

    URL thường chứa họ tên nên bị che trong Blind Mode. Backend KHÔNG tự truy cập link; recruiter tự mở để kiểm tra.
    """
    job = await _get_campaign(db, target_id, current_user)
    record = await _get_screening(db, job.id, screening_id)
    if not can_reveal_pii(record, current_user):
        raise CampaignError(
            403,
            "CERTIFICATE_LINK_LOCKED",
            "Link chứng chỉ chứa thông tin định danh — chỉ mở được sau khi HR Manager chốt Shortlist.",
        )
    if record.resume is None:
        return CertificateLinkUrlsResponse()

    links = collect_certificate_links(await private_raw_text(db, record.resume))
    ip, ua = _request_meta(request)
    await record_pii_access_audit(
        db,
        user=current_user,
        screening=record,
        reason="view_certificate_links",
        ip_address=ip,
        user_agent=ua,
    )
    await db.commit()
    return CertificateLinkUrlsResponse(
        items=[
            CertificateLinkUrlOut(index=lk.index, url=lk.url, platform=lk.platform, is_suspicious=lk.is_suspicious)
            for lk in links
        ]
    )


@candidate_documents_router.get("/candidates/{candidate_id}/document-url", response_model=OriginalFileResponse)
async def get_candidate_document_url(
    candidate_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
    storage: Storage,
    doc_type: Annotated[Literal["cv", "certificate"], Query()] = "cv",
    attachment_index: Annotated[int, Query(ge=0)] = 0,
    expires_in: Annotated[int, Query(alias="expiresIn", ge=60, le=86400)] = 3600,
    redirect: Annotated[bool, Query()] = False,
) -> OriginalFileResponse | RedirectResponse:
    """GET /api/v1/candidates/{candidate_id}/document-url?doc_type=cv|certificate

    Tự động trả về Pre-signed URL của bản `redacted.pdf` trước khi Shortlist và bản gốc sau khi `FINAL_SHORTLISTED`.
    """
    stmt = (
        select(Screening)
        .options(
            joinedload(Screening.candidate),
            joinedload(Screening.resume).selectinload(Resume.attachment_records),
        )
        .where(Screening.candidate_id == candidate_id)
        .order_by(Screening.created_at.desc())
        .limit(1)
    )
    record = (await db.execute(stmt)).unique().scalar_one_or_none()
    if record is None:
        raise CampaignError(404, "SCREENING_NOT_FOUND", "Không tìm thấy hồ sơ ứng viên.")
    await _get_campaign(db, record.job_id, current_user)

    selected_s3_key = f"att:{attachment_index}" if doc_type == "certificate" else None
    return await _resolve_screening_document_url(
        db=db,
        record=record,
        current_user=current_user,
        storage=storage,
        request=request,
        s3_key=selected_s3_key,
        expires_in=expires_in,
        redirect=redirect,
    )


@router.post("/{target_id}/screenings/{screening_id}/propose", response_model=ScreeningDetail)
async def propose_screening_review(
    target_id: uuid.UUID,
    screening_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
    payload: ProposeReviewRequest,
) -> ScreeningDetail:
    """UC-06 (US-17): Recruiter sơ duyệt đơn lẻ (PROPOSE_SHORTLIST / PROPOSE_REJECT) trình HR Manager."""
    job = await _get_campaign(db, target_id, current_user)
    _ensure_editable(job)
    record = await _get_screening(db, job.id, screening_id, for_update=True)
    ip, ua = _request_meta(request)

    await apply_propose_review(
        db,
        screening=record,
        actor=current_user,
        action=payload.action,
        reason=payload.reason,
        expected_version=payload.expected_version,
        ip_address=ip,
        user_agent=ua,
    )
    await db.commit()
    invalidate_screening_cache(job.id)
    refreshed = await _get_screening(db, job.id, screening_id)
    history = await fetch_hitl_history(db, refreshed.id)
    return await _detail_with_access(db, refreshed, current_user, history, "legacy_mutation_response")


@router.post("/{target_id}/screenings/{screening_id}/override-draft", response_model=ScreeningDetail)
async def submit_draft_override(
    target_id: uuid.UUID,
    screening_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
    payload: DraftOverrideRequest,
) -> ScreeningDetail:
    """UC-07 (US-17): Recruiter gửi đề xuất sửa điểm kèm lý do giải trình chờ HR Manager duyệt."""
    job = await _get_campaign(db, target_id, current_user)
    _ensure_editable(job)
    record = await _get_screening(db, job.id, screening_id, for_update=True)
    ip, ua = _request_meta(request)

    await apply_draft_override(
        db,
        screening=record,
        actor=current_user,
        skill_score=payload.skill_score,
        experience_score=payload.experience_score,
        education_score=payload.education_score,
        domain_score=payload.domain_score,
        reason=payload.reason,
        expected_version=payload.expected_version,
        ip_address=ip,
        user_agent=ua,
    )
    await db.commit()
    invalidate_screening_cache(job.id)
    refreshed = await _get_screening(db, job.id, screening_id)
    history = await fetch_hitl_history(db, refreshed.id)
    return await _detail_with_access(db, refreshed, current_user, history, "legacy_mutation_response")


@router.delete("/{target_id}/screenings/{screening_id}/override-draft", response_model=ScreeningDetail)
async def cancel_draft_override(
    target_id: uuid.UUID,
    screening_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
) -> ScreeningDetail:
    """UC-07 (US-17): Rút lại đề xuất sửa điểm đang chờ duyệt (người đề xuất hoặc HR Manager)."""
    job = await _get_campaign(db, target_id, current_user)
    _ensure_editable(job)
    record = await _get_screening(db, job.id, screening_id, for_update=True)
    ip, ua = _request_meta(request)

    await withdraw_draft_override(
        db,
        screening=record,
        actor=current_user,
        ip_address=ip,
        user_agent=ua,
    )
    await db.commit()
    invalidate_screening_cache(job.id)
    refreshed = await _get_screening(db, job.id, screening_id)
    history = await fetch_hitl_history(db, refreshed.id)
    return await _detail_with_access(db, refreshed, current_user, history, "legacy_mutation_response")


@router.post("/{target_id}/screenings/{screening_id}/override-decision", response_model=ScreeningDetail)
async def decide_draft_override(
    target_id: uuid.UUID,
    screening_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
    payload: OverrideDecisionRequest,
) -> ScreeningDetail:
    """UC-12 (US-18): HR Manager duyệt hoặc bác bỏ đề xuất sửa điểm (tự động xếp hạng lại nếu duyệt)."""
    job = await _get_campaign(db, target_id, current_user)
    _ensure_editable(job)
    record = await _get_screening(db, job.id, screening_id, for_update=True)
    ip, ua = _request_meta(request)

    await apply_override_decision(
        db,
        screening=record,
        checker=current_user,
        decision=payload.decision,
        notes=payload.notes,
        expected_version=payload.expected_version,
        ip_address=ip,
        user_agent=ua,
    )
    await db.commit()
    invalidate_screening_cache(job.id)
    refreshed = await _get_screening(db, job.id, screening_id)
    history = await fetch_hitl_history(db, refreshed.id)
    return await _detail_with_access(db, refreshed, current_user, history, "legacy_mutation_response")


@router.post("/{target_id}/screenings/{screening_id}/final-decision", response_model=ScreeningDetail)
async def submit_final_decision(
    target_id: uuid.UUID,
    screening_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
    payload: FinalDecisionRequest,
) -> ScreeningDetail:
    """UC-13 (US-18): HR Manager chốt Final HITL Gate (FINAL_SHORTLISTED / FINAL_REJECTED / RETURN_TO_PENDING)."""
    job = await _get_campaign(db, target_id, current_user)
    _ensure_editable(job)
    record = await _get_screening(db, job.id, screening_id, for_update=True)
    ip, ua = _request_meta(request)

    await apply_final_gate_decision(
        db,
        screening=record,
        checker=current_user,
        decision=payload.decision,
        reason=payload.reason,
        expected_version=payload.expected_version,
        ip_address=ip,
        user_agent=ua,
    )
    await db.commit()
    invalidate_screening_cache(job.id)
    refreshed = await _get_screening(db, job.id, screening_id)
    history = await fetch_hitl_history(db, refreshed.id)
    return await _detail_with_access(db, refreshed, current_user, history, "legacy_mutation_response")


@router.post("/{target_id}/screenings/{screening_id}/shortlist", response_model=ScreeningDetail)
async def toggle_shortlist(
    target_id: uuid.UUID,
    screening_id: uuid.UUID,
    request: Request,
    current_user: CampaignUser,
    db: DB,
    payload: Annotated[ShortlistToggleRequest | None, Body()] = None,
) -> ScreeningDetail:
    """Duyệt thủ công (tương thích ngược) nhưng tuân thủ tuyệt đối luồng Maker-Checker & Blind Mode:
    - Nếu người gọi là Recruiter (Maker): chuyển thành `apply_propose_review` (KHÔNG tự chốt is_shortlisted, KHÔNG mở PII).
    - Nếu người gọi là HR Manager / Admin (Checker): chuyển thành `apply_final_gate_decision` có ghi AuditLog đầy đủ.
    """
    job = await _get_campaign(db, target_id, current_user)
    _ensure_editable(job)
    record = await _get_screening(db, job.id, screening_id, for_update=True)
    ip, ua = _request_meta(request)

    req = payload or ShortlistToggleRequest()
    new_state = (not record.is_shortlisted) if req.is_shortlisted is None else req.is_shortlisted
    notes = (req.reviewer_notes or "").strip()

    if is_checker(current_user):
        decision = FinalGateDecision.FINAL_SHORTLISTED if new_state else FinalGateDecision.RETURN_TO_PENDING
        fallback_reason = notes if len(notes) >= 5 else "HR Manager cập nhật trạng thái Shortlist."
        await apply_final_gate_decision(
            db,
            screening=record,
            checker=current_user,
            decision=decision,
            reason=fallback_reason,
            ip_address=ip,
            user_agent=ua,
        )
    else:
        action = ProposeAction.PROPOSE_SHORTLIST if new_state else ProposeAction.PROPOSE_REJECT
        fallback_reason = notes if len(notes) >= 5 else "Recruiter cập nhật đề xuất sơ duyệt."
        await apply_propose_review(
            db,
            screening=record,
            actor=current_user,
            action=action,
            reason=fallback_reason,
            ip_address=ip,
            user_agent=ua,
        )

    await db.commit()
    invalidate_screening_cache(job.id)
    refreshed = await _get_screening(db, job.id, screening_id)
    history = await fetch_hitl_history(db, refreshed.id)
    return await _detail_with_access(db, refreshed, current_user, history, "legacy_mutation_response")
