"""Additive tables for US-19..21. Existing team-owned table schemas stay intact."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, TimestampMixin, utc_now


class CandidatePIIVault(Base, TimestampMixin):
    __tablename__ = "candidate_pii_vault"

    candidate_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True)
    envelope: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class ResumePrivatePayload(Base, TimestampMixin):
    __tablename__ = "resume_private_payloads"

    resume_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("resumes.id", ondelete="CASCADE"), primary_key=True)
    envelope: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class InterviewPlanRevision(Base):
    __tablename__ = "interview_plan_revisions"
    __table_args__ = (UniqueConstraint("screening_id", "revision_number", name="uq_interview_revision_number"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    screening_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("screenings.id", ondelete="CASCADE"), index=True)
    revision_number: Mapped[int] = mapped_column(Integer)
    approval_version: Mapped[int] = mapped_column(Integer)
    input_hash: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class InterviewPlanState(Base, TimestampMixin):
    __tablename__ = "interview_plan_state"

    screening_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("screenings.id", ondelete="CASCADE"), primary_key=True)
    active_plan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("interview_plans.id", ondelete="SET NULL"))
    active_revision_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("interview_plan_revisions.id", ondelete="SET NULL"))
    edit_version: Mapped[int] = mapped_column(Integer, default=0)
    next_revision: Mapped[int] = mapped_column(Integer, default=1)


class InterviewGenerationJob(Base, TimestampMixin):
    __tablename__ = "interview_generation_jobs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    screening_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("screenings.id", ondelete="CASCADE"), index=True)
    generation_key: Mapped[str] = mapped_column(String(255), unique=True)
    approval_version: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(20), default="initial")
    state: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    lease_token: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    input_hash: Mapped[str | None] = mapped_column(String(64))
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    requested_version: Mapped[int] = mapped_column(Integer, default=0)
    result_revision_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("interview_plan_revisions.id", ondelete="SET NULL"))
    error_code: Mapped[str | None] = mapped_column(String(100))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class InterviewCompensationSnapshot(Base):
    __tablename__ = "interview_compensation_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    screening_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("screenings.id", ondelete="CASCADE"), index=True)
    approval_version: Mapped[int] = mapped_column(Integer)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    policy_id: Mapped[str] = mapped_column(String(100))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
