from __future__ import annotations

import enum
import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, Enum, Float, ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from src.models.screening import Screening
    from src.models.user import User


class JobStatus(enum.StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    CLOSED = "closed"
    ARCHIVED = "archived"


class JobLevel(enum.StrEnum):
    INTERN = "intern"
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"
    MANAGER = "manager"


class EmploymentType(enum.StrEnum):
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    CONTRACT = "contract"
    REMOTE = "remote"


class SkillTaxonomy(enum.StrEnum):
    ESCO = "ESCO"
    ONET = "ONET"
    CUSTOM = "CUSTOM"


class StandardSkill(Base, TimestampMixin):
    """Standard skill ontology (ESCO / O*NET / Custom) for anti-hallucination verification."""

    __tablename__ = "standard_skills"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    name: Mapped[str] = mapped_column(String(150), unique=True, index=True, nullable=False)
    code: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    taxonomy: Mapped[SkillTaxonomy] = mapped_column(
        Enum(SkillTaxonomy, name="skill_taxonomy_enum", values_callable=lambda x: [e.value for e in x]),
        default=SkillTaxonomy.CUSTOM,
        nullable=False,
        index=True,
    )
    category: Mapped[str] = mapped_column(String(100), default="Technical", nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    aliases: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)

    # Relationships
    jd_skills: Mapped[list[JDSkill]] = relationship("JDSkill", back_populates="skill", cascade="all, delete-orphan")


class JobDescription(Base, TimestampMixin):
    """Job Description model holding criteria, salary bounds, weights, and parsing data."""

    __tablename__ = "job_descriptions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    department: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    level: Mapped[JobLevel] = mapped_column(
        Enum(JobLevel, name="job_level_enum", values_callable=lambda x: [e.value for e in x]),
        default=JobLevel.MID,
        nullable=False,
    )
    employment_type: Mapped[EmploymentType] = mapped_column(
        Enum(EmploymentType, name="employment_type_enum", values_callable=lambda x: [e.value for e in x]),
        default=EmploymentType.FULL_TIME,
        nullable=False,
    )
    location: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Salary constraints for deterministic budget check (No LLM arithmetic)
    min_salary: Mapped[float | None] = mapped_column(Numeric(15, 2), nullable=True)
    max_salary: Mapped[float | None] = mapped_column(Numeric(15, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(10), default="VND", nullable=False)

    # Experience & education requirements
    experience_years_min: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    experience_years_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    education_level: Mapped[str | None] = mapped_column(String(100), nullable=True)

    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="job_status_enum", values_callable=lambda x: [e.value for e in x]),
        default=JobStatus.PUBLISHED,
        nullable=False,
        index=True,
    )

    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    parsed_criteria: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    weights: Mapped[dict[str, float]] = mapped_column(
        JSONB,
        default=lambda: {
            "skill_weight": 0.40,
            "experience_weight": 0.30,
            "education_weight": 0.15,
            "domain_weight": 0.15,
        },
        nullable=False,
    )

    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Relationships
    creator: Mapped[User | None] = relationship("User", back_populates="created_jobs", foreign_keys=[created_by_id])
    jd_skills: Mapped[list[JDSkill]] = relationship("JDSkill", back_populates="job", cascade="all, delete-orphan")
    screenings: Mapped[list[Screening]] = relationship("Screening", back_populates="job", cascade="all, delete-orphan")


class JDSkill(Base):
    """Mapping between Job Description and Standard Skills with importance weighting."""

    __tablename__ = "jd_skills"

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
    skill_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("standard_skills.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    min_years: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)

    # Relationships
    job: Mapped[JobDescription] = relationship("JobDescription", back_populates="jd_skills")
    skill: Mapped[StandardSkill] = relationship("StandardSkill", back_populates="jd_skills")
