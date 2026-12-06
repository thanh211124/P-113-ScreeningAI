"""Database models cho hàng đợi trích xuất & sàng lọc CV bất đồng bộ (Background Worker)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.models.base import Base, TimestampMixin


class CVExtractionBatch(Base, TimestampMixin):
    """Một lô (batch) tải lên CV của người dùng, theo dõi tiến độ tổng thể theo thời gian thực."""

    __tablename__ = "cv_extraction_batches"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("job_descriptions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # queued | processing | completed | completed_with_errors | failed
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False, index=True)
    auto_shortlist: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    min_shortlist_score: Mapped[float] = mapped_column(Float, default=80.0, nullable=False)
    batch_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    # "prefer" (ưu tiên chấm & gắn nhãn XAI) | "strict" (lọc bắt buộc: chặn auto-shortlist nếu không đạt)
    batch_context_mode: Mapped[str] = mapped_column(String(16), default="prefer", nullable=False)

    total_files: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    auto_shortlisted_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    items: Mapped[list[CVExtractionItem]] = relationship(
        back_populates="batch",
        cascade="all, delete-orphan",
        order_by="CVExtractionItem.created_at",
    )


class CVExtractionItem(Base, TimestampMixin):
    """Từng file CV trong một batch, được background worker claim (FOR UPDATE SKIP LOCKED) và xử lý độc lập."""

    __tablename__ = "cv_extraction_items"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("cv_extraction_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("job_descriptions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    s3_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    file_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), default="application/pdf", nullable=False)
    attachments_meta: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)

    # queued | processing | processed | duplicate | failed
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False, index=True)
    stage_label: Mapped[str | None] = mapped_column(String(160), nullable=True)

    screening_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    masked_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    verdict: Mapped[str | None] = mapped_column(String(32), nullable=True)
    knockout_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_shortlisted: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    attachment_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    lease_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)

    batch: Mapped[CVExtractionBatch] = relationship(back_populates="items")
