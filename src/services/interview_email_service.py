"""Interview Email Draft Service: template library, deterministic rendering, outbox & SMTP sender.

Tuân thủ tuyệt đối các nguyên tắc repo:
- Zero LLM calls (100% template tất định + validator Python thuần).
- Zero plaintext PII trong email_drafts / email_send_logs (đọc PII qua pii_vault.access_contact).
- Không rò rỉ dữ liệu nội bộ Vòng 2 (rubric, câu hỏi, điểm sàng lọc).
- Outbox pattern: ghi SENDING trước khi gọi SMTP; quá hạn -> UNKNOWN; chống gửi trùng bằng (interview_id, version).
"""

from __future__ import annotations

import asyncio
import logging
import re
import smtplib
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from email.policy import SMTP as SMTP_POLICY
from typing import Literal

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.models.base import utc_now
from src.models.interview_email import EmailDraft, EmailSendLog, EmailTemplate, InterviewSlot
from src.models.job import JobDescription
from src.models.screening import Screening, ScreeningStage
from src.models.user import User
from src.services.hitl_service import HITLStatus, derive_hitl_status, user_role_str
from src.services.ics_builder import build_interview_ics
from src.services.interview_errors import InterviewError
from src.services.interview_time_validator import (
    ScheduleConfig,
    ValidationIssue,
    format_datetime_short,
    load_schedule_config,
    validate_interview_time,
)
from src.services.pii_vault import access_contact, audit_event
from src.services.template_vars import (
    RenderedEmailResult,
    render_email_template,
    scan_hardcoded_time_and_foreign_pii,
    scan_template_syntax,
)

logger = logging.getLogger(__name__)
_EMAIL_ADAPTER = TypeAdapter(EmailStr)


@dataclass(frozen=True)
class BuiltinTemplateSpec:
    code: str
    name: str
    round: str
    mode: Literal["online", "offline"]
    locale: Literal["vi", "en"]
    subject_tpl: str
    body_tpl: str


BUILTIN_SYSTEM_TEMPLATES: tuple[BuiltinTemplateSpec, ...] = (
    BuiltinTemplateSpec(
        code="SYS_INVITE_ONLINE_VI",
        name="Mời phỏng vấn Online (Tiếng Việt)",
        round="round1",
        mode="online",
        locale="vi",
        subject_tpl="[{{company.name}}] Thư mời phỏng vấn vị trí {{position.title}}",
        body_tpl=(
            "Kính gửi {{candidate.salutation}} {{candidate.name}},\n\n"
            "Phòng Nhân sự {{company.name}} trân trọng mời {{candidate.salutation}} tham dự buổi phỏng vấn "
            "{{interview.round}} cho vị trí {{position.title}}.\n\n"
            "Thông tin chi tiết buổi phỏng vấn:\n"
            "- Thời gian: {{interview.time_range}} (Thời lượng: {{interview.duration}})\n"
            "- Hình thức: {{interview.mode}}\n"
            "- Link tham gia: {{interview.link}}\n"
            "- Người phỏng vấn: {{interview.interviewers}}\n"
            "- Lưu ý: {{interview.early_note}}\n\n"
            "Vui lòng phản hồi xác nhận tham dự trước {{interview.deadline}}.\n"
            "Nếu cần hỗ trợ, xin liên hệ {{hr.name}} qua {{hr.contact}}.\n\n"
            "Trân trọng,\n{{hr.name}}\n{{company.name}}"
        ),
    ),
    BuiltinTemplateSpec(
        code="SYS_INVITE_OFFLINE_VI",
        name="Mời phỏng vấn Trực tiếp tại văn phòng (Tiếng Việt)",
        round="round1",
        mode="offline",
        locale="vi",
        subject_tpl="[{{company.name}}] Thư mời phỏng vấn trực tiếp vị trí {{position.title}}",
        body_tpl=(
            "Kính gửi {{candidate.salutation}} {{candidate.name}},\n\n"
            "Phòng Nhân sự {{company.name}} trân trọng mời {{candidate.salutation}} tham dự buổi phỏng vấn "
            "{{interview.round}} cho vị trí {{position.title}}.\n\n"
            "Thông tin chi tiết buổi phỏng vấn:\n"
            "- Thời gian: {{interview.time_range}} (Thời lượng: {{interview.duration}})\n"
            "- Hình thức: {{interview.mode}}\n"
            "- Địa điểm: {{interview.location}}\n"
            "- Người phỏng vấn: {{interview.interviewers}}\n"
            "- Lưu ý: {{interview.early_note}}\n\n"
            "Vui lòng phản hồi xác nhận tham dự trước {{interview.deadline}}.\n"
            "Khi đến nơi xin liên hệ {{hr.name}} ({{hr.contact}}).\n\n"
            "Trân trọng,\n{{hr.name}}\n{{company.name}}"
        ),
    ),
    BuiltinTemplateSpec(
        code="SYS_RESCHEDULE_ONLINE_VI",
        name="Cập nhật lịch phỏng vấn Online (Tiếng Việt)",
        round="round1",
        mode="online",
        locale="vi",
        subject_tpl="[Cập nhật] [{{company.name}}] Thư mời phỏng vấn vị trí {{position.title}}",
        body_tpl=(
            "Kính gửi {{candidate.salutation}} {{candidate.name}},\n\n"
            "Lịch phỏng vấn trước đó cho vị trí {{position.title}} đã được huỷ và cập nhật sang lịch mới như sau:\n"
            "- Thời gian mới: {{interview.time_range}} (Thời lượng: {{interview.duration}})\n"
            "- Hình thức: {{interview.mode}}\n"
            "- Link tham gia: {{interview.link}}\n"
            "- Người phỏng vấn: {{interview.interviewers}}\n"
            "- Lưu ý: {{interview.early_note}}\n\n"
            "Vui lòng xác nhận lại trước {{interview.deadline}} qua {{hr.contact}}.\n\n"
            "Trân trọng,\n{{hr.name}}"
        ),
    ),
    BuiltinTemplateSpec(
        code="SYS_INVITE_ONLINE_EN",
        name="Interview Invitation Online (English)",
        round="round1",
        mode="online",
        locale="en",
        subject_tpl="[{{company.name}}] Interview Invitation - {{position.title}}",
        body_tpl=(
            "Dear {{candidate.name}},\n\n"
            "We are pleased to invite you to the {{interview.round}} interview for the {{position.title}} position at {{company.name}}.\n\n"
            "Interview details:\n"
            "- Time: {{interview.time_range}} (Duration: {{interview.duration}})\n"
            "- Format: {{interview.mode}}\n"
            "- Meeting link: {{interview.link}}\n"
            "- Interviewers: {{interview.interviewers}}\n"
            "- Note: {{interview.early_note}}\n\n"
            "Please confirm your attendance before {{interview.deadline}}.\n"
            "Best regards,\n{{hr.name}}\n{{hr.contact}}"
        ),
    ),
)

ROUND_LABELS: dict[str, str] = {
    "round1": "Vòng 1 (Chuyên môn)",
    "round2": "Vòng 2 (Hội đồng)",
    "final": "Vòng Cuối (Final)",
}


def mask_email(email: str) -> str:
    if "@" not in email:
        return "***"
    local, dom = email.split("@", 1)
    if len(local) <= 2:
        masked_local = local[0] + "*" * max(1, len(local) - 1)
    else:
        masked_local = local[:2] + "***" + local[-1]
    return f"{masked_local}@{dom}"


def validate_email_address(raw: str | None) -> bool:
    if not raw or not raw.strip():
        return False
    if re.search(r"[\r\n]", raw):
        return False
    try:
        _EMAIL_ADAPTER.validate_python(raw.strip())
        return True
    except ValidationError:
        return False


def check_hr_access(user: User) -> None:
    if user_role_str(user) not in ("hr_manager", "admin"):
        raise InterviewError(403, "CHECKER_ROLE_REQUIRED", "Chỉ HR Manager hoặc Admin mới có quyền soạn và gửi email phỏng vấn.")


_BUILTIN_TEMPLATES_ENSURED = False


async def ensure_builtin_templates(db: AsyncSession) -> list[EmailTemplate]:
    global _BUILTIN_TEMPLATES_ENSURED
    existing = (await db.scalars(select(EmailTemplate).where(EmailTemplate.scope == "system"))).all()
    existing_codes = {t.code for t in existing}
    created: list[EmailTemplate] = []
    for spec in BUILTIN_SYSTEM_TEMPLATES:
        if spec.code not in existing_codes:
            row = EmailTemplate(
                id=uuid.uuid4(),
                code=spec.code,
                name=spec.name,
                round=spec.round,
                mode=spec.mode,
                locale=spec.locale,
                subject_tpl=spec.subject_tpl,
                body_tpl=spec.body_tpl,
                scope="system",
                owner_id=None,
                version=1,
                status="active",
            )
            db.add(row)
            created.append(row)
    if created:
        await db.flush()
    if get_settings().app_env != "test":
        _BUILTIN_TEMPLATES_ENSURED = True
    return [*existing, *created]


def builtin_templates_ready() -> bool:
    return get_settings().app_env != "test" and _BUILTIN_TEMPLATES_ENSURED


def reset_builtin_templates_flag() -> None:
    global _BUILTIN_TEMPLATES_ENSURED
    _BUILTIN_TEMPLATES_ENSURED = False


def _pick_default_template(templates: list[EmailTemplate], *, round_name: str, mode: str, locale: str = "vi") -> EmailTemplate:
    active = [t for t in templates if t.status == "active"] or templates
    scored: list[tuple[int, EmailTemplate]] = []
    for t in active:
        score = 0
        if t.mode == mode:
            score += 4
        if t.round == round_name:
            score += 2
        if t.locale == locale:
            score += 1
        if "RESCHEDULE" not in t.code:
            score += 1
        scored.append((score, t))
    scored.sort(key=lambda item: (-item[0], -item[1].version))
    return scored[0][1]


def build_template_variables(
    *,
    candidate_name: str,
    company_name: str,
    position_title: str,
    slot: InterviewSlot,
    formatted_time_range: str,
    formatted_date: str,
    formatted_deadline: str | None,
    hr_user: User,
) -> dict[str, str]:
    duration_mins = max(1, int((slot.end_utc - slot.start_utc).total_seconds() // 60))
    mode_label = "Online" if slot.mode == "online" else "Trực tiếp tại văn phòng"
    early_note = (
        "Vui lòng vào link họp trước 5 phút để kiểm tra âm thanh và kết nối."
        if slot.mode == "online"
        else "Vui lòng có mặt sớm 10-15 phút tại quầy lễ tân."
    )
    return {
        "candidate.name": candidate_name,
        "candidate.salutation": "Anh/Chị",
        "company.name": company_name,
        "position.title": position_title,
        "interview.round": ROUND_LABELS.get(slot.round_name, slot.round_name),
        "interview.date": formatted_date,
        "interview.time_range": formatted_time_range,
        "interview.duration": f"{duration_mins} phút",
        "interview.mode": mode_label,
        "interview.link": slot.location_or_link if slot.mode == "online" else "",
        "interview.location": slot.location_or_link if slot.mode == "offline" else "",
        "interview.interviewers": ", ".join(slot.interviewer_names or []) or "Hội đồng phỏng vấn",
        "interview.early_note": early_note,
        "interview.deadline": formatted_deadline or format_datetime_short(slot.start_utc, slot.tz),
        "hr.name": hr_user.full_name,
        "hr.contact": hr_user.email,
    }


async def evaluate_draft(
    db: AsyncSession,
    *,
    draft: EmailDraft,
    slot: InterviewSlot,
    screening: Screening,
    job: JobDescription,
    hr_user: User,
    now: datetime,
    cfg: ScheduleConfig | None = None,
    candidate_email_override: str | None = None,
    candidate_name_override: str | None = None,
) -> tuple[RenderedEmailResult, list[ValidationIssue], str, str, str, str | None]:
    """Validate slot time + render template + verify recipient email (deterministic)."""
    settings = get_settings()
    cfg = cfg or load_schedule_config(settings.email_schedule_config_path)

    if candidate_email_override is not None and candidate_name_override is not None:
        cand_name = candidate_name_override
        cand_email = candidate_email_override
    else:
        contact, _ = await access_contact(
            db,
            screening,
            hr_user,
            reason="render_interview_email_draft",
            channel="email_draft",
            fields=("full_name", "email", "phone"),
        )
        cand_name = str(contact.get("full_name") or screening.masked_code)
        cand_email = str(draft.selected_candidate_email or contact.get("email") or "")

    # Kiểm tra lịch trùng ứng viên / phòng họp / interviewer trong DB (half-open [start, end))
    other_slots = (
        await db.scalars(
            select(InterviewSlot).where(
                InterviewSlot.id != slot.id,
                InterviewSlot.status == "scheduled",
            )
        )
    ).all()

    cand_busy: list[tuple[datetime, datetime]] = []
    room_busy: list[tuple[datetime, datetime]] = []
    interviewer_busy: list[tuple[datetime, datetime]] = []
    slot_interviewers = set(slot.interviewer_ids or [])
    for other in other_slots:
        if other.screening_id == slot.screening_id:
            cand_busy.append((other.start_utc, other.end_utc))
        if slot.mode == "offline" and slot.room_name and other.room_name == slot.room_name:
            room_busy.append((other.start_utc, other.end_utc))
        if slot_interviewers and (slot_interviewers & set(other.interviewer_ids or [])):
            interviewer_busy.append((other.start_utc, other.end_utc))

    time_res = validate_interview_time(
        start=slot.start_utc,
        end=slot.end_utc,
        now=now,
        cfg=cfg,
        round_key=slot.round_name,
        mode="offline" if slot.mode == "offline" else "online",
        location_or_link=slot.location_or_link,
        interviewer_busy_slots=interviewer_busy,
        room_busy_slots=room_busy,
        candidate_busy_slots=cand_busy,
        check_location=True,
    )

    variables = build_template_variables(
        candidate_name=cand_name,
        company_name=settings.company_name,
        position_title=job.title,
        slot=slot,
        formatted_time_range=time_res.formatted_time_range,
        formatted_date=time_res.formatted_date,
        formatted_deadline=time_res.formatted_deadline,
        hr_user=hr_user,
    )

    # Trích dd/MM/yyyy cho hardcoded-time check
    ddmmyyyy = time_res.formatted_date.split(", ")[-1] if ", " in time_res.formatted_date else None
    rendered = render_email_template(
        subject_tpl=draft.subject_tpl,
        body_tpl=draft.body_tpl,
        variables=variables,
        mode="offline" if slot.mode == "offline" else "online",
        expected_date_ddmmyyyy=ddmmyyyy,
        expected_time_range=time_res.formatted_time_range,
        allowed_emails={cand_email, hr_user.email, settings.smtp_from_email},
    )

    all_issues: list[ValidationIssue] = list(time_res.issues)
    for t_issue in rendered.issues:
        all_issues.append(
            ValidationIssue(
                code=t_issue.code,
                level=t_issue.level,
                message=t_issue.message,
                field=t_issue.field,
                requires_ack=t_issue.requires_ack,
            )
        )

    if not validate_email_address(cand_email):
        all_issues.append(
            ValidationIssue(
                code="INVALID_CANDIDATE_EMAIL",
                level="ERROR",
                message="Email ứng viên không hợp lệ hoặc đang trống — không thể gửi thư.",
                field="selectedCandidateEmail",
            )
        )

    if derive_hitl_status(screening) != HITLStatus.FINAL_SHORTLISTED:
        all_issues.append(
            ValidationIssue(
                code="NOT_FINAL_SHORTLISTED",
                level="ERROR",
                message="Ứng viên chưa ở trạng thái FINAL_SHORTLISTED.",
                field="screeningId",
            )
        )

    return (
        rendered,
        all_issues,
        cand_email,
        cand_name,
        time_res.formatted_time_range,
        time_res.formatted_deadline,
    )


def build_smtp_email_message(
    *,
    subject: str,
    body_text: str,
    body_html: str,
    from_email: str,
    from_name: str,
    to_email: str,
    reply_to: str,
    cc_emails: list[str] | None = None,
    ics_bytes: bytes | None = None,
) -> EmailMessage:
    """Build RFC-compliant multipart EmailMessage using policy.SMTP (blocks header CR/LF)."""
    if re.search(r"[\r\n]", subject) or re.search(r"[\r\n]", to_email) or re.search(r"[\r\n]", reply_to):
        raise InterviewError(422, "HEADER_INJECTION_DETECTED", "Tiêu đề hoặc địa chỉ email chứa ký tự xuống dòng không hợp lệ.")

    msg = EmailMessage(policy=SMTP_POLICY)
    msg["Subject"] = subject
    msg["From"] = f"{from_name} <{from_email}>" if from_name else from_email
    msg["To"] = to_email
    msg["Reply-To"] = reply_to
    valid_cc = [c.strip() for c in (cc_emails or []) if validate_email_address(c)]
    if valid_cc:
        msg["Cc"] = ", ".join(valid_cc)

    msg.set_content(body_text, subtype="plain", charset="utf-8")
    msg.add_alternative(body_html, subtype="html", charset="utf-8")
    if ics_bytes is not None:
        msg.add_attachment(
            ics_bytes,
            maintype="text",
            subtype="calendar",
            filename="invite.ics",
            params={"method": "REQUEST"},
        )
    return msg


def _smtp_send_sync(msg: EmailMessage) -> str:
    settings = get_settings()
    if not settings.smtp_host or settings.app_env == "test":
        return f"dry-run-{uuid.uuid4().hex[:12]}"

    if settings.smtp_use_ssl:
        client: smtplib.SMTP = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_seconds
        )
    else:
        client = smtplib.SMTP(
            settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_seconds
        )

    with client:
        if not settings.smtp_use_ssl and settings.smtp_use_tls:
            client.starttls()
        if settings.smtp_user and settings.smtp_password:
            client.login(settings.smtp_user, settings.smtp_password)
        client.send_message(msg)
    return f"smtp-{uuid.uuid4().hex[:16]}"


class TemporarySMTPError(RuntimeError):
    """Transient 4xx SMTP error eligible for bounded retry."""


async def send_email_with_retry(
    msg: EmailMessage,
    *,
    sender_fn: Callable[[EmailMessage], str] | None = None,
    max_attempts: int = 3,
) -> str:
    fn = sender_fn or _smtp_send_sync
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return await asyncio.to_thread(fn, msg)
        except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, TimeoutError, TemporarySMTPError) as exc:
            last_exc = exc
            if attempt < max_attempts:
                await asyncio.sleep(0.2 * attempt)
        except smtplib.SMTPResponseException as exc:
            if 400 <= exc.smtp_code < 500 and attempt < max_attempts:
                last_exc = exc
                await asyncio.sleep(0.2 * attempt)
            else:
                raise
    raise last_exc or RuntimeError("SMTP delivery failed")


async def send_interview_draft(
    db: AsyncSession,
    *,
    draft: EmailDraft,
    slot: InterviewSlot,
    screening: Screening,
    job: JobDescription,
    hr_user: User,
    now: datetime,
    acknowledged_issue_codes: list[str],
    override_reason: str | None = None,
    sender_fn: Callable[[EmailMessage], str] | None = None,
    cfg: ScheduleConfig | None = None,
) -> tuple[EmailDraft, EmailSendLog]:
    """Server-authoritative HITL gate & outbox delivery for an EmailDraft."""
    settings = get_settings()
    if str(draft.created_by) != str(hr_user.id) and user_role_str(hr_user) != "admin":
        check_hr_access(hr_user)

    if draft.status == "sent":
        raise InterviewError(409, "EMAIL_ALREADY_SENT", "Email mời phỏng vấn cho phiên bản này đã được gửi trước đó.")
    if draft.status == "sending":
        raise InterviewError(409, "EMAIL_SENDING_IN_PROGRESS", "Email đang trong quá trình gửi, vui lòng chờ.")

    rendered, issues, cand_email, cand_name, _, _ = await evaluate_draft(
        db,
        draft=draft,
        slot=slot,
        screening=screening,
        job=job,
        hr_user=hr_user,
        now=now,
        cfg=cfg,
    )

    errors = [i for i in issues if i.level == "ERROR"]
    if errors:
        raise InterviewError(422, errors[0].code, errors[0].message)

    ack_set = set(acknowledged_issue_codes)
    missing_acks = [i.code for i in issues if i.level == "WARNING" and i.requires_ack and i.code not in ack_set]
    if missing_acks:
        raise InterviewError(
            409,
            "WARNINGS_ACK_REQUIRED",
            f"Cần xác nhận các cảnh báo trước khi gửi: {', '.join(missing_acks)}",
        )

    idempotency_key = f"{slot.id}:{draft.version}"
    existing_log = (
        await db.scalars(select(EmailSendLog).where(EmailSendLog.idempotency_key == idempotency_key))
    ).first()
    if existing_log:
        raise InterviewError(
            409,
            "DUPLICATE_SEND_ATTEMPT",
            f"Yêu cầu gửi trùng (idempotency_key={idempotency_key}, trạng thái={existing_log.status}, lúc {existing_log.sent_at.isoformat()}).",
        )

    # 1. Ghi outbox SENDING trước khi gọi SMTP
    draft.status = "sending"
    draft.override_reason = override_reason or draft.override_reason
    draft.warnings_json = [
        {"code": i.code, "level": i.level, "message": i.message, "acknowledged": i.code in ack_set}
        for i in issues
    ]

    log_row = EmailSendLog(
        id=uuid.uuid4(),
        draft_id=draft.id,
        interview_id=slot.id,
        draft_version=draft.version,
        idempotency_key=idempotency_key,
        sent_by=hr_user.id,
        sent_at=now,
        to_ref=f"vault:{screening.candidate_id}:{mask_email(cand_email)}",
        status="sending",
        rendered_snapshot_ref=f"draft:{draft.id}:v{draft.version}",
    )
    db.add(log_row)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise InterviewError(409, "DUPLICATE_SEND_ATTEMPT", "Email cho phiên bản này đang hoặc đã được gửi.") from exc

    ics_bytes = build_interview_ics(
        uid=slot.ics_uid,
        sequence=slot.ics_sequence,
        method="REQUEST",
        summary=rendered.subject,
        description=rendered.body_text,
        location=slot.location_or_link,
        start=slot.start_utc,
        end=slot.end_utc,
        dtstamp=now,
        organizer_email=hr_user.email,
        organizer_name=hr_user.full_name,
        attendee_email=cand_email,
        attendee_name=cand_name,
        tz_name=slot.tz,
    )

    msg = build_smtp_email_message(
        subject=rendered.subject,
        body_text=rendered.body_text,
        body_html=rendered.body_html,
        from_email=settings.smtp_from_email,
        from_name=settings.smtp_from_name,
        to_email=cand_email,
        reply_to=hr_user.email,
        cc_emails=list(draft.cc_emails or []),
        ics_bytes=ics_bytes,
    )

    try:
        provider_id = await send_email_with_retry(msg, sender_fn=sender_fn)
        draft.status = "sent"
        log_row.status = "sent"
        log_row.provider_message_id = provider_id
        log_row.sent_at = utc_now()
        screening.stage = ScreeningStage.INTERVIEW_SCHEDULED
        audit_event(
            db,
            hr_user.id,
            screening.id,
            "INTERVIEW_INVITE_SENT",
            {
                "draftId": str(draft.id),
                "interviewId": str(slot.id),
                "version": draft.version,
                "idempotencyKey": idempotency_key,
                "toMasked": mask_email(cand_email),
                "providerMessageId": provider_id,
            },
        )
    except Exception as exc:
        draft.status = "failed"
        log_row.status = "failed"
        log_row.error = str(exc)[:500]
        logger.warning("SMTP send failed for draft %s: %s", draft.id, exc)

    await db.flush()
    return draft, log_row


async def check_template_safe_for_save(
    *,
    subject_tpl: str,
    body_tpl: str,
) -> None:
    """Validate syntax + block saving templates that still contain hardcoded PII."""
    _, subj_issues = scan_template_syntax(subject_tpl, field_name="subjectTpl")
    _, body_issues = scan_template_syntax(body_tpl, field_name="bodyTpl")
    errors = [i for i in [*subj_issues, *body_issues] if i.level == "ERROR"]
    if errors:
        raise InterviewError(422, errors[0].code, errors[0].message)

    pii_issues = scan_hardcoded_time_and_foreign_pii(f"{subject_tpl}\n{body_tpl}")
    if any(i.code == "FOREIGN_PII_SUSPECTED" for i in pii_issues):
        raise InterviewError(
            422,
            "TEMPLATE_CONTAINS_PII",
            "Không thể lưu làm mẫu khi nội dung còn chứa email hoặc số điện thoại cụ thể.",
        )
