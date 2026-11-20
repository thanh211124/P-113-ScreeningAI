"""Batch CV Screening & Shortlisting API (Hybrid Evaluation + MinIO/S3 Object Storage).

Mount dưới /api/campaigns và /api/v1/campaigns:
- POST   /campaigns/{target_id}/resumes/batch                          upload mảng CV (PDF/DOCX/TXT) hoặc .zip lên MinIO/S3
- GET    /campaigns/{target_id}/screenings                             danh sách kết quả sàng lọc (lọc + phân trang)
- GET    /campaigns/{target_id}/screenings/{screening_id}              chi tiết bảng điểm & lý giải so khớp
- GET    /campaigns/{target_id}/screenings/{screening_id}/original-file lấy Pre-signed URL tải/xem file CV gốc từ MinIO/S3
- POST   /campaigns/{target_id}/screenings/{screening_id}/shortlist    duyệt thủ công (HITL toggle is_shortlisted)
- POST   /campaigns/{target_id}/screenings/auto-shortlist              xếp hạng & lọc tự động top ứng viên
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Annotated, Any, TypeAlias

from fastapi import APIRouter, Body, Depends, FastAPI, File, Query, Request, UploadFile, status
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import Boolean, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from src.api.campaigns import CampaignError, CampaignUser, _ensure_editable, _get_campaign, _load_skill_index
from src.config import get_settings
from src.db.session import get_db
from src.models.base import utc_now
from src.models.candidate import Candidate, Resume, ResumeAttachment, ResumeDuplicateLog, ResumeStatus
from src.models.screening import AIVerdict, Screening, ScreeningStage
from src.models.user import UserRole
from src.schemas.screening import (
    AutoShortlistRequest,
    AutoShortlistResponse,
    BatchUploadItemResult,
    BatchUploadResponse,
    CandidatePIIOut,
    CVParsedSummaryOut,
    OriginalFileResponse,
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
from src.services.cv_parser import (
    MAX_BATCH_ZIP_FILES,
    MAX_SINGLE_CV_BYTES,
    CandidateFileBundle,
    CVParseError,
    MatchedAttachment,
    compute_file_hash,
    group_flat_files_into_bundles,
    parse_cv_bundle,
    unpack_cv_zip_bundles,
)
from src.services.screening_service import STRONG_MATCH_THRESHOLD, evaluate_candidate
from src.services.shortlist_service import auto_shortlist_campaign
from src.services.storage_service import StorageError, StorageService, get_storage_service

router = APIRouter(prefix="/campaigns", tags=["Batch CV Screening & Shortlist"])
DB: TypeAlias = Annotated[AsyncSession, Depends(get_db)]
Storage: TypeAlias = Annotated[StorageService, Depends(get_storage_service)]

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


def register_screening_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(CVParseError, _cv_error_handler)
    app.add_exception_handler(StorageError, _storage_error_handler)


# -----------------------------------------------------------------------------
# Serialization Helpers
# -----------------------------------------------------------------------------


def _guess_mime(filename: str) -> str:
    lower = filename.lower()
    if lower.endswith(".pdf"):
        return "application/pdf"
    if lower.endswith(".docx"):
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return "text/plain"


def _to_summary(s: Screening) -> ScreeningSummary:
    flags = safe_dict(s.flags)
    anomalies = flags.get("anomalies") or []
    return ScreeningSummary(
        id=str(s.id),
        job_id=str(s.job_id),
        candidate_id=str(s.candidate_id),
        resume_id=str(s.resume_id),
        masked_code=s.candidate.masked_code if s.candidate else "UNKNOWN",
        original_filename=s.resume.original_filename if s.resume else "",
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
        has_anomalies=bool(anomalies or flags.get("date_overlap_detected") or flags.get("employment_gap_detected")),
        attachment_count=len(s.resume.attachments) if s.resume else 0,
        created_at=s.created_at,
        updated_at=s.updated_at,
    )


def _to_detail(s: Screening, *, reveal_pii: bool) -> ScreeningDetail:
    summary = _to_summary(s)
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
        current_title=pd.get("current_title") or (s.candidate.current_title if s.candidate else None),
        total_experience_years=float(
            pd.get("total_experience_years", s.candidate.total_experience_years if s.candidate else 0.0)
        ),
        highest_education=pd.get("highest_education") or (s.candidate.highest_education if s.candidate else None),
        skills=[str(x) for x in (pd.get("skills") or [])],
        expected_salary=pd.get("expected_salary"),
        salary_currency=str(pd.get("salary_currency") or "VND"),
        date_overlap_detected=bool(pd.get("date_overlap_detected", fl.get("date_overlap_detected", False))),
        date_overlap_months=int(pd.get("date_overlap_months", fl.get("date_overlap_months", 0))),
        employment_gap_detected=bool(pd.get("employment_gap_detected", fl.get("employment_gap_detected", False))),
        max_employment_gap_years=float(pd.get("max_employment_gap_years", fl.get("max_employment_gap_years", 0.0))),
        work_timeline=timeline,
    )

    breakdown = ScoreBreakdownOut(
        evaluation_engine=str(bd.get("evaluation_engine") or "hybrid_llm"),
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
        evidence_quotes=[str(x) for x in (bd.get("evidence_quotes") or [])],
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
    )

    pii_out: CandidatePIIOut | None = None
    if reveal_pii and s.candidate is not None:
        pii_out = CandidatePIIOut(
            full_name=s.candidate.full_name,
            email=s.candidate.email,
            phone=s.candidate.phone,
            address=s.candidate.address,
            linkedin_url=s.candidate.linkedin_url,
            github_url=s.candidate.github_url,
        )

    attachments_raw = s.resume.attachments if s.resume else []
    attachments_out = [
        ResumeAttachmentOut(
            id=str(att["id"]) if att.get("id") else None,
            file_name=str(att.get("fileName") or att.get("file_name") or ""),
            s3_key=str(att.get("s3Key") or att.get("s3_key") or ""),
            file_size=int(att.get("fileSize") or att.get("file_size") or 0),
            mime_type=str(att.get("mimeType") or att.get("mime_type") or "application/pdf"),
            file_hash=att.get("fileHash") or att.get("file_hash"),
            match_method=str(att.get("matchMethod") or att.get("match_method") or "folder"),
            match_confidence=float(att.get("matchConfidence", att.get("match_confidence", 1.0))),
        )
        for att in attachments_raw
        if isinstance(att, dict) and (att.get("s3Key") or att.get("s3_key"))
    ]

    return ScreeningDetail(
        **summary.model_dump(),
        deterministic_score=float(s.deterministic_score),
        semantic_score=float(s.semantic_score),
        confidence_score=float(s.confidence_score),
        ai_rationale=s.ai_rationale or "",
        score_breakdown=breakdown,
        flags=flags_out,
        anonymized_text=s.resume.anonymized_text if s.resume else "",
        s3_key=s.resume.s3_key if s.resume else None,
        attachments=attachments_out,
        parsed_cv=parsed_cv,
        reviewer_notes=s.reviewer_notes,
        reviewed_by_id=str(s.reviewed_by_id) if s.reviewed_by_id else None,
        reviewed_at=s.reviewed_at,
        candidate_pii=pii_out,
    )


async def _get_screening(db: AsyncSession, job_id: uuid.UUID, screening_id: uuid.UUID) -> Screening:
    stmt = (
        select(Screening)
        .options(
            joinedload(Screening.candidate),
            joinedload(Screening.resume).selectinload(Resume.attachment_records),
        )
        .where(Screening.id == screening_id, Screening.job_id == job_id)
        .execution_options(populate_existing=True)
    )
    record = (await db.execute(stmt)).unique().scalar_one_or_none()
    if not record:
        raise CampaignError(404, "SCREENING_NOT_FOUND", "Không tìm thấy hồ sơ sàng lọc trong đợt tuyển dụng này.")
    return record


# -----------------------------------------------------------------------------
# Endpoints
# -----------------------------------------------------------------------------


@router.post("/{target_id}/resumes/batch", response_model=BatchUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_resumes_batch(
    target_id: uuid.UUID,
    current_user: CampaignUser,
    db: DB,
    storage: Storage,
    files: Annotated[list[UploadFile], File(description="Mảng file CV (PDF/DOCX/TXT) hoặc file nén .zip")],
    auto_shortlist: Annotated[bool, Query(alias="autoShortlist")] = True,
    min_shortlist_score: Annotated[float, Query(alias="minShortlistScore", ge=0.0, le=100.0)] = STRONG_MATCH_THRESHOLD,
) -> BatchUploadResponse:
    """Upload batch CV (mảng file hoặc .zip) trực tiếp từ RAM lên MinIO/S3, ẩn danh hóa, chấm điểm 2 vòng và tạo shortlist."""
    job = await _get_campaign(db, target_id, current_user)
    _ensure_editable(job)

    if not files:
        raise CampaignError(422, "CV_FILES_REQUIRED", "Vui lòng chọn ít nhất 1 file CV (PDF/DOCX/TXT) hoặc file .zip.")

    # 1. Thu thập toàn bộ file:
    #    - ZIP có thư mục ứng viên -> gom trực tiếp theo thư mục (`folder`)
    #    - File lẻ & ZIP phẳng -> chạy `group_flat_files_into_bundles` tự ghép chứng chỉ vào CV theo PII & tên file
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
                    # ZIP phẳng -> gộp chung với flat_files để ghép chéo nếu có file lẻ đi cùng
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

    if flat_files:
        flat_bundles, flat_unmatched = await asyncio.to_thread(group_flat_files_into_bundles, flat_files)
        bundles.extend(flat_bundles)
        unmatched_certs.extend(flat_unmatched)

    if not bundles and not unmatched_certs:
        raise CampaignError(422, "CV_FILES_REQUIRED", "Không tìm thấy file CV hợp lệ để xử lý.")

    # 2. Tải từ điển kỹ năng chuẩn + danh sách file_hash đã có trong đợt (chống trùng lặp)
    vocab, _ = await _load_skill_index(db)
    existing_hash_rows = (
        await db.execute(
            select(Resume.file_hash, Resume.id)
            .join(Screening, Screening.resume_id == Resume.id)
            .where(Screening.job_id == job.id)
        )
    ).all()
    existing_hashes: dict[str, uuid.UUID] = {h: rid for h, rid in existing_hash_rows}

    # 3. Lọc trùng file_hash CV chính + chạy parse bundle (CV + chứng chỉ) & upload R2 song song
    semaphore = asyncio.Semaphore(get_settings().cv_parse_concurrency)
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
        return {
            "fileName": att.filename[-255:],
            "s3Key": meta["s3_key"],
            "fileSize": meta["file_size"],
            "mimeType": att_mime,
            "fileHash": att_hash,
            "matchMethod": att.match_method,
            "matchConfidence": att.match_confidence,
        }

    async def _process_one(bundle: CandidateFileBundle, file_hash: str, is_dup: bool) -> dict[str, Any]:
        filename, content = bundle.primary_file
        if is_dup:
            return {"filename": filename, "status": "duplicate", "file_hash": file_hash}
        mime_type = _guess_mime(filename)
        async with semaphore:
            try:
                parse_task = asyncio.to_thread(
                    parse_cv_bundle,
                    filename,
                    content,
                    bundle.attachments,
                    known_skills=vocab,
                )
                primary_upload_task = storage.upload_resume_file(
                    file_bytes=content,
                    file_name=filename,
                    content_type=mime_type,
                    campaign_id=job.id,
                    file_hash=file_hash,
                )
                att_upload_tasks = [_upload_attachment(att) for att in bundle.attachments]

                parsed_cv, upload_meta, *uploaded_attachments = await asyncio.gather(
                    parse_task,
                    primary_upload_task,
                    *att_upload_tasks,
                )

                evaluation = await evaluate_candidate(parsed_cv, job)
                return {
                    "filename": filename,
                    "content_len": upload_meta["file_size"],
                    "mime_type": mime_type,
                    "file_hash": file_hash,
                    "status": "ok",
                    "parsed_cv": parsed_cv,
                    "evaluation": evaluation,
                    "s3_key": upload_meta["s3_key"],
                    "attachments": list(uploaded_attachments),
                }
            except (CVParseError, StorageError) as exc:
                return {
                    "filename": filename,
                    "status": "failed",
                    "error_code": exc.code,
                    "error_message": exc.message,
                }
            except Exception as exc:  # noqa: BLE001 — không để 1 hồ sơ lỗi làm hỏng cả batch
                return {
                    "filename": filename,
                    "status": "failed",
                    "error_code": "CV_PROCESSING_ERROR",
                    "error_message": f"Lỗi xử lý CV: {exc}",
                }

    outcomes = await asyncio.gather(*(_process_one(*item) for item in work_items))

    results: list[BatchUploadItemResult] = []
    processed_screenings: list[tuple[int, Screening]] = []
    processed_count = 0
    duplicate_count = 0
    failed_count = 0

    # 4. Lưu kết quả vào PostgreSQL (Candidate + Resume + ResumeAttachment + Screening)
    for item in outcomes:
        filename = item["filename"]
        if item["status"] == "duplicate":
            duplicate_count += 1
            results.append(
                BatchUploadItemResult(
                    filename=filename,
                    status="duplicate",
                    error_code="DUPLICATE_CV_HASH",
                    error_message="File CV này đã được tải lên trong đợt tuyển dụng hiện tại.",
                )
            )
            continue

        if item["status"] == "failed":
            failed_count += 1
            results.append(
                BatchUploadItemResult(
                    filename=filename,
                    status="failed",
                    error_code=item["error_code"],
                    error_message=item["error_message"],
                )
            )
            continue

        parsed_cv = item["parsed_cv"]
        evaluation = item["evaluation"]
        s3_key = item["s3_key"]
        file_hash = item["file_hash"]
        attachments_meta = item["attachments"]

        candidate = Candidate(
            masked_code=parsed_cv.masked_code,
            full_name=parsed_cv.pii.full_name,
            email=parsed_cv.pii.email,
            phone=parsed_cv.pii.phone,
            gender=parsed_cv.pii.gender,
            address=parsed_cv.pii.address,
            current_title=parsed_cv.current_title,
            total_experience_years=parsed_cv.total_experience_years,
            highest_education=parsed_cv.highest_education,
            linkedin_url=parsed_cv.pii.linkedin_url,
            github_url=parsed_cv.pii.github_url,
        )
        db.add(candidate)
        await db.flush()

        parsed_payload = parsed_cv.to_parsed_data()
        if attachments_meta:
            parsed_payload["attachments"] = attachments_meta

        resume = Resume(
            candidate_id=candidate.id,
            original_filename=filename[-255:],
            storage_path=s3_key,
            file_hash=file_hash,
            file_size_bytes=item["content_len"],
            mime_type=item["mime_type"],
            ocr_raw_text=parsed_cv.raw_text,
            anonymized_text=parsed_cv.anonymized_text,
            parsed_data=parsed_payload,
            status=ResumeStatus.PARSED,
            token_usage=evaluation.token_usage,
            uploaded_by_id=current_user.id,
        )
        db.add(resume)
        await db.flush()

        # Lưu từng chứng chỉ đính kèm vào bảng quan hệ `resume_attachments`
        for att in attachments_meta:
            db.add(
                ResumeAttachment(
                    resume_id=resume.id,
                    original_filename=att["fileName"],
                    storage_path=att["s3Key"],
                    file_hash=att["fileHash"],
                    file_size_bytes=att["fileSize"],
                    mime_type=att["mimeType"],
                    extracted_text=parsed_cv.attachment_texts.get(att["fileName"], ""),
                    match_method=att["matchMethod"],
                    match_confidence=att["matchConfidence"],
                )
            )

        # Kiểm tra nếu file_hash trùng với CV ở đợt khác -> ghi nhận ResumeDuplicateLog (không chặn nộp)
        other_resume_id = await db.scalar(
            select(Resume.id).where(Resume.file_hash == file_hash, Resume.id != resume.id).limit(1)
        )
        if other_resume_id:
            db.add(
                ResumeDuplicateLog(
                    source_resume_id=resume.id,
                    matched_resume_id=other_resume_id,
                    similarity_score=1.0,
                    detection_type="exact_hash",
                    details={"job_id": str(job.id), "filename": filename},
                )
            )

        screening = Screening(
            job_id=job.id,
            candidate_id=candidate.id,
            resume_id=resume.id,
            stage=evaluation.stage,
            overall_score=evaluation.overall_score,
            skill_score=evaluation.skill_score,
            experience_score=evaluation.experience_score,
            education_score=evaluation.education_score,
            deterministic_score=evaluation.deterministic_score,
            semantic_score=evaluation.semantic_score,
            score_breakdown=evaluation.score_breakdown,
            ai_verdict=evaluation.verdict,
            ai_rationale=evaluation.ai_rationale,
            confidence_score=evaluation.confidence_score,
            flags=evaluation.flags,
            is_shortlisted=False,
            is_rejected=evaluation.is_rejected,
        )
        db.add(screening)
        await db.flush()

        existing_hashes[file_hash] = resume.id
        processed_count += 1
        result_idx = len(results)
        results.append(
            BatchUploadItemResult(
                filename=filename,
                status="processed",
                screening_id=str(screening.id),
                masked_code=candidate.masked_code,
                overall_score=evaluation.overall_score,
                verdict=evaluation.verdict,
                knockout_passed=evaluation.knockout_passed,
                is_shortlisted=False,
                attachment_count=len(attachments_meta),
            )
        )
        processed_screenings.append((result_idx, screening))

    # Ghi nhận các chứng chỉ lẻ không tìm thấy CV khớp tên / PII trong batch
    for cert_name, _ in unmatched_certs:
        failed_count += 1
        results.append(
            BatchUploadItemResult(
                filename=cert_name,
                status="failed",
                error_code="UNMATCHED_CERTIFICATE",
                error_message="Không tìm thấy CV trùng tên người hoặc PII khớp với chứng chỉ này trong batch.",
            )
        )

    # 5. Xếp hạng rank_position cho cả đợt & tự động lọc shortlist nếu bật
    auto_shortlisted_count = 0
    if processed_count > 0:
        if auto_shortlist:
            auto_shortlisted_count = await auto_shortlist_campaign(
                db, job.id, min_score=min_shortlist_score, respect_manual_reviews=True
            )
        else:
            from src.services.shortlist_service import rerank_campaign_screenings

            await rerank_campaign_screenings(db, job.id)

        for idx, scr in processed_screenings:
            results[idx].is_shortlisted = bool(scr.is_shortlisted)

    await db.commit()
    return BatchUploadResponse(
        job_id=str(job.id),
        total_files=len(bundles) + len(unmatched_certs),
        processed_count=processed_count,
        duplicate_count=duplicate_count,
        failed_count=failed_count,
        auto_shortlisted_count=auto_shortlisted_count,
        results=results,
    )


@router.get("/{target_id}/screenings", response_model=ScreeningListResponse)
async def list_screenings(
    target_id: uuid.UUID,
    current_user: CampaignUser,
    db: DB,
    verdict: Annotated[AIVerdict | None, Query()] = None,
    is_shortlisted: Annotated[bool | None, Query(alias="isShortlisted")] = None,
    knockout_passed: Annotated[bool | None, Query(alias="knockoutPassed")] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ScreeningListResponse:
    """Danh sách kết quả sàng lọc của đợt tuyển dụng (sắp theo rank_position, hỗ trợ lọc & phân trang)."""
    job = await _get_campaign(db, target_id, current_user)

    conditions: list[Any] = [Screening.job_id == job.id]
    if verdict is not None:
        conditions.append(Screening.ai_verdict == verdict)
    if is_shortlisted is not None:
        conditions.append(Screening.is_shortlisted.is_(is_shortlisted))
    if knockout_passed is not None:
        kp_expr = cast(Screening.flags["knockout_passed"].astext, Boolean)
        conditions.append(kp_expr.is_(knockout_passed))
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        conditions.append(
            or_(
                Candidate.masked_code.ilike(pattern),
                Resume.original_filename.ilike(pattern),
            )
        )

    base = (
        select(Screening)
        .join(Candidate, Screening.candidate_id == Candidate.id)
        .join(Resume, Screening.resume_id == Resume.id)
        .where(*conditions)
    )

    total = int(await db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = (
        (
            await db.execute(
                base.options(
                    joinedload(Screening.candidate),
                    joinedload(Screening.resume).selectinload(Resume.attachment_records),
                )
                .order_by(Screening.rank_position.asc().nullslast(), Screening.overall_score.desc())
                .offset((page - 1) * size)
                .limit(size)
            )
        )
        .unique()
        .scalars()
        .all()
    )

    # Thống kê nhanh cho toàn đợt (KPI cards)
    stats_stmt = select(
        func.count().filter(Screening.is_shortlisted.is_(True)),
        func.count().filter(Screening.ai_verdict == AIVerdict.STRONG_MATCH),
        func.count().filter(Screening.ai_verdict == AIVerdict.POTENTIAL_MATCH),
        func.count().filter(Screening.ai_verdict == AIVerdict.NOT_FIT),
    ).where(Screening.job_id == job.id)
    shortlisted_cnt, strong_cnt, potential_cnt, not_fit_cnt = (await db.execute(stats_stmt)).one()

    return ScreeningListResponse(
        items=[_to_summary(row) for row in rows],
        total=total,
        page=page,
        size=size,
        shortlisted_count=int(shortlisted_cnt or 0),
        strong_match_count=int(strong_cnt or 0),
        potential_match_count=int(potential_cnt or 0),
        not_fit_count=int(not_fit_cnt or 0),
    )


@router.get("/{target_id}/screenings/{screening_id}", response_model=ScreeningDetail)
async def get_screening_detail(
    target_id: uuid.UUID,
    screening_id: uuid.UUID,
    current_user: CampaignUser,
    db: DB,
    include_pii: Annotated[bool, Query(alias="includePii")] = False,
) -> ScreeningDetail:
    """Chi tiết bảng điểm 4 chiều, lý giải AI kèm dẫn chứng CV và cờ bất thường."""
    job = await _get_campaign(db, target_id, current_user)
    record = await _get_screening(db, job.id, screening_id)

    user_role = current_user.role.value if hasattr(current_user.role, "value") else str(current_user.role)
    can_reveal = bool(record.is_shortlisted) or (
        include_pii and user_role in (UserRole.HR_MANAGER.value, UserRole.ADMIN.value)
    )
    return _to_detail(record, reveal_pii=can_reveal)


@router.get("/{target_id}/screenings/{screening_id}/original-file", response_model=OriginalFileResponse)
async def get_original_resume_file(
    target_id: uuid.UUID,
    screening_id: uuid.UUID,
    current_user: CampaignUser,
    db: DB,
    storage: Storage,
    s3_key: Annotated[str | None, Query(alias="s3Key")] = None,
    expires_in: Annotated[int, Query(alias="expiresIn", ge=60, le=86400)] = 3600,
    redirect: Annotated[bool, Query()] = False,
) -> OriginalFileResponse | RedirectResponse:
    """Sinh Pre-signed URL tạm thời từ Cloudflare R2 / S3 cho CV gốc hoặc chứng chỉ đính kèm (`s3Key`)."""
    job = await _get_campaign(db, target_id, current_user)
    record = await _get_screening(db, job.id, screening_id)
    if not record.resume or not record.resume.s3_key:
        raise StorageError("STORAGE_KEY_MISSING", "Hồ sơ không có file gốc trên Object Storage.")

    target_key = record.resume.s3_key
    target_name = record.resume.original_filename
    target_mime = record.resume.mime_type

    if s3_key and s3_key != record.resume.s3_key:
        matched_att = next(
            (
                att
                for att in record.resume.attachments
                if isinstance(att, dict) and (att.get("s3Key") == s3_key or att.get("s3_key") == s3_key)
            ),
            None,
        )
        if not matched_att:
            raise StorageError("STORAGE_KEY_MISSING", "Không tìm thấy tệp đính kèm tương ứng trong hồ sơ ứng viên.")
        target_key = str(matched_att.get("s3Key") or matched_att.get("s3_key"))
        target_name = str(matched_att.get("fileName") or matched_att.get("file_name") or "attachment.pdf")
        target_mime = str(matched_att.get("mimeType") or matched_att.get("mime_type") or _guess_mime(target_name))

    download_url = await storage.generate_presigned_download_url(
        target_key,
        expires_in=expires_in,
        filename=target_name,
    )
    if redirect:
        return RedirectResponse(url=download_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)

    return OriginalFileResponse(
        download_url=download_url,
        s3_key=target_key,
        file_name=target_name,
        mime_type=target_mime,
        expires_in=expires_in,
    )


@router.post("/{target_id}/screenings/{screening_id}/shortlist", response_model=ScreeningDetail)
async def toggle_shortlist(
    target_id: uuid.UUID,
    screening_id: uuid.UUID,
    current_user: CampaignUser,
    db: DB,
    payload: Annotated[ShortlistToggleRequest | None, Body()] = None,
) -> ScreeningDetail:
    """Duyệt thủ công (HITL toggle `is_shortlisted`) và ghi nhận người duyệt + ghi chú."""
    job = await _get_campaign(db, target_id, current_user)
    _ensure_editable(job)
    record = await _get_screening(db, job.id, screening_id)

    req = payload or ShortlistToggleRequest()
    new_state = (not record.is_shortlisted) if req.is_shortlisted is None else req.is_shortlisted
    record.is_shortlisted = new_state

    if new_state:
        record.is_rejected = False
        record.stage = ScreeningStage.SHORTLISTED
    else:
        record.stage = ScreeningStage.REJECTED if record.is_rejected else ScreeningStage.SCREENED

    if req.reviewer_notes is not None:
        record.reviewer_notes = req.reviewer_notes.strip() or None

    record.reviewed_by_id = current_user.id
    record.reviewed_at = utc_now()

    await db.commit()
    refreshed = await _get_screening(db, job.id, screening_id)
    return _to_detail(refreshed, reveal_pii=bool(refreshed.is_shortlisted))


@router.post("/{target_id}/screenings/auto-shortlist", response_model=AutoShortlistResponse)
async def run_auto_shortlist(
    target_id: uuid.UUID,
    current_user: CampaignUser,
    db: DB,
    payload: Annotated[AutoShortlistRequest | None, Body()] = None,
) -> AutoShortlistResponse:
    """Xếp hạng lại toàn đợt và tự động lọc Top N ứng viên đạt ngưỡng điểm tối thiểu."""
    job = await _get_campaign(db, target_id, current_user)
    _ensure_editable(job)
    req = payload or AutoShortlistRequest()

    count = await auto_shortlist_campaign(
        db,
        job.id,
        top_n=req.top_n,
        min_score=req.min_score,
        respect_manual_reviews=False,
    )
    await db.commit()
    return AutoShortlistResponse(
        job_id=str(job.id),
        shortlisted_count=count,
        top_n=req.top_n,
        min_score=req.min_score,
    )
