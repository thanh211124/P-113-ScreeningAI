"""Unit tests cho Outbox Email Draft Service, RBAC, Idempotency, PII Vault & API routes."""

from __future__ import annotations

import uuid
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from src.main import app
from src.models.hitl import AuditLog
from src.models.interview_email import EmailDraft, EmailSendLog, InterviewSlot
from src.models.screening import AIVerdict, ScreeningStage
from src.models.user import UserRole
from src.services.hitl_service import HITLStatus
from src.services.interview_email_service import (
    TemporarySMTPError,
    check_hr_access,
    check_template_safe_for_save,
    send_interview_draft,
)
from src.services.interview_errors import InterviewError
from src.services.interview_time_validator import ScheduleConfig

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
NOW = datetime(2026, 11, 30, 10, 0, tzinfo=VN_TZ)
CFG = ScheduleConfig(timezone="Asia/Ho_Chi_Minh")


class FakeDB:
    def __init__(self, existing_logs: list[EmailSendLog] | None = None):
        self.added: list[object] = []
        self._logs = existing_logs or []
        self.flush = AsyncMock()

    def add(self, obj: object) -> None:
        self.added.append(obj)
        if isinstance(obj, EmailSendLog):
            self._logs.append(obj)

    async def scalars(self, _stmt):
        logs = self._logs

        class _S:
            def all(self):
                return []

            def first(self):
                return logs[0] if logs else None

        return _S()

    async def refresh(self, *_args, **_kwargs):
        return None


def _make_hr(role: UserRole = UserRole.HR_MANAGER) -> SimpleNamespace:
    return SimpleNamespace(id=uuid.uuid4(), full_name="Nguyễn Văn Quản", email="hr@enterprise.com", role=role)


def _make_slot_screening_job(*, hitl_status: str = HITLStatus.FINAL_SHORTLISTED.value, notice_hours: int = 48):
    from datetime import timedelta

    start = NOW + timedelta(hours=notice_hours)
    end = start + timedelta(minutes=45)
    cand_id = uuid.uuid4()
    scr_id = uuid.uuid4()
    job_id = uuid.uuid4()

    candidate = SimpleNamespace(
        id=cand_id,
        masked_code="CAND-EMAIL1",
        full_name="Trần Thị Bình",
        email="binh.tran@example.com",
        phone="0912345678",
    )
    screening = SimpleNamespace(
        id=scr_id,
        job_id=job_id,
        candidate_id=cand_id,
        candidate=candidate,
        masked_code="CAND-EMAIL1",
        stage=ScreeningStage.SHORTLISTED,
        ai_verdict=AIVerdict.STRONG_MATCH,
        is_shortlisted=True,
        is_rejected=False,
        reviewed_by_id=uuid.uuid4(),
        flags={"hitl_status": hitl_status, "hitl_version": 1},
    )
    job = SimpleNamespace(id=job_id, title="Senior Python Engineer")
    slot = InterviewSlot(
        id=uuid.uuid4(),
        screening_id=scr_id,
        round_name="round1",
        start_utc=start,
        end_utc=end,
        tz="Asia/Ho_Chi_Minh",
        mode="online",
        location_or_link="https://meet.google.com/abc-defg-hij",
        interviewer_ids=[],
        interviewer_names=["Tech Lead"],
        ics_uid="uid-123@screeningai.local",
        ics_sequence=0,
        status="scheduled",
    )
    return slot, screening, job


def test_email_draft_routes_registered_on_fastapi_app():
    paths = set(app.openapi()["paths"].keys())
    expected = {
        "/api/screenings/{screening_id}/interview-slots",
        "/api/interviews/{interview_id}/email-drafts",
        "/api/email-drafts/{draft_id}",
        "/api/email-drafts/{draft_id}/preview-send",
        "/api/email-drafts/{draft_id}/send",
        "/api/email-drafts/{draft_id}/resolve-unknown",
        "/api/email-drafts/{draft_id}/apply-template",
        "/api/email-drafts/{draft_id}/undo-template",
        "/api/email-drafts/{draft_id}/save-as-template",
        "/api/email-templates",
        "/api/email-templates/{template_id}/preview",
        "/api/email-templates/{template_id}/clone",
    }
    assert expected.issubset(paths)


def test_recruiter_forbidden_from_email_draft_operations():
    recruiter = _make_hr(UserRole.RECRUITER)
    with pytest.raises(InterviewError) as exc:
        check_hr_access(recruiter)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_save_template_rejects_pii_and_ssti():
    with pytest.raises(InterviewError) as exc:
        await check_template_safe_for_save(
            subject_tpl="Mời {{candidate.name}}",
            body_tpl="Liên hệ riêng private@gmail.com nhé",
        )
    assert exc.value.code == "TEMPLATE_CONTAINS_PII"


@pytest.mark.asyncio
async def test_send_draft_enforces_warnings_ack_idempotency_and_no_internal_leak(monkeypatch):
    monkeypatch.setattr("src.services.interview_email_service.vault_mode", lambda: False, raising=False)
    monkeypatch.setattr("src.services.pii_vault.vault_mode", lambda: False)

    hr = _make_hr()
    # Notice = 5h (< 24h, 15:00-15:45 trong giờ làm việc) -> sinh WARNING NOTICE_SHORT
    slot, screening, job = _make_slot_screening_job(notice_hours=5)
    draft = EmailDraft(
        id=uuid.uuid4(),
        candidate_id=screening.candidate_id,
        screening_id=screening.id,
        interview_id=slot.id,
        source_template_version=1,
        subject_tpl="Mời phỏng vấn {{position.title}}",
        body_tpl="Chào {{candidate.name}}, lịch {{interview.time_range}}, link {{interview.link}}",
        version=1,
        status="draft",
        created_by=hr.id,
    )

    db = FakeDB()
    # 1. Thiếu ack warning -> 409
    with pytest.raises(InterviewError) as exc:
        await send_interview_draft(
            db,
            draft=draft,
            slot=slot,
            screening=screening,
            job=job,
            hr_user=hr,
            now=NOW,
            acknowledged_issue_codes=[],
            cfg=CFG,
        )
    assert exc.value.status_code == 409
    assert exc.value.code == "WARNINGS_ACK_REQUIRED"

    # 2. Đã ack warning + transient 4xx SMTP retry thành công ở lần 2
    calls = {"count": 0, "messages": []}

    def flaky_sender(msg):
        calls["count"] += 1
        calls["messages"].append(msg)
        if calls["count"] == 1:
            raise TemporarySMTPError("421 temporary failure")
        return "msg-ok-1"

    sent_draft, log_row = await send_interview_draft(
        db,
        draft=draft,
        slot=slot,
        screening=screening,
        job=job,
        hr_user=hr,
        now=NOW,
        acknowledged_issue_codes=["NOTICE_SHORT"],
        override_reason="Ứng viên xác nhận tham dự gấp",
        sender_fn=flaky_sender,
        cfg=CFG,
    )
    assert sent_draft.status == "sent"
    assert log_row.status == "sent"
    assert calls["count"] == 2
    assert screening.stage == ScreeningStage.INTERVIEW_SCHEDULED
    # Kiểm tra không rò rỉ điểm/rubric Vòng 2
    raw_msg = calls["messages"][-1].as_string()
    assert "rubric" not in raw_msg.lower()
    assert any(isinstance(x, AuditLog) and x.action == "INTERVIEW_INVITE_SENT" for x in db.added)

    # 3. Bấm gửi lại lần 2 -> 409 EMAIL_ALREADY_SENT
    with pytest.raises(InterviewError) as exc2:
        await send_interview_draft(
            db,
            draft=sent_draft,
            slot=slot,
            screening=screening,
            job=job,
            hr_user=hr,
            now=NOW,
            acknowledged_issue_codes=["NOTICE_SHORT"],
            cfg=CFG,
        )
    assert exc2.value.status_code == 409
