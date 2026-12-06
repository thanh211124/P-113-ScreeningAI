from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.models.base import Base, utc_now

if TYPE_CHECKING:
    from src.models.screening import Screening


class CompensationReconciliation(Base):
    """Deterministic compensation reconciliation (100% code-driven calculations, zero LLM arithmetic)."""

    __tablename__ = "compensation_reconciliations"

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

    expected_salary: Mapped[float] = mapped_column(Numeric(15, 2), nullable=False)
    jd_budget_min: Mapped[float] = mapped_column(Numeric(15, 2), nullable=False)
    jd_budget_max: Mapped[float] = mapped_column(Numeric(15, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="VND", nullable=False)

    calculated_gross: Mapped[float] = mapped_column(Numeric(15, 2), nullable=False)
    estimated_pit: Mapped[float] = mapped_column(
        Numeric(15, 2),
        default=0.0,
        nullable=False,
        comment="Estimated Personal Income Tax computed by tax bracket formulas",
    )
    social_insurance: Mapped[float] = mapped_column(
        Numeric(15, 2),
        default=0.0,
        nullable=False,
        comment="Statutory social/health/unemployment insurance",
    )
    employer_total_cost: Mapped[float] = mapped_column(
        Numeric(15, 2),
        default=0.0,
        nullable=False,
        comment="Total cost of employment to company",
    )

    variance_from_budget_max: Mapped[float] = mapped_column(
        Numeric(15, 2),
        default=0.0,
        nullable=False,
    )
    is_within_budget: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reconciliation_status: Mapped[str] = mapped_column(
        String(50),
        default="compliant",
        nullable=False,
    )

    calculation_trace: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        nullable=False,
        comment="Auditable mathematical steps performed by code engine",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    # Relationships
    screening: Mapped[Screening] = relationship("Screening", back_populates="reconciliations")


class DocumentReconciliation(Base):
    """3-Way Document Reconciliation engine for back-office documents and exception tracking."""

    __tablename__ = "document_reconciliations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    screening_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("screenings.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    entity_type: Mapped[str] = mapped_column(
        String(100),
        default="candidate_verification",
        nullable=False,
        comment="Domain type: candidate_verification, contract_amendment, procurement_match",
    )

    # Three-way document references
    doc_a_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    doc_b_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    doc_c_reference: Mapped[str] = mapped_column(String(255), nullable=False)

    match_status: Mapped[str] = mapped_column(
        String(50),
        default="matched",
        nullable=False,
        index=True,
    )

    rules_evaluated: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        nullable=False,
        comment="Business rules, date validity, and clause overrides evaluated",
    )
    discrepancies: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=dict,
        nullable=False,
        comment="Discrepancies identified (e.g. expired document, mismatched dates or quantities)",
    )

    is_exception_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
