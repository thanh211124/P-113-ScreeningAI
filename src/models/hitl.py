from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, Enum, Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.models.base import Base, utc_now

if TYPE_CHECKING:
    from src.models.screening import Screening
    from src.models.user import User


class HITLAction(enum.StrEnum):
    APPROVE_SHORTLIST = "approve_shortlist"
    REJECT = "reject"
    OVERRIDE_SCORE = "override_score"
    REQUEST_REASSESSMENT = "request_reassessment"


class HITLReview(Base):
    """Human-In-The-Loop review decisions by Recruiter or HR Manager."""

    __tablename__ = "hitl_reviews"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    screening_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("screenings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reviewer_role: Mapped[str] = mapped_column(String(50), nullable=False)
    action: Mapped[HITLAction] = mapped_column(
        Enum(HITLAction, name="hitl_action_enum", values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        index=True,
    )
    previous_stage: Mapped[str] = mapped_column(String(50), nullable=False)
    new_stage: Mapped[str] = mapped_column(String(50), nullable=False)
    original_score: Mapped[float] = mapped_column(Float, nullable=False)
    adjusted_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    feedback_reason: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Human feedback reason explaining why the AI score/decision was modified or confirmed",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    # Relationships
    screening: Mapped[Screening] = relationship("Screening", back_populates="hitl_reviews")
    reviewer: Mapped[User] = relationship("User", back_populates="reviews")


class AuditLog(Base):
    """Immutable audit trail for compliance, bias monitoring, and PII protection."""

    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )  # e.g. PII_DE_ANONYMIZED, SHORTLIST_APPROVED, REJECT_CANDIDATE, SCORE_OVERRIDDEN
    entity_table: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)

    old_values: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    new_values: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
        index=True,
    )
