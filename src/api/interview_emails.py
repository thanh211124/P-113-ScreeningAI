"""API routes for Interview Slots, Email Drafts (HITL Outbox) & Email Templates."""

from __future__ import annotations

import io
import re
import time
import uuid
import xml.etree.ElementTree as ET
import zipfile
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.db.session import get_db, get_read_db
from src.models.base import utc_now
from src.models.interview_email import EmailDraft, EmailSendLog, EmailTemplate, InterviewSlot
from src.models.job import JobDescription
from src.models.screening import Screening, ScreeningStage
from src.models.user import User
from src.schemas.interview_email import (
    ApplyTemplateRequest,
    DetectedPiiOut,
    DetectedVarOut,
    EmailDraftCreate,
    EmailDraftOut,
    EmailDraftPatch,
    EmailSendResultOut,
    EmailTemplateCreateRequest,
    EmailTemplateOut,
    EmailTemplatePreviewOut,
    EmailTemplateReviewRequest,
    InterviewerOptionOut,
    InterviewSlotCreate,
    InterviewSlotOut,
    ResolveUnknownRequest,
    SaveAsTemplateRequest,
    SendDraftRequest,
    StatelessSendRequest,
    TemplateUploadParseOut,
    UndoTemplateRequest,
    ValidationIssueOut,
)
from src.security.dependencies import get_current_user
from src.services.hitl_service import HITLStatus, derive_hitl_status, user_role_str
from src.services.interview_email_service import (
    BUILTIN_SYSTEM_TEMPLATES,
    _pick_default_template,
    build_smtp_email_message,
    build_template_variables,
    builtin_templates_ready,
    check_hr_access,
    check_template_safe_for_save,
    ensure_builtin_templates,
    evaluate_draft,
    mask_email,
    reset_builtin_templates_flag,
    send_email_with_retry,
    send_interview_draft,
    validate_email_address,
)
from src.services.interview_errors import InterviewError
from src.services.interview_time_validator import (
    format_interview_date,
    format_interview_time_range,
    load_schedule_config,
)
from src.services.template_vars import render_email_template

router = APIRouter(tags=["Interview Email Drafts"])
DB = Annotated[AsyncSession, Depends(get_db)]
ReadDB = Annotated[AsyncSession, Depends(get_read_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]

_EMAIL_TEMPLATE_CACHE_TTL_SECONDS = 30.0
_EMAIL_TEMPLATE_CACHE: dict[tuple[str, str, str, str, str], tuple[float, list[EmailTemplateOut]]] = {}
_INTERVIEWER_CACHE_TTL_SECONDS = 60.0
_INTERVIEWER_CACHE: tuple[float, list[InterviewerOptionOut]] | None = None


def invalidate_email_template_cache() -> None:
    _EMAIL_TEMPLATE_CACHE.clear()


def invalidate_interviewer_cache() -> None:
    global _INTERVIEWER_CACHE
    _INTERVIEWER_CACHE = None


def invalidate_interview_email_caches() -> None:
    invalidate_email_template_cache()
    invalidate_interviewer_cache()


def _to_slot_out(slot: InterviewSlot) -> InterviewSlotOut:
    return InterviewSlotOut(
        id=str(slot.id),
        screening_id=str(slot.screening_id),
        round_name=slot.round_name,
        start_utc=slot.start_utc,
        end_utc=slot.end_utc,
        tz=slot.tz,
        mode="offline" if slot.mode == "offline" else "online",
        location_or_link=slot.location_or_link,
        room_name=slot.room_name,
        interviewer_ids=list(slot.interviewer_ids or []),
        interviewer_names=list(slot.interviewer_names or []),
        ics_uid=slot.ics_uid,
        ics_sequence=slot.ics_sequence,
        status=slot.status,
    )


async def _load_slot_context(
    db: AsyncSession, slot_id: uuid.UUID
) -> tuple[InterviewSlot, Screening, JobDescription]:
    slot = await db.get(InterviewSlot, slot_id)
    if slot is None:
        raise InterviewError(404, "INTERVIEW_SLOT_NOT_FOUND", "Không tìm thấy lịch phỏng vấn.")
    screening = await db.get(Screening, slot.screening_id)
    if screening is None:
        raise InterviewError(404, "SCREENING_NOT_FOUND", "Không tìm thấy hồ sơ sàng lọc.")
    job = await db.get(JobDescription, screening.job_id)
    if job is None:
        raise InterviewError(404, "CAMPAIGN_NOT_FOUND", "Không tìm thấy đợt tuyển dụng.")
    return slot, screening, job


async def _load_draft_context(
    db: AsyncSession, draft_id: uuid.UUID
) -> tuple[EmailDraft, InterviewSlot, Screening, JobDescription]:
    draft = await db.get(EmailDraft, draft_id)
    if draft is None:
        raise InterviewError(404, "EMAIL_DRAFT_NOT_FOUND", "Không tìm thấy bản nháp email.")
    slot, screening, job = await _load_slot_context(db, draft.interview_id)
    return draft, slot, screening, job


async def _build_draft_out(
    db: AsyncSession,
    *,
    draft: EmailDraft,
    slot: InterviewSlot,
    screening: Screening,
    job: JobDescription,
    user: User,
) -> EmailDraftOut:
    rendered, issues, cand_email, cand_name, time_range, deadline = await evaluate_draft(
        db,
        draft=draft,
        slot=slot,
        screening=screening,
        job=job,
        hr_user=user,
        now=utc_now(),
    )
    latest_ver: int | None = None
    if draft.source_template_id:
        tpl = await db.get(EmailTemplate, draft.source_template_id)
        if tpl:
            latest = (
                await db.scalars(
                    select(EmailTemplate)
                    .where(EmailTemplate.code == tpl.code)
                    .order_by(EmailTemplate.version.desc())
                    .limit(1)
                )
            ).first()
            latest_ver = latest.version if latest else tpl.version

    last_log = (
        await db.scalars(
            select(EmailSendLog)
            .where(EmailSendLog.draft_id == draft.id)
            .order_by(EmailSendLog.sent_at.desc())
            .limit(1)
        )
    ).first()

    has_errors = any(i.level == "ERROR" for i in issues)
    return EmailDraftOut(
        id=str(draft.id),
        candidate_id=str(draft.candidate_id),
        screening_id=str(draft.screening_id),
        interview_id=str(draft.interview_id),
        source_template_id=str(draft.source_template_id) if draft.source_template_id else None,
        source_template_version=draft.source_template_version,
        latest_template_version=latest_ver,
        subject_tpl=draft.subject_tpl,
        body_tpl=draft.body_tpl,
        rendered_subject=rendered.subject,
        rendered_body_text=rendered.body_text,
        rendered_body_html=rendered.body_html,
        version=draft.version,
        status=draft.status,  # type: ignore[arg-type]
        issues=[
            ValidationIssueOut(
                code=i.code,
                level=i.level,
                message=i.message,
                field=i.field,
                requires_ack=i.requires_ack,
            )
            for i in issues
        ],
        can_send=(not has_errors) and draft.status in ("draft", "failed"),
        has_undo=bool(draft.history_json),
        masked_to_email=mask_email(cand_email),
        candidate_name=cand_name,
        formatted_time_range=time_range,
        formatted_deadline=deadline,
        cc_emails=list(draft.cc_emails or []),
        override_reason=draft.override_reason,
        slot=_to_slot_out(slot),
        last_send_error=last_log.error if last_log and last_log.status == "failed" else None,
        sent_at=last_log.sent_at if last_log and last_log.status == "sent" else None,
    )


@router.get("/screenings/{screening_id}/interview-slots", response_model=list[InterviewSlotOut])
async def list_interview_slots(screening_id: uuid.UUID, user: CurrentUser, db: ReadDB) -> list[InterviewSlotOut]:
    check_hr_access(user)
    rows = (
        await db.scalars(
            select(InterviewSlot)
            .where(InterviewSlot.screening_id == screening_id)
            .order_by(InterviewSlot.created_at.desc())
        )
    ).all()
    return [_to_slot_out(r) for r in rows]


@router.post("/screenings/{screening_id}/interview-slots", response_model=InterviewSlotOut, status_code=status.HTTP_201_CREATED)
async def create_interview_slot(
    screening_id: uuid.UUID,
    payload: InterviewSlotCreate,
    user: CurrentUser,
    db: DB,
) -> InterviewSlotOut:
    check_hr_access(user)
    screening = await db.get(Screening, screening_id)
    if screening is None:
        raise InterviewError(404, "SCREENING_NOT_FOUND", "Không tìm thấy hồ sơ sàng lọc.")
    if derive_hitl_status(screening) != HITLStatus.FINAL_SHORTLISTED:
        raise InterviewError(403, "NOT_FINAL_SHORTLISTED", "Chỉ tạo lịch phỏng vấn cho ứng viên đã chốt Shortlist.")

    slot = InterviewSlot(
        id=uuid.uuid4(),
        screening_id=screening.id,
        round_name=payload.round_name,
        start_utc=payload.start_utc,
        end_utc=payload.end_utc,
        tz=payload.tz,
        mode=payload.mode,
        location_or_link=payload.location_or_link.strip(),
        room_name=payload.room_name.strip() if payload.room_name else None,
        interviewer_ids=payload.interviewer_ids,
        interviewer_names=payload.interviewer_names,
        created_by_id=user.id,
    )
    db.add(slot)
    await db.commit()
    await db.refresh(slot)
    return _to_slot_out(slot)


@router.post("/interviews/{interview_id}/email-drafts", response_model=EmailDraftOut, status_code=status.HTTP_201_CREATED)
async def create_email_draft(
    interview_id: uuid.UUID,
    user: CurrentUser,
    db: DB,
    payload: EmailDraftCreate | None = None,
) -> EmailDraftOut:
    check_hr_access(user)
    slot, screening, job = await _load_slot_context(db, interview_id)
    if derive_hitl_status(screening) != HITLStatus.FINAL_SHORTLISTED:
        raise InterviewError(403, "NOT_FINAL_SHORTLISTED", "Chỉ soạn email mời cho ứng viên đã chốt Shortlist.")

    templates = await ensure_builtin_templates(db)
    tpl: EmailTemplate | None = None
    if payload and payload.template_id:
        tpl = await db.get(EmailTemplate, uuid.UUID(payload.template_id))
        if tpl is None:
            raise InterviewError(404, "TEMPLATE_NOT_FOUND", "Không tìm thấy mail mẫu.")
    if tpl is None:
        tpl = _pick_default_template(templates, round_name=slot.round_name, mode=slot.mode)

    draft = EmailDraft(
        id=uuid.uuid4(),
        candidate_id=screening.candidate_id,
        screening_id=screening.id,
        interview_id=slot.id,
        source_template_id=tpl.id,
        source_template_version=tpl.version,
        subject_tpl=tpl.subject_tpl,
        body_tpl=tpl.body_tpl,
        version=1,
        status="draft",
        cc_emails=payload.cc_emails if payload else [],
        created_by=user.id,
    )
    db.add(draft)
    await db.flush()
    out = await _build_draft_out(db, draft=draft, slot=slot, screening=screening, job=job, user=user)
    await db.commit()
    return out


@router.post("/email-drafts/send-stateless", response_model=EmailSendResultOut)
async def send_stateless_interview_email(
    payload: StatelessSendRequest,
    user: CurrentUser,
) -> EmailSendResultOut:
    """Send an interview invitation email directly via SMTP without any database access."""
    import html as html_lib

    from src.services.ics_builder import build_interview_ics

    check_hr_access(user)

    if payload.test_to_self:
        to_email = user.email
    elif payload.override_candidate_email:
        to_email = payload.override_candidate_email.strip()
    else:
        to_email = (payload.to_email or "").strip()

    if not validate_email_address(to_email):
        raise InterviewError(422, "INVALID_EMAIL", "Địa chỉ email người nhận không hợp lệ.", field="selectedCandidateEmail")

    valid_ccs = [c.strip() for c in payload.cc_emails if c.strip() and validate_email_address(c.strip())]
    settings = get_settings()
    if not settings.smtp_host:
        raise InterviewError(
            503,
            "SMTP_NOT_CONFIGURED",
            "Máy chủ chưa cấu hình SMTP (SMTP_HOST) nên chưa gửi được email thực tế.",
        )

    safe_subject = re.sub(r"[\r\n]+", " ", payload.subject).strip()
    if payload.test_to_self:
        safe_subject = f"[GỬI THỬ] {safe_subject}"
    body_text = payload.body_text.strip()
    body_html = "<br>".join(html_lib.escape(line) for line in body_text.splitlines())

    ics_bytes = build_interview_ics(
        uid=f"p113-{uuid.uuid4()}@screeningai.local",
        sequence=0,
        method="REQUEST",
        summary=safe_subject,
        description=body_text,
        location=payload.location_or_link,
        start=payload.start_utc,
        end=payload.end_utc,
        dtstamp=utc_now(),
        organizer_email=settings.smtp_from_email or user.email,
        organizer_name=user.full_name or settings.smtp_from_name or "ScreeningAI HR",
        attendee_email=to_email,
        tz_name=payload.tz,
    )
    msg = build_smtp_email_message(
        from_email=settings.smtp_from_email or user.email,
        from_name=settings.smtp_from_name or "ScreeningAI HR",
        to_email=to_email,
        cc_emails=[] if payload.test_to_self else valid_ccs,
        reply_to=user.email,
        subject=safe_subject,
        body_text=body_text,
        body_html=body_html,
        ics_bytes=ics_bytes,
    )
    idempotency_key = f"stateless-{payload.screening_id}-{uuid.uuid4().hex[:8]}"
    try:
        provider_id = await send_email_with_retry(msg)
        return EmailSendResultOut(
            draft_id=f"local-{payload.screening_id}",
            status="sent",
            idempotency_key=idempotency_key,
            provider_message_id=provider_id,
            sent_at=utc_now(),
        )
    except Exception as exc:
        return EmailSendResultOut(
            draft_id=f"local-{payload.screening_id}",
            status="failed",
            idempotency_key=idempotency_key,
            error=str(exc),
        )


@router.get("/email-drafts/{draft_id}", response_model=EmailDraftOut)
async def get_email_draft(draft_id: uuid.UUID, user: CurrentUser, db: DB) -> EmailDraftOut:
    check_hr_access(user)
    draft, slot, screening, job = await _load_draft_context(db, draft_id)
    out = await _build_draft_out(db, draft=draft, slot=slot, screening=screening, job=job, user=user)
    await db.commit()
    return out


@router.patch("/email-drafts/{draft_id}", response_model=EmailDraftOut)
async def patch_email_draft(
    draft_id: uuid.UUID,
    payload: EmailDraftPatch,
    user: CurrentUser,
    db: DB,
) -> EmailDraftOut:
    check_hr_access(user)
    draft, slot, screening, job = await _load_draft_context(db, draft_id)
    if draft.status == "sent":
        raise InterviewError(409, "EMAIL_ALREADY_SENT", "Email đã gửi chỉ đọc; hãy tạo bản Cập nhật lịch.")
    if payload.version != draft.version:
        raise InterviewError(409, "VERSION_CONFLICT", "Bản nháp vừa được cập nhật ở phiên khác. Vui lòng tải lại.")

    if payload.subject_tpl is not None:
        draft.subject_tpl = payload.subject_tpl
    if payload.body_tpl is not None:
        draft.body_tpl = payload.body_tpl
    if payload.override_reason is not None:
        draft.override_reason = payload.override_reason
    if payload.cc_emails is not None:
        draft.cc_emails = payload.cc_emails
    if payload.selected_candidate_email is not None:
        draft.selected_candidate_email = payload.selected_candidate_email
    draft.version += 1

    out = await _build_draft_out(db, draft=draft, slot=slot, screening=screening, job=job, user=user)
    await db.commit()
    return out


@router.post("/email-drafts/{draft_id}/preview-send", response_model=EmailSendResultOut)
async def preview_send_draft(draft_id: uuid.UUID, user: CurrentUser, db: DB) -> EmailSendResultOut:
    """Gửi thử email tới chính HR đang thao tác (không đổi trạng thái draft)."""
    check_hr_access(user)
    settings = get_settings()
    draft, slot, screening, job = await _load_draft_context(db, draft_id)
    rendered, issues, _, _, _, _ = await evaluate_draft(
        db,
        draft=draft,
        slot=slot,
        screening=screening,
        job=job,
        hr_user=user,
        now=utc_now(),
    )
    errors = [i for i in issues if i.level == "ERROR"]
    if errors:
        raise InterviewError(422, errors[0].code, errors[0].message)

    msg = build_smtp_email_message(
        subject=f"[TEST] {rendered.subject}",
        body_text=rendered.body_text,
        body_html=rendered.body_html,
        from_email=settings.smtp_from_email,
        from_name=settings.smtp_from_name,
        to_email=user.email,
        reply_to=user.email,
    )
    provider_id = await send_email_with_retry(msg, max_attempts=1)
    await db.commit()
    return EmailSendResultOut(
        draft_id=str(draft.id),
        status="sent",
        idempotency_key=f"preview:{draft.id}:{uuid.uuid4().hex[:8]}",
        provider_message_id=provider_id,
        sent_at=utc_now(),
    )


@router.post("/email-drafts/{draft_id}/send", response_model=EmailSendResultOut)
async def send_draft_endpoint(
    draft_id: uuid.UUID,
    payload: SendDraftRequest,
    user: CurrentUser,
    db: DB,
) -> EmailSendResultOut:
    check_hr_access(user)
    draft, slot, screening, job = await _load_draft_context(db, draft_id)
    if payload.version != draft.version:
        raise InterviewError(409, "VERSION_CONFLICT", "Bản nháp đã thay đổi, vui lòng tải lại trước khi gửi.")

    _, log_row = await send_interview_draft(
        db,
        draft=draft,
        slot=slot,
        screening=screening,
        job=job,
        hr_user=user,
        now=utc_now(),
        acknowledged_issue_codes=payload.acknowledged_issue_codes,
        override_reason=payload.override_reason,
    )
    await db.commit()
    return EmailSendResultOut(
        draft_id=str(draft.id),
        status="sent" if log_row.status == "sent" else "failed",
        idempotency_key=log_row.idempotency_key,
        provider_message_id=log_row.provider_message_id,
        sent_at=log_row.sent_at,
        error=log_row.error,
    )


@router.post("/email-drafts/{draft_id}/resolve-unknown", response_model=EmailDraftOut)
async def resolve_unknown_draft(
    draft_id: uuid.UUID,
    payload: ResolveUnknownRequest,
    user: CurrentUser,
    db: DB,
) -> EmailDraftOut:
    check_hr_access(user)
    draft, slot, screening, job = await _load_draft_context(db, draft_id)
    if draft.status != "unknown":
        raise InterviewError(409, "DRAFT_NOT_UNKNOWN", "Chỉ xử lý thủ công khi bản nháp ở trạng thái UNKNOWN.")
    if payload.outcome == "SENT":
        draft.status = "sent"
        screening.stage = ScreeningStage.INTERVIEW_SCHEDULED
    else:
        draft.status = "draft"
        draft.version += 1
    draft.override_reason = payload.note
    out = await _build_draft_out(db, draft=draft, slot=slot, screening=screening, job=job, user=user)
    await db.commit()
    return out


@router.get("/email-templates", response_model=list[EmailTemplateOut])
async def list_email_templates(
    user: CurrentUser,
    db: ReadDB,
    round: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    locale: str | None = Query(default=None),
    scope: str | None = Query(default=None),
) -> list[EmailTemplateOut]:
    check_hr_access(user)
    settings = get_settings()
    role_str = user_role_str(user)
    cache_key = (
        "admin" if role_str == "admin" else str(user.id),
        scope or "",
        round or "",
        mode or "",
        locale or "",
    )
    now_mono = time.monotonic()
    if settings.app_env != "test":
        cached = _EMAIL_TEMPLATE_CACHE.get(cache_key)
        if cached is not None and now_mono < cached[0]:
            return cached[1]

    try:
        if not builtin_templates_ready():
            await ensure_builtin_templates(db)
            if db.in_transaction():
                await db.commit()
        rows = (await db.scalars(select(EmailTemplate).order_by(EmailTemplate.scope.asc(), EmailTemplate.version.desc()))).all()
    except ProgrammingError:
        reset_builtin_templates_flag()
        if db.in_transaction():
            await db.rollback()
        if scope == "pending":
            return []
        out_fallback: list[EmailTemplateOut] = []
        for idx, spec in enumerate(BUILTIN_SYSTEM_TEMPLATES, start=1):
            if scope and scope != "system":
                continue
            if round and spec.round != round:
                continue
            if mode and spec.mode != mode:
                continue
            if locale and spec.locale != locale:
                continue
            rec = (not mode or spec.mode == mode) and (not round or spec.round == round) and "RESCHEDULE" not in spec.code
            out_fallback.append(
                EmailTemplateOut(
                    id=f"builtin-{idx}-{spec.code.lower()}",
                    code=spec.code,
                    name=spec.name,
                    round=spec.round,
                    mode=spec.mode,
                    locale=spec.locale,
                    subject_tpl=spec.subject_tpl,
                    body_tpl=spec.body_tpl,
                    scope="system",
                    owner_id=None,
                    owner_name="Hệ thống",
                    version=1,
                    parent_template_id=None,
                    status="active",
                    recommended=rec,
                    is_system=True,
                )
            )
        return out_fallback
    owner_ids = {r.owner_id for r in rows if r.owner_id is not None}
    owner_names: dict[uuid.UUID, str] = {}
    if owner_ids:
        u_rows = (await db.execute(select(User.id, User.full_name).where(User.id.in_(owner_ids)))).all()
        owner_names = {uid: uname for uid, uname in u_rows}

    out: list[EmailTemplateOut] = []
    for row in rows:
        if scope == "pending":
            if row.status != "pending_approval":
                continue
        else:
            if row.status == "pending_approval" and row.owner_id != user.id:
                continue
            if row.scope == "personal" and row.owner_id != user.id and user_role_str(user) != "admin":
                continue
            if scope and row.scope != scope:
                continue
        if round and row.round != round:
            continue
        if mode and row.mode != mode:
            continue
        if locale and row.locale != locale:
            continue
        rec = row.status == "active" and (not mode or row.mode == mode) and (not round or row.round == round) and "RESCHEDULE" not in row.code
        out.append(
            EmailTemplateOut(
                id=str(row.id),
                code=row.code,
                name=row.name,
                round=row.round,
                mode=row.mode,
                locale=row.locale,
                subject_tpl=row.subject_tpl,
                body_tpl=row.body_tpl,
                scope=row.scope,
                owner_id=str(row.owner_id) if row.owner_id else None,
                owner_name=owner_names.get(row.owner_id) if row.owner_id else None,
                version=row.version,
                parent_template_id=str(row.parent_template_id) if row.parent_template_id else None,
                status=row.status,
                recommended=rec,
                is_system=(row.scope == "system"),
            )
        )
    if settings.app_env != "test":
        if len(_EMAIL_TEMPLATE_CACHE) >= 64:
            _EMAIL_TEMPLATE_CACHE.clear()
        _EMAIL_TEMPLATE_CACHE[cache_key] = (time.monotonic() + _EMAIL_TEMPLATE_CACHE_TTL_SECONDS, out)
    return out


@router.get("/email-templates/{template_id}/preview", response_model=EmailTemplatePreviewOut)
async def preview_email_template(
    template_id: uuid.UUID,
    interview_id: Annotated[uuid.UUID, Query()],
    user: CurrentUser,
    db: DB,
) -> EmailTemplatePreviewOut:
    check_hr_access(user)
    tpl = await db.get(EmailTemplate, template_id)
    if tpl is None:
        raise InterviewError(404, "TEMPLATE_NOT_FOUND", "Không tìm thấy mail mẫu.")
    slot, screening, job = await _load_slot_context(db, interview_id)
    settings = get_settings()
    cfg = load_schedule_config(settings.email_schedule_config_path)

    from src.services.interview_time_validator import compute_response_deadline, format_datetime_short
    from src.services.pii_vault import access_contact

    contact, _ = await access_contact(db, screening, user, reason="preview_email_template", channel="email_template")
    now = utc_now()
    deadline = compute_response_deadline(now, slot.start_utc, cfg)
    variables = build_template_variables(
        candidate_name=str(contact.get("full_name") or screening.masked_code),
        company_name=settings.company_name,
        position_title=job.title,
        slot=slot,
        formatted_time_range=format_interview_time_range(slot.start_utc, slot.end_utc, slot.tz),
        formatted_date=format_interview_date(slot.start_utc, slot.tz),
        formatted_deadline=format_datetime_short(deadline, cfg.timezone),
        hr_user=user,
    )
    rendered = render_email_template(
        subject_tpl=tpl.subject_tpl,
        body_tpl=tpl.body_tpl,
        variables=variables,
        mode="offline" if slot.mode == "offline" else "online",
    )
    await db.commit()
    return EmailTemplatePreviewOut(
        template_id=str(tpl.id),
        subject=rendered.subject,
        body_text=rendered.body_text,
        body_html=rendered.body_html,
        issues=[
            ValidationIssueOut(
                code=i.code,
                level=i.level,
                message=i.message,
                field=i.field,
                requires_ack=i.requires_ack,
            )
            for i in rendered.issues
        ],
    )


@router.post("/email-drafts/{draft_id}/apply-template", response_model=EmailDraftOut)
async def apply_template_to_draft(
    draft_id: uuid.UUID,
    payload: ApplyTemplateRequest,
    user: CurrentUser,
    db: DB,
) -> EmailDraftOut:
    check_hr_access(user)
    draft, slot, screening, job = await _load_draft_context(db, draft_id)
    if draft.status == "sent":
        raise InterviewError(409, "EMAIL_ALREADY_SENT", "Không thể áp dụng mẫu cho email đã gửi.")
    if payload.version != draft.version:
        raise InterviewError(409, "VERSION_CONFLICT", "Bản nháp vừa thay đổi ở phiên khác.")

    tpl = await db.get(EmailTemplate, uuid.UUID(payload.template_id))
    if tpl is None:
        raise InterviewError(404, "TEMPLATE_NOT_FOUND", "Không tìm thấy mail mẫu.")

    history = list(draft.history_json or [])
    history.append(
        {
            "source_template_id": str(draft.source_template_id) if draft.source_template_id else None,
            "source_template_version": draft.source_template_version,
            "subject_tpl": draft.subject_tpl,
            "body_tpl": draft.body_tpl,
        }
    )
    draft.history_json = history[-10:]
    draft.source_template_id = tpl.id
    draft.source_template_version = tpl.version
    draft.subject_tpl = tpl.subject_tpl
    if payload.mode == "replace_all":
        draft.body_tpl = tpl.body_tpl
    draft.version += 1

    out = await _build_draft_out(db, draft=draft, slot=slot, screening=screening, job=job, user=user)
    await db.commit()
    return out


@router.post("/email-drafts/{draft_id}/undo-template", response_model=EmailDraftOut)
async def undo_template_on_draft(
    draft_id: uuid.UUID,
    payload: UndoTemplateRequest,
    user: CurrentUser,
    db: DB,
) -> EmailDraftOut:
    check_hr_access(user)
    draft, slot, screening, job = await _load_draft_context(db, draft_id)
    if payload.version != draft.version:
        raise InterviewError(409, "VERSION_CONFLICT", "Bản nháp vừa thay đổi ở phiên khác.")
    history = list(draft.history_json or [])
    if not history:
        raise InterviewError(409, "NOTHING_TO_UNDO", "Không có lịch sử mẫu trước đó để hoàn tác.")

    prev = history.pop()
    draft.history_json = history
    draft.subject_tpl = str(prev["subject_tpl"])
    draft.body_tpl = str(prev["body_tpl"])
    draft.source_template_id = uuid.UUID(prev["source_template_id"]) if prev.get("source_template_id") else None
    draft.source_template_version = int(prev.get("source_template_version", 1))
    draft.version += 1

    out = await _build_draft_out(db, draft=draft, slot=slot, screening=screening, job=job, user=user)
    await db.commit()
    return out


@router.post("/email-drafts/{draft_id}/save-as-template", response_model=EmailTemplateOut, status_code=status.HTTP_201_CREATED)
async def save_draft_as_template(
    draft_id: uuid.UUID,
    payload: SaveAsTemplateRequest,
    user: CurrentUser,
    db: DB,
) -> EmailTemplateOut:
    check_hr_access(user)
    draft, _, _, _ = await _load_draft_context(db, draft_id)
    await check_template_safe_for_save(subject_tpl=draft.subject_tpl, body_tpl=draft.body_tpl)

    is_team = payload.scope == "team"
    row = EmailTemplate(
        id=uuid.uuid4(),
        code=f"{'TEAM' if is_team else 'PERSONAL'}_{uuid.uuid4().hex[:8].upper()}",
        name=payload.name.strip(),
        round=payload.round,
        mode=payload.mode,
        locale=payload.locale,
        subject_tpl=draft.subject_tpl,
        body_tpl=draft.body_tpl,
        scope=payload.scope,
        owner_id=user.id,
        version=1,
        parent_template_id=draft.source_template_id,
        status="pending_approval" if is_team else "active",
    )
    db.add(row)
    await db.commit()
    invalidate_email_template_cache()
    return EmailTemplateOut(
        id=str(row.id),
        code=row.code,
        name=row.name,
        round=row.round,
        mode=row.mode,
        locale=row.locale,
        subject_tpl=row.subject_tpl,
        body_tpl=row.body_tpl,
        scope=row.scope,
        owner_id=str(row.owner_id) if row.owner_id else None,
        version=row.version,
        parent_template_id=str(row.parent_template_id) if row.parent_template_id else None,
        status=row.status,
    )


@router.post("/email-templates/{template_id}/clone", response_model=EmailTemplateOut, status_code=status.HTTP_201_CREATED)
async def clone_email_template(template_id: uuid.UUID, user: CurrentUser, db: DB) -> EmailTemplateOut:
    check_hr_access(user)
    src = await db.get(EmailTemplate, template_id)
    if src is None:
        raise InterviewError(404, "TEMPLATE_NOT_FOUND", "Không tìm thấy mail mẫu.")
    row = EmailTemplate(
        id=uuid.uuid4(),
        code=f"CLONE_{src.code[:20]}_{uuid.uuid4().hex[:6].upper()}",
        name=f"{src.name} (Bản sao)",
        round=src.round,
        mode=src.mode,
        locale=src.locale,
        subject_tpl=src.subject_tpl,
        body_tpl=src.body_tpl,
        scope="personal",
        owner_id=user.id,
        version=1,
        parent_template_id=src.id,
        status="active",
    )
    db.add(row)
    await db.commit()
    invalidate_email_template_cache()
    return EmailTemplateOut(
        id=str(row.id),
        code=row.code,
        name=row.name,
        round=row.round,
        mode=row.mode,
        locale=row.locale,
        subject_tpl=row.subject_tpl,
        body_tpl=row.body_tpl,
        scope=row.scope,
        owner_id=str(row.owner_id) if row.owner_id else None,
        version=row.version,
        parent_template_id=str(row.parent_template_id) if row.parent_template_id else None,
        status=row.status,
    )


@router.get("/email-interviewers", response_model=list[InterviewerOptionOut])
async def list_interviewers(user: CurrentUser, db: ReadDB) -> list[InterviewerOptionOut]:
    """Return active HR/Recruiter/Admin users for interviewer selection."""
    global _INTERVIEWER_CACHE
    check_hr_access(user)
    settings = get_settings()
    now_mono = time.monotonic()
    if settings.app_env != "test" and _INTERVIEWER_CACHE is not None and now_mono < _INTERVIEWER_CACHE[0]:
        return _INTERVIEWER_CACHE[1]

    rows = (await db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.full_name.asc()))).all()
    out = [
        InterviewerOptionOut(
            id=str(u.id),
            full_name=u.full_name,
            role=user_role_str(u),
            department=u.department,
            email=u.email,
        )
        for u in rows
    ]
    if settings.app_env != "test":
        _INTERVIEWER_CACHE = (now_mono + _INTERVIEWER_CACHE_TTL_SECONDS, out)
    return out


@router.post("/email-templates", response_model=EmailTemplateOut, status_code=status.HTTP_201_CREATED)
async def create_email_template(
    payload: EmailTemplateCreateRequest,
    user: CurrentUser,
    db: DB,
) -> EmailTemplateOut:
    """Create a new personal or team (pending_approval) email template."""
    check_hr_access(user)
    await check_template_safe_for_save(subject_tpl=payload.subject_tpl, body_tpl=payload.body_tpl)

    is_team = payload.scope == "team"
    row = EmailTemplate(
        id=uuid.uuid4(),
        code=f"{'TEAM' if is_team else 'PERSONAL'}_{uuid.uuid4().hex[:8].upper()}",
        name=payload.name.strip(),
        round=payload.round,
        mode=payload.mode,
        locale=payload.locale,
        subject_tpl=payload.subject_tpl.strip(),
        body_tpl=payload.body_tpl.strip(),
        scope=payload.scope,
        owner_id=user.id,
        version=1,
        status="pending_approval" if is_team else "active",
    )
    db.add(row)
    await db.commit()
    invalidate_email_template_cache()
    return EmailTemplateOut(
        id=str(row.id),
        code=row.code,
        name=row.name,
        round=row.round,
        mode=row.mode,
        locale=row.locale,
        subject_tpl=row.subject_tpl,
        body_tpl=row.body_tpl,
        scope=row.scope,
        owner_id=str(row.owner_id) if row.owner_id else None,
        owner_name=user.full_name,
        version=row.version,
        parent_template_id=None,
        status=row.status,
    )


def _extract_docx_text(raw_bytes: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        if "word/document.xml" not in zf.namelist():
            return ""
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    paragraphs: list[str] = []
    for p in root.iter():
        if p.tag.endswith("}p"):
            texts = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
            if texts:
                paragraphs.append("".join(texts))
    return "\n".join(paragraphs).strip()


def _extract_pdf_text(raw_bytes: bytes) -> str:
    import fitz  # pymupdf

    with fitz.open(stream=raw_bytes, filetype="pdf") as doc:
        return "\n".join(page.get_text("text") for page in doc).strip()


_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?:\+84|0)(?:[\s.\-]?\d){8,10}")
_TIME_RANGE_RE = re.compile(r"\b([01]?\d|2[0-3]):[0-5]\d\s*[-–]\s*([01]?\d|2[0-3]):[0-5]\d\b")
_WEEKDAY_DATE_RE = re.compile(
    r"\b(?:Thứ\s+(?:Hai|Ba|Tư|Năm|Sáu|Bảy)|Chủ\s+Nhật)[,\s]+\d{1,2}/\d{1,2}/\d{4}\b",
    re.IGNORECASE,
)


@router.post("/email-templates/parse-upload", response_model=TemplateUploadParseOut)
async def parse_uploaded_email_template(
    user: CurrentUser,
    file: UploadFile | None = File(default=None),
    raw_text: str | None = Form(default=None),
) -> TemplateUploadParseOut:
    """Parse uploaded .docx/.pdf/.txt (<=2MB) or pasted text into template variables without saving the file."""
    check_hr_access(user)
    filename = "pasted_email.txt"
    text = (raw_text or "").strip()
    size = len(text.encode("utf-8"))

    if file is not None:
        filename = file.filename or "uploaded_template"
        content = await file.read()
        size = len(content)
        if size > 2 * 1024 * 1024:
            raise InterviewError(
                422,
                "FILE_TOO_LARGE",
                f"Tệp {filename} vượt quá 2 MB. Vui lòng chọn tệp nhỏ hơn hoặc dán nội dung.",
            )
        lower = filename.lower()
        if lower.endswith(".txt"):
            text = content.decode("utf-8", errors="replace").strip()
        elif lower.endswith(".docx"):
            try:
                text = _extract_docx_text(content)
            except Exception as exc:
                raise InterviewError(
                    422,
                    "DOCX_PARSE_ERROR",
                    f"Không đọc được tệp {filename}. Hãy kiểm tra định dạng .docx hoặc dán nội dung.",
                ) from exc
        elif lower.endswith(".pdf"):
            try:
                text = _extract_pdf_text(content)
            except Exception as exc:
                raise InterviewError(
                    422,
                    "PDF_PARSE_ERROR",
                    f"Không đọc được tệp {filename}.",
                ) from exc
            if not text:
                raise InterviewError(
                    422,
                    "SCANNED_PDF_NO_TEXT",
                    f"Tệp {filename} là bản quét ảnh, chưa có chữ. Hãy tải .docx hoặc .txt, hoặc dán nội dung vào ô bên dưới.",
                )
        else:
            raise InterviewError(
                422,
                "UNSUPPORTED_FILE_TYPE",
                "Chỉ hỗ trợ tệp .docx, .pdf (có chữ) hoặc .txt tối đa 2 MB.",
            )

    if not text:
        raise InterviewError(422, "EMPTY_TEMPLATE_CONTENT", "Nội dung mẫu đang trống.")

    detected_vars: list[DetectedVarOut] = []
    tpl_text = text

    m_date = _WEEKDAY_DATE_RE.search(tpl_text)
    if m_date:
        detected_vars.append(DetectedVarOut(original=m_date.group(0), variable="{{interview.date}}"))
        tpl_text = _WEEKDAY_DATE_RE.sub("{{interview.date}}", tpl_text)

    m_time = _TIME_RANGE_RE.search(tpl_text)
    if m_time:
        detected_vars.append(DetectedVarOut(original=m_time.group(0), variable="{{interview.time_range}}"))
        tpl_text = _TIME_RANGE_RE.sub("{{interview.time_range}}", tpl_text)

    detected_pii: list[DetectedPiiOut] = []
    seen_pii: set[str] = set()
    for em in _EMAIL_RE.findall(tpl_text):
        if em not in seen_pii:
            seen_pii.add(em)
            detected_pii.append(DetectedPiiOut(kind="email", value=em, suggested_var="{{hr.email}}"))
    for ph in _PHONE_RE.findall(tpl_text):
        ph_clean = ph.strip()
        if ph_clean not in seen_pii:
            seen_pii.add(ph_clean)
            detected_pii.append(DetectedPiiOut(kind="phone", value=ph_clean, suggested_var="{{hr.phone}}"))

    lines = [ln.strip() for ln in tpl_text.splitlines()]
    subject_tpl = "Thư mời phỏng vấn {{position.title}} · {{candidate.name}}"
    body_tpl = tpl_text
    if lines and lines[0].lower().startswith(("tiêu đề:", "subject:")):
        subject_tpl = lines[0].split(":", 1)[1].strip() or subject_tpl
        body_tpl = "\n".join(lines[1:]).strip()

    return TemplateUploadParseOut(
        filename=filename,
        file_size=size,
        subject_tpl=subject_tpl,
        body_tpl=body_tpl,
        detected_vars=detected_vars,
        detected_pii=detected_pii,
    )


@router.post("/email-templates/{template_id}/review", response_model=EmailTemplateOut)
async def review_team_email_template(
    template_id: uuid.UUID,
    payload: EmailTemplateReviewRequest,
    user: CurrentUser,
    db: DB,
) -> EmailTemplateOut:
    """Approve or reject a team email template (forbids self-approval)."""
    check_hr_access(user)
    if user_role_str(user) not in {"hr_manager", "admin"}:
        raise InterviewError(403, "FORBIDDEN", "Chỉ HR Manager hoặc Admin mới có quyền duyệt mẫu cho cả team.")

    row = await db.get(EmailTemplate, template_id)
    if row is None:
        raise InterviewError(404, "TEMPLATE_NOT_FOUND", "Không tìm thấy mail mẫu.")
    if row.owner_id == user.id:
        raise InterviewError(403, "SELF_APPROVAL_FORBIDDEN", "Người đề xuất không tự duyệt mẫu của mình.")

    if payload.decision == "reject":
        if not (payload.reason or "").strip():
            raise InterviewError(422, "REJECT_REASON_REQUIRED", "Vui lòng nhập lý do từ chối.", field="reason")
        row.status = "rejected"
    else:
        await check_template_safe_for_save(subject_tpl=row.subject_tpl, body_tpl=row.body_tpl)
        row.status = "active"

    await db.commit()
    invalidate_email_template_cache()
    return EmailTemplateOut(
        id=str(row.id),
        code=row.code,
        name=row.name,
        round=row.round,
        mode=row.mode,
        locale=row.locale,
        subject_tpl=row.subject_tpl,
        body_tpl=row.body_tpl,
        scope=row.scope,
        owner_id=str(row.owner_id) if row.owner_id else None,
        version=row.version,
        parent_template_id=str(row.parent_template_id) if row.parent_template_id else None,
        status=row.status,
    )
