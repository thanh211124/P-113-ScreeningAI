from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from src.models.candidate import Candidate, Resume
    from src.models.hitl import HITLReview
    from src.models.interview import InterviewPlan
    from src.models.job import JobDescription
    from src.models.reconciliation import CompensationReconciliation
    from src.models.user import User


class ScreeningStage(enum.StrEnum):
    NEW = "new"
    SCREENED = "screened"
    SHORTLISTED = "shortlisted"
    REJECTED = "rejected"
    INTERVIEW_SCHEDULED = "interview_scheduled"
    HIRED = "hired"


class AIVerdict(enum.StrEnum):
    STRONG_MATCH = "strong_match"
    POTENTIAL_MATCH = "potential_match"
    NOT_FIT = "not_fit"
    UNCERTAIN = "uncertain"


class Screening(Base, TimestampMixin):
    """Core screening record matching a Candidate's Resume to a Job Description."""

    __tablename__ = "screenings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("job_descriptions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("candidates.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    resume_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("resumes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    stage: Mapped[ScreeningStage] = mapped_column(
        Enum(ScreeningStage, name="screening_stage_enum", values_callable=lambda x: [e.value for e in x]),
        default=ScreeningStage.NEW,
        nullable=False,
        index=True,
    )
    rank_position: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # Multi-dimensional Scores (0.0 to 100.0)
    overall_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False, index=True)
    skill_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    experience_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    education_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Separation: Deterministic Code Score vs Semantic LLM Score
    deterministic_score: Mapped[float] = mapped_column(
        Float,
        default=0.0,
        nullable=False,
        comment="Calculated by strict deterministic rules (date diffs, tenure math, salary bounds)",
    )
    semantic_score: Mapped[float] = mapped_column(
        Float,
        default=0.0,
        nullable=False,
        comment="Calculated via vector embeddings and semantic similarity",
    )

    score_breakdown: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        nullable=False,
        comment="Itemized breakdown of matched/missing skills, experience timeline, and qualification checks",
    )

    # AI Reasoning & Evidence
    ai_verdict: Mapped[AIVerdict] = mapped_column(
        Enum(AIVerdict, name="ai_verdict_enum", values_callable=lambda x: [e.value for e in x]),
        default=AIVerdict.UNCERTAIN,
        nullable=False,
    )
    ai_rationale: Mapped[str] = mapped_column(
        Text,
        default="",
        nullable=False,
        comment="Fact-backed explanation citing exact CV experiences and JD requirements",
    )
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Anomaly, fraud, and risk flags
    flags: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=lambda: {
            "date_overlap_detected": False,
            "salary_expectation_exceeded": False,
            "missing_mandatory_skills": [],
            "anomalies": [],
        },
        nullable=False,
    )

    # Human-In-The-Loop (HITL) Status
    is_shortlisted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    is_rejected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    job: Mapped[JobDescription] = relationship("JobDescription", back_populates="screenings")
    candidate: Mapped[Candidate] = relationship("Candidate", back_populates="screenings")
    resume: Mapped[Resume] = relationship("Resume", back_populates="screenings")
    reviewer: Mapped[User | None] = relationship("User", foreign_keys=[reviewed_by_id])
    hitl_reviews: Mapped[list[HITLReview]] = relationship(
        "HITLReview", back_populates="screening", cascade="all, delete-orphan"
    )
    reconciliations: Mapped[list[CompensationReconciliation]] = relationship(
        "CompensationReconciliation", back_populates="screening", cascade="all, delete-orphan"
    )
    interview_plans: Mapped[list[InterviewPlan]] = relationship(
        "InterviewPlan", back_populates="screening", cascade="all, delete-orphan"
    )

    # -------------------------------------------------------------------------
    # Convenience properties (mapped from existing V1 columns & JSONB payloads)
    # -------------------------------------------------------------------------

    @property
    def masked_code(self) -> str | None:
        return self.candidate.masked_code if self.candidate is not None else None

    @property
    def knockout_passed(self) -> bool:
        return bool((self.flags or {}).get("knockout_passed", True))

    @property
    def knockout_reasons(self) -> list[str]:
        reasons = (self.flags or {}).get("knockout_reasons") or []
        return [str(r) for r in reasons] if isinstance(reasons, list) else []

    @property
    def domain_score(self) -> float:
        return float((self.score_breakdown or {}).get("domain_score", 0.0))

    @property
    def verdict(self) -> AIVerdict:
        return self.ai_verdict
