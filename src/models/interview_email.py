"""Additive models for Interview Slots, Email Templates, Email Drafts (Outbox) & Send Logs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, TimestampMixin, utc_now


class InterviewSlot(Base, TimestampMixin):
    """Scheduled interview slot for a FINAL_SHORTLISTED screening."""

    __tablename__ = "interview_slots"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    screening_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("screenings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    interview_plan_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interview_plans.id", ondelete="SET NULL"), nullable=True
    )
    round_name: Mapped[str] = mapped_column(String(50), default="round1", nullable=False)
    start_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    end_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    tz: Mapped[str] = mapped_column(String(64), default="Asia/Ho_Chi_Minh", nullable=False)
    mode: Mapped[str] = mapped_column(String(20), default="online", nullable=False)
    location_or_link: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    room_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    interviewer_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    interviewer_names: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    ics_uid: Mapped[str] = mapped_column(String(255), nullable=False, default=lambda: f"p113-{uuid.uuid4()}@screeningai.local")
    ics_sequence: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="scheduled", nullable=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class EmailTemplate(Base, TimestampMixin):
    """Versioned interview invitation email template (system / team / personal)."""

    __tablename__ = "email_templates"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    round: Mapped[str] = mapped_column(String(50), default="round1", nullable=False)
    mode: Mapped[str] = mapped_column(String(20), default="online", nullable=False)
    locale: Mapped[str] = mapped_column(String(10), default="vi", nullable=False)
    subject_tpl: Mapped[str] = mapped_column(String(500), nullable=False)
    body_tpl: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[str] = mapped_column(String(20), default="personal", nullable=False, index=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    parent_template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("email_templates.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)


class EmailDraft(Base, TimestampMixin):
    """HITL email draft & transactional outbox state (NEVER stores plaintext candidate PII)."""

    __tablename__ = "email_drafts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    screening_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("screenings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    interview_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interview_slots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("email_templates.id", ondelete="SET NULL"), nullable=True
    )
    source_template_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    subject_tpl: Mapped[str] = mapped_column(String(500), nullable=False)
    body_tpl: Mapped[str] = mapped_column(Text, nullable=False)
    body_overrides: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False, index=True)
    warnings_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    history_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    cc_emails: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    selected_candidate_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class EmailSendLog(Base):
    """Immutable outbound send log with unique idempotency constraint (interview_id, draft_version)."""

    __tablename__ = "email_send_logs"
    __table_args__ = (
        UniqueConstraint("interview_id", "draft_version", name="uq_email_send_interview_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    draft_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("email_drafts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    interview_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interview_slots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    draft_version: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    sent_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    to_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    rendered_snapshot_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
