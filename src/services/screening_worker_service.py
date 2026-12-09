"""Dedicated Background Worker Service cho trích xuất & chấm điểm CV bất đồng bộ.

Kiến trúc Durable DB Queue:
- API (`POST /resumes/batch`) chỉ upload file thô lên R2/S3 và enqueue vào `cv_extraction_batches` / `cv_extraction_items` -> trả 202 ngay lập tức.
- Worker độc lập (`python -m src.workers.screening_worker` hoặc embedded task trong lifespan) claim từng item bằng
  `SELECT ... FOR UPDATE SKIP LOCKED`, tải bytes từ R2/S3 vào RAM, bóc tách CV, ẩn danh PII, chấm điểm Stage 1 + Stage 2 AI,
  lưu PostgreSQL và cập nhật tiến độ realtime cho từng file & toàn batch.
"""

from __future__ import annotations

import asyncio
import getpass
import hashlib
import logging
import os
import re
import socket
import tempfile
import time
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.campaigns import _load_skill_index, invalidate_campaign_cache
from src.config import get_settings
from src.db.session import async_read_session_factory, async_session_factory
from src.models.base import utc_now
from src.models.candidate import Candidate, Resume, ResumeAttachment, ResumeDuplicateLog, ResumeStatus
from src.models.extraction_job import CVExtractionBatch, CVExtractionItem
from src.models.job import JobDescription
from src.models.screening import Screening
from src.models.user import User
from src.services.certificate_verifier import evaluate_certificate_requirements, has_certificate_issue
from src.services.cv_parser import CVParseError, MatchedAttachment, parse_cv_bundle
from src.services.hitl_service import HITLStatus, ProposeAction, apply_propose_review
from src.services.pdf_redactor import get_redaction_semaphore, redact_pdf_pii
from src.services.pii_vault import protect_candidate, protect_resume, vault_mode
from src.services.screening_service import evaluate_candidate
from src.services.shortlist_service import rerank_campaign_screenings
from src.services.storage_service import (
    StorageError,
    StorageService,
    build_redacted_s3_key,
    get_storage_service,
    pop_staged_file_bytes,
)

logger = logging.getLogger(__name__)

MAX_EXTRACTION_ATTEMPTS = 2
LEASE_SECONDS = 180

# Cô lập hàng đợi theo môi trường (`queued_prod` trên EC2 vs `queued_dev_<machine>` trên từng máy local):
# Ngăn tuyệt đối máy laptop của đồng đội (chạy `APP_ENV=development` với code cũ / model khác / thiếu Tesseract)
# hoặc server Render cũ (`queued`) tranh mất CV của nhau khi dùng chung Neon DB.
# Lưu ý: nếu chạy API và Worker ở 2 container tách biệt trong Docker Compose local, hãy set chung
# `WORKER_QUEUE_SCOPE` trong `.env`.
_GENERIC_DEV_HOSTS = frozenset({"", "localhost", "localhost.localdomain", "127.0.0.1", "app", "backend", "web", "api"})
_GENERIC_DEV_USERS = frozenset({"", "root", "app", "user", "ubuntu", "nobody", "daemon", "node", "python"})


def _read_machine_id() -> str:
    for path in (Path("/etc/machine-id"), Path("/var/lib/dbus/machine-id")):
        try:
            content = path.read_text(encoding="utf-8").strip()
            if content:
                return content
        except OSError:
            continue
    return ""


def _read_or_create_local_scope_salt() -> str:
    """Tạo/đọc salt ngẫu nhiên gắn với filesystem tạm của máy/container hiện tại.

    Đảm bảo 2 container dev dùng chung hostname/user mặc định (vd: `localhost:root`) không bị trùng
    queue scope, trong khi các tiến trình trên cùng 1 máy/container vẫn đọc cùng 1 scope ổn định.
    """
    salt_path = Path(tempfile.gettempdir()) / "screeningai_dev_worker_scope_id"
    try:
        if salt_path.exists():
            existing = salt_path.read_text(encoding="utf-8").strip()
            if len(existing) >= 8:
                return existing
        generated = uuid.uuid4().hex
        salt_path.write_text(generated, encoding="utf-8")
        return generated
    except OSError:
        return f"{uuid.getnode()}:{os.getcwd()}"


def _default_dev_machine_scope() -> str:
    hostname = socket.gethostname().strip().lower()
    try:
        username = getpass.getuser().strip().lower()
    except Exception:  # noqa: BLE001 — môi trường container không có entry /etc/passwd cho UID
        username = str(os.getuid()) if hasattr(os, "getuid") else "unknown"

    parts = [hostname, username, str(uuid.getnode())]
    machine_id = _read_machine_id()
    if machine_id:
        parts.append(machine_id)
    if hostname in _GENERIC_DEV_HOSTS or username in _GENERIC_DEV_USERS:
        parts.append(_read_or_create_local_scope_salt())

    identity = ":".join(parts).encode("utf-8", errors="ignore")
    digest = hashlib.sha256(identity).hexdigest()[:8]
    return f"dev_{digest}"


def resolve_queue_statuses() -> tuple[str, str]:
    settings = get_settings()
    raw_scope = (settings.worker_queue_scope or "").strip().lower()
    if not raw_scope:
        if settings.app_env == "production":
            raw_scope = "prod"
        elif settings.app_env == "test":
            raw_scope = "test"
        else:
            raw_scope = _default_dev_machine_scope()
    clean_scope = re.sub(r"[^a-z0-9_]", "", raw_scope)[:16] or "dev"
    return f"queued_{clean_scope}", f"processing_{clean_scope}"


def is_queued_status(status_val: str | None) -> bool:
    return bool(status_val and (status_val == "queued" or status_val.startswith("queued_")))


def is_processing_status(status_val: str | None) -> bool:
    return bool(status_val and (status_val == "processing" or status_val.startswith("processing_")))


def is_pending_status(status_val: str | None) -> bool:
    return is_queued_status(status_val) or is_processing_status(status_val)

_WAKE_EVENT: asyncio.Event | None = None
_WORKER_RAG_TTL_SECONDS = 300.0
_WORKER_RAG_CACHE: dict[tuple[str, str], tuple[float, list[Any]]] = {}


def wake_screening_worker() -> None:
    """Đánh thức ngay lập tức embedded worker (0ms) khi API vừa enqueue batch mới."""
    if _WAKE_EVENT is not None:
        _WAKE_EVENT.set()


async def _refresh_batch_progress(db: AsyncSession, batch_id: uuid.UUID) -> None:
    """Đồng bộ số lượng & trạng thái tổng của batch; khi tất cả item xong thì rerank & auto-propose."""
    # autoflush=False trên async_session_factory -> phải flush thay đổi của item hiện tại trước khi SELECT cột status
    await db.flush()
    batch = await db.get(CVExtractionBatch, batch_id, with_for_update=True)
    if batch is None:
        return

    item_rows = (
        await db.execute(
            select(CVExtractionItem.status, CVExtractionItem.screening_id).where(
                CVExtractionItem.batch_id == batch_id
            )
        )
    ).all()
    processed_count = sum(1 for st, _ in item_rows if st == "processed")
    duplicate_count = sum(1 for st, _ in item_rows if st == "duplicate")
    failed_count = sum(1 for st, _ in item_rows if st == "failed")
    pending_count = sum(1 for st, _ in item_rows if is_pending_status(st))

    batch.processed_count = processed_count
    batch.duplicate_count = duplicate_count
    batch.failed_count = failed_count

    if pending_count > 0:
        batch.status = "processing"
        return

    # Tất cả item trong batch đã về trạng thái kết thúc
    invalidate_campaign_cache(batch.job_id)
    from src.api.screenings import invalidate_screening_cache

    invalidate_screening_cache(batch.job_id)
    auto_shortlisted_count = 0
    if processed_count > 0:
        await rerank_campaign_screenings(db, batch.job_id)

        if batch.auto_shortlist and batch.uploaded_by_id:
            actor = await db.get(User, batch.uploaded_by_id)
            if actor is not None:
                screening_ids = [sid for st, sid in item_rows if st == "processed" and sid]
                if screening_ids:
                    screenings = list(
                        (await db.scalars(select(Screening).where(Screening.id.in_(screening_ids)))).all()
                    )
                    for scr in screenings:
                        if (
                            scr.knockout_passed
                            and bool((scr.flags or {}).get("batch_context_passed", True))
                            and not scr.is_rejected
                            and float(scr.overall_score) >= float(batch.min_shortlist_score)
                        ):
                            try:
                                await apply_propose_review(
                                    db,
                                    screening=scr,
                                    actor=actor,
                                    action=ProposeAction.PROPOSE_SHORTLIST,
                                    reason=f"Đề xuất tự động khi tải lên (điểm ≥ {batch.min_shortlist_score:g}).",
                                    is_auto=True,
                                )
                                auto_shortlisted_count += 1
                            except Exception as exc:  # noqa: BLE001
                                logger.warning("Auto-propose skipped for screening %s: %s", scr.id, exc)

    batch.auto_shortlisted_count = auto_shortlisted_count
    if processed_count == 0 and duplicate_count == 0 and failed_count > 0:
        batch.status = "failed"
    elif failed_count > 0:
        batch.status = "completed_with_errors"
    else:
        batch.status = "completed"


async def _claim_extraction_item_in_session(
    db: AsyncSession,
    *,
    batch_id: uuid.UUID | None = None,
) -> tuple[CVExtractionItem, CVExtractionBatch | None, str] | None:
    """Expire lease quá hạn (và đồng bộ lại batch tương ứng), sau đó claim 1 item bằng FOR UPDATE SKIP LOCKED."""
    now = utc_now()
    queued_st, processing_st = resolve_queue_statuses()

    # Đánh fail các item bị treo lease quá số lần thử tối đa bằng subquery FOR UPDATE SKIP LOCKED
    # để không bao giờ gây lock contention giữa nhiều worker chạy đồng thời.
    expired_ids_stmt = select(CVExtractionItem.id).where(
        CVExtractionItem.status == processing_st,
        CVExtractionItem.lease_until < now,
        CVExtractionItem.attempts >= MAX_EXTRACTION_ATTEMPTS,
    )
    if batch_id is not None:
        expired_ids_stmt = expired_ids_stmt.where(CVExtractionItem.batch_id == batch_id)
    expired_ids_subq = expired_ids_stmt.with_for_update(skip_locked=True).scalar_subquery()
    expired_res = await db.execute(
        update(CVExtractionItem)
        .where(CVExtractionItem.id.in_(expired_ids_subq))
        .values(
            status="failed",
            stage_label="Quá thời gian xử lý",
            error_code="EXTRACTION_LEASE_EXHAUSTED",
            error_message="Tiến trình trích xuất quá thời gian chờ. Vui lòng tải lại file này.",
            lease_token=None,
            lease_until=None,
        )
        .returning(CVExtractionItem.batch_id)
    )
    for affected_batch_id in set(expired_res.scalars().all()):
        await _refresh_batch_progress(db, affected_batch_id)

    item_stmt = select(CVExtractionItem).where(
        or_(
            CVExtractionItem.status == queued_st,
            and_(
                CVExtractionItem.status == processing_st,
                CVExtractionItem.lease_until < now,
            ),
        ),
        CVExtractionItem.attempts < MAX_EXTRACTION_ATTEMPTS,
    )
    if batch_id is not None:
        item_stmt = item_stmt.where(CVExtractionItem.batch_id == batch_id)

    item = (
        await db.scalars(
            item_stmt.order_by(CVExtractionItem.created_at, CVExtractionItem.id)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
    ).first()
    if item is None:
        return None

    token = uuid.uuid4().hex
    item.status = processing_st
    item.stage_label = "Đang phân tích & chấm điểm CV..."
    item.lease_token = token
    item.lease_until = now + timedelta(seconds=LEASE_SECONDS)
    item.attempts += 1

    batch = await db.get(CVExtractionBatch, item.batch_id)
    if batch is not None and batch.status == "queued":
        batch.status = "processing"

    return item, batch, token


async def claim_next_extraction_item(
    session_factory,
    *,
    batch_id: uuid.UUID | None = None,
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, str] | None:
    """Claim 1 CVExtractionItem đang queued bằng FOR UPDATE SKIP LOCKED."""
    async with session_factory() as db:
        res = await _claim_extraction_item_in_session(db, batch_id=batch_id)
        if res is None:
            await db.commit()
            return None
        item, _batch, token = res
        claimed = (item.id, item.batch_id, item.job_id, token)
        await db.commit()
        return claimed


async def _claim_and_load_extraction_item(
    session_factory,
    *,
    batch_id: uuid.UUID | None = None,
) -> dict[str, Any] | None:
    """Claim 1 CVExtractionItem bằng FOR UPDATE SKIP LOCKED và nạp luôn JD/Batch/Vocab trong cùng 1 session."""
    async with session_factory() as db:
        res = await _claim_extraction_item_in_session(db, batch_id=batch_id)
        if res is None:
            await db.commit()
            return None
        item, batch, token = res

        job = await db.get(JobDescription, item.job_id)
        vocab: list[Any] = []
        if job is not None and batch is not None:
            vocab, _ = await _load_skill_index(db)

        payload: dict[str, Any] = {
            "item_id": item.id,
            "batch_id": item.batch_id,
            "job_id": item.job_id,
            "token": token,
            "job": job,
            "batch_missing": batch is None,
            "filename": item.filename,
            "s3_key": item.s3_key or "",
            "file_hash": item.file_hash or "",
            "file_size": item.file_size_bytes,
            "mime_type": item.mime_type,
            "attachments_meta": list(item.attachments_meta or []),
            "uploaded_at": item.created_at,
            "uploaded_by_id": batch.uploaded_by_id if batch is not None else None,
            "batch_context": batch.batch_context if batch is not None else None,
            "batch_context_mode": (batch.batch_context_mode or "prefer") if batch is not None else "prefer",
            "vocab": vocab,
        }
        await db.commit()
        return payload


async def process_one_extraction_item(
    session_factory,
    *,
    storage: StorageService | None = None,
    batch_id: uuid.UUID | None = None,
) -> bool:
    """Xử lý trọn vẹn 1 CVExtractionItem ngoài luồng HTTP request. Trả về True nếu đã claim được 1 item."""
    claimed = await _claim_and_load_extraction_item(session_factory, batch_id=batch_id)
    if claimed is None:
        return False

    item_id: uuid.UUID = claimed["item_id"]
    item_batch_id: uuid.UUID = claimed["batch_id"]
    job_id: uuid.UUID = claimed["job_id"]
    token: str = claimed["token"]
    use_staged_cache = storage is None
    storage_svc = storage or get_storage_service()

    try:
        job = claimed["job"]
        if job is None or claimed["batch_missing"]:
            return True
        filename: str = claimed["filename"]
        s3_key: str = claimed["s3_key"]
        file_hash: str = claimed["file_hash"]
        file_size: int = claimed["file_size"]
        mime_type: str = claimed["mime_type"]
        attachments_meta: list[dict[str, Any]] = claimed["attachments_meta"]
        uploaded_by_id = claimed["uploaded_by_id"]
        batch_context = claimed["batch_context"]
        batch_context_mode: str = claimed["batch_context_mode"]
        uploaded_at = claimed["uploaded_at"]
        job_updated_tag = job.updated_at.isoformat() if getattr(job, "updated_at", None) else ""
        vocab = claimed["vocab"]

        async def _load_bytes(key: str) -> bytes:
            if use_staged_cache:
                cached = pop_staged_file_bytes(key)
                if cached is not None:
                    return cached
            return await storage_svc.download_file_bytes(key)

        # 2. Tải song song file gốc & chứng chỉ đính kèm (ưu tiên RAM cache nếu embedded worker)
        valid_att_metas = [att for att in attachments_meta if str(att.get("s3Key") or "")]
        download_results = await asyncio.gather(
            _load_bytes(s3_key),
            *(_load_bytes(str(att["s3Key"])) for att in valid_att_metas),
        )
        primary_bytes = download_results[0]
        matched_attachments: list[MatchedAttachment] = [
            MatchedAttachment(
                filename=str(att.get("fileName") or "attachment.pdf"),
                content=att_bytes,
                match_method=str(att.get("matchMethod") or "folder"),
                match_confidence=float(att.get("matchConfidence") or 1.0),
            )
            for att, att_bytes in zip(valid_att_metas, download_results[1:], strict=True)
        ]

        # 3. Parse CV + ẩn danh PII trong threadpool
        parsed_cv = await asyncio.to_thread(
            parse_cv_bundle,
            filename,
            primary_bytes,
            matched_attachments,
            known_skills=vocab,
            reference_date=uploaded_at,
        )

        # 3b + 4: Chạy song song (A) Redact/render PDF ẩn danh + upload R2 và (B) RAG preload + LLM chấm điểm
        # Vì evaluate_candidate chỉ cần `parsed_cv.anonymized_text`, toàn bộ thời gian PyMuPDF redact + upload R2 được giấu sau độ trễ LLM.
        from src.models.campaign_schemas import criteria_list
        from src.services.jd_rag_service import (
            build_structured_rag_query,
            infer_level,
            infer_role_family,
            retrieve_standard_jds,
        )
        from src.services.pdf_redactor import render_anonymized_text_to_pdf

        candidate_id = uuid.uuid4()
        is_pdf_resume = mime_type.lower() == "application/pdf" or filename.lower().endswith(".pdf")

        async def _redact_and_upload_safe() -> str | None:
            redacted_pdf_bytes: bytes | None = None
            if is_pdf_resume and not parsed_cv.ocr_used:
                try:
                    async with get_redaction_semaphore():
                        redacted_pdf_bytes = await asyncio.to_thread(
                            redact_pdf_pii,
                            primary_bytes,
                            parsed_cv.pii,
                            masked_code=parsed_cv.masked_code,
                        )
                except Exception as redact_exc:  # noqa: BLE001 — fallback sang render PDF ẩn danh từ text
                    logger.warning("PDF PII redaction skipped for '%s': %s", filename, redact_exc)

            if redacted_pdf_bytes is None:
                try:
                    async with get_redaction_semaphore():
                        redacted_pdf_bytes = await asyncio.to_thread(
                            render_anonymized_text_to_pdf,
                            parsed_cv.anonymized_text,
                            masked_code=parsed_cv.masked_code,
                        )
                except Exception as render_exc:  # noqa: BLE001
                    logger.warning("Anonymized PDF fallback render failed for '%s': %s", filename, render_exc)

            if not redacted_pdf_bytes:
                return None
            redacted_key = build_redacted_s3_key(job_id, candidate_id)
            try:
                await storage_svc.upload_file_at_key(redacted_pdf_bytes, redacted_key, "application/pdf")
                return redacted_key
            except StorageError as upload_exc:
                logger.warning("Failed to upload redacted PDF '%s': %s", redacted_key, upload_exc)
                return None

        redact_task = asyncio.create_task(_redact_and_upload_safe())
        try:
            criteria = job.parsed_criteria or {}
            rag_cache_key = (str(job_id), job_updated_tag)
            rag_matches = None
            if get_settings().app_env != "test":
                cached_rag = _WORKER_RAG_CACHE.get(rag_cache_key)
                if cached_rag is not None and time.monotonic() < cached_rag[0]:
                    rag_matches = list(cached_rag[1])

            if rag_matches is None:
                mandatory_skills = criteria_list(criteria, "mandatory_skills")
                scoring_mode_raw = str(criteria.get("scoring_mode") or "experienced").lower()
                domain_hint = str(criteria.get("domain") or job.department or "") or None
                role_family = infer_role_family(
                    job.title,
                    mandatory_skills=mandatory_skills,
                    domain=domain_hint,
                    scoring_mode=scoring_mode_raw,
                )
                level_hint = infer_level(
                    job.title,
                    scoring_mode=scoring_mode_raw,
                    experience_years_min=float(job.experience_years_min or 0.0) or None,
                    explicit_level=str(criteria.get("level") or "") or None,
                )
                rag_query = build_structured_rag_query(
                    job.title,
                    role_family=role_family,
                    level=level_hint,
                    mandatory_skills=mandatory_skills,
                    domain=domain_hint,
                )
                try:
                    async with session_factory() as rag_db:
                        rag_matches = await retrieve_standard_jds(
                            rag_query,
                            db=rag_db,
                            role_family=role_family,
                            level=level_hint,
                            domain=domain_hint,
                        )
                    if rag_matches is not None and get_settings().app_env != "test":
                        if len(_WORKER_RAG_CACHE) >= 64:
                            _WORKER_RAG_CACHE.clear()
                        _WORKER_RAG_CACHE[rag_cache_key] = (
                            time.monotonic() + _WORKER_RAG_TTL_SECONDS,
                            list(rag_matches),
                        )
                except Exception as rag_exc:  # noqa: BLE001 — không chặn chấm điểm nếu RAG tạm lỗi
                    logger.warning("Preload Standard JD RAG failed for job %s: %s", job_id, rag_exc)

            evaluation = await evaluate_candidate(
                parsed_cv,
                job,
                preloaded_rag_matches=rag_matches,
                batch_context=batch_context,
                batch_context_mode=batch_context_mode,
            )
            uploaded_redacted_key = await redact_task
        finally:
            if not redact_task.done():
                redact_task.cancel()
                try:
                    await redact_task
                except BaseException:  # noqa: BLE001
                    pass

        # 5. Lưu Candidate + Resume + ResumeAttachment + Screening vào PostgreSQL
        async with session_factory() as db:
            item = await db.get(CVExtractionItem, item_id, with_for_update=True)
            if item is None or not is_processing_status(item.status) or item.lease_token != token:
                return True

            candidate = Candidate(
                id=candidate_id,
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
            if uploaded_redacted_key:
                parsed_payload["redacted_s3_key"] = uploaded_redacted_key

            resume = Resume(
                candidate_id=candidate.id,
                original_filename=filename[-255:],
                storage_path=s3_key,
                file_hash=file_hash,
                file_size_bytes=file_size,
                mime_type=mime_type,
                ocr_raw_text=parsed_cv.raw_text,
                anonymized_text=parsed_cv.anonymized_text,
                parsed_data=parsed_payload,
                status=ResumeStatus.PARSED,
                token_usage=evaluation.token_usage,
                uploaded_by_id=uploaded_by_id,
            )
            db.add(resume)
            await db.flush()

            attachment_rows: list[ResumeAttachment] = []
            for att in attachments_meta:
                att_row = ResumeAttachment(
                    id=uuid.uuid4(),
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
                db.add(att_row)
                attachment_rows.append(att_row)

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
                        details={"job_id": str(job_id), "filename": "[PRIVATE]" if vault_mode() else filename},
                    )
                )

            initial_flags = dict(evaluation.flags)
            initial_flags.setdefault("hitl_status", HITLStatus.PENDING_REVIEW.value)
            cert_requirements = evaluate_certificate_requirements(
                criteria.get("certificates"),
                parsed_cv.certificate_checks,
                parsed_cv.anonymized_text.split("[ATTACHMENTS & CERTIFICATES]")[0],
                mentions=parsed_cv.certificate_mentions,
                links=parsed_cv.certificate_links,
            )
            initial_flags["certificate_requirements"] = cert_requirements
            initial_flags["certificate_issue"] = has_certificate_issue(
                parsed_payload.get("certificate_checks"),
                cert_requirements,
                parsed_payload.get("certificate_links"),
            )
            # Yêu cầu chứng chỉ bắt buộc chưa đạt → cảnh báo hồ sơ (module phỏng vấn sẽ sinh câu `document_clarification`)
            anomalies = list(initial_flags.get("anomalies") or [])
            for item_req in cert_requirements["items"]:
                if item_req["name"] in cert_requirements["mandatoryUnmet"] and item_req["status"] != "missing":
                    warning = f"Chứng chỉ trong CV ({item_req['name']}): {item_req['note']}"
                    if warning not in anomalies:
                        anomalies.append(warning)
            initial_flags["anomalies"] = anomalies
            screening = Screening(
                job_id=job_id,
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
                flags=initial_flags,
                is_shortlisted=False,
                is_rejected=evaluation.is_rejected,
            )
            db.add(screening)
            await db.flush()

            await protect_candidate(db, candidate, is_new=True)
            await protect_resume(db, resume, attachment_rows, is_new=True)

            item.status = "processed"
            item.stage_label = "Hoàn tất"
            item.screening_id = screening.id
            item.masked_code = candidate.masked_code
            item.overall_score = float(evaluation.overall_score)
            item.verdict = evaluation.verdict.value
            item.knockout_passed = evaluation.knockout_passed
            item.is_shortlisted = False
            item.error_code = None
            item.error_message = None
            item.lease_token = None
            item.lease_until = None

            await _refresh_batch_progress(db, item_batch_id)
            await db.commit()
            invalidate_campaign_cache(job_id)
            from src.api.screenings import invalidate_screening_cache

            invalidate_screening_cache(job_id)

    except (CVParseError, StorageError) as exc:
        logger.warning("Extraction item %s failed (%s): %s", item_id, exc.code, exc.message)
        await _mark_item_failed(session_factory, item_id, item_batch_id, token, exc.code, exc.message)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected error processing extraction item %s", item_id)
        await _mark_item_failed(
            session_factory,
            item_id,
            item_batch_id,
            token,
            "CV_PROCESSING_ERROR",
            f"Lỗi xử lý CV: {exc}",
        )

    return True


async def _mark_item_failed(
    session_factory,
    item_id: uuid.UUID,
    batch_id: uuid.UUID,
    token: str,
    error_code: str,
    error_message: str,
) -> None:
    async with session_factory() as db:
        item = await db.get(CVExtractionItem, item_id, with_for_update=True)
        if item is not None and item.lease_token == token:
            item.status = "failed"
            item.stage_label = "Thất bại"
            item.error_code = error_code
            item.error_message = error_message[:1000]
            item.lease_token = None
            item.lease_until = None
            await _refresh_batch_progress(db, batch_id)
            await db.commit()


async def run_screening_worker_loop(
    session_factory,
    *,
    stop_event: asyncio.Event | None = None,
    poll_seconds: float | None = None,
    concurrency: int | None = None,
) -> None:
    """Vòng lặp worker bất đồng bộ xử lý song song tối đa `concurrency` CV cùng lúc."""
    global _WAKE_EVENT
    settings = get_settings()
    interval = poll_seconds if poll_seconds is not None else settings.screening_worker_poll_seconds
    max_workers = max(1, concurrency if concurrency is not None else settings.cv_parse_concurrency)
    active_tasks: set[asyncio.Task[bool]] = set()
    wake_event = asyncio.Event()
    _WAKE_EVENT = wake_event
    idle_wait = max(1.0, float(interval))
    read_factory = async_read_session_factory if session_factory is async_session_factory else session_factory

    logger.info("CV Extraction Background Worker started (concurrency=%d, poll=%.1fs)", max_workers, interval)

    try:
        while stop_event is None or not stop_event.is_set():
            wake_event.clear()
            try:
                # Thu hồi các task đã xong
                done_now = {t for t in active_tasks if t.done()}
                for t in done_now:
                    active_tasks.discard(t)
                    if not t.cancelled() and t.exception() is not None:
                        logger.error("Extraction worker task raised error: %s", t.exception())

                # Kiểm tra nhanh xem còn item nào đang chờ trong đúng scope của worker hiện tại không
                queued_count = 0
                if len(active_tasks) < max_workers:
                    queued_st, processing_st = resolve_queue_statuses()
                    async with read_factory() as db:
                        now = utc_now()
                        queued_count = len(
                            (
                                await db.scalars(
                                    select(CVExtractionItem.id)
                                    .where(
                                        or_(
                                            CVExtractionItem.status == queued_st,
                                            and_(
                                                CVExtractionItem.status == processing_st,
                                                CVExtractionItem.lease_until < now,
                                            ),
                                        ),
                                        CVExtractionItem.attempts < MAX_EXTRACTION_ATTEMPTS,
                                    )
                                    .limit(max_workers - len(active_tasks))
                                )
                            ).all()
                        )
                    for _ in range(queued_count):
                        active_tasks.add(asyncio.create_task(process_one_extraction_item(session_factory)))

                if active_tasks:
                    idle_wait = max(1.0, float(interval))
                    if len(active_tasks) < max_workers:
                        # Lắng nghe thêm wake_event để batch mới tới khi worker rảnh 1 phần được nhận ngay (0ms)
                        wait_helpers: list[asyncio.Task[Any]] = [asyncio.create_task(wake_event.wait())]
                        if stop_event is not None:
                            wait_helpers.append(asyncio.create_task(stop_event.wait()))
                        try:
                            await asyncio.wait(
                                [*active_tasks, *wait_helpers],
                                timeout=interval,
                                return_when=asyncio.FIRST_COMPLETED,
                            )
                        finally:
                            for w in wait_helpers:
                                if not w.done():
                                    w.cancel()
                            await asyncio.gather(*wait_helpers, return_exceptions=True)
                    else:
                        await asyncio.wait(active_tasks, timeout=interval, return_when=asyncio.FIRST_COMPLETED)
                else:
                    waiters: list[asyncio.Task[Any]] = [asyncio.create_task(wake_event.wait())]
                    if stop_event is not None:
                        waiters.append(asyncio.create_task(stop_event.wait()))
                    try:
                        done_waiters, _ = await asyncio.wait(
                            waiters,
                            timeout=idle_wait,
                            return_when=asyncio.FIRST_COMPLETED,
                        )
                    finally:
                        for w in waiters:
                            if not w.done():
                                w.cancel()
                        await asyncio.gather(*waiters, return_exceptions=True)
                    if wake_event.is_set():
                        idle_wait = max(1.0, float(interval))
                    elif not done_waiters:
                        idle_wait = min(30.0, idle_wait * 2.0)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                logger.exception("Screening worker loop error; retrying in %.1fs", interval)
                await asyncio.sleep(interval)
    finally:
        if _WAKE_EVENT is wake_event:
            _WAKE_EVENT = None
        for task in active_tasks:
            task.cancel()
        if active_tasks:
            await asyncio.gather(*active_tasks, return_exceptions=True)
        logger.info("CV Extraction Background Worker stopped.")
