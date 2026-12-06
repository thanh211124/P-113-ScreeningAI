from __future__ import annotations

import enum
import uuid
from datetime import date
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, Date, Enum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from src.models.screening import Screening


class ResumeStatus(enum.StrEnum):
    PENDING = "pending"
    PARSING = "parsing"
    PARSED = "parsed"
    FAILED = "failed"


class Candidate(Base, TimestampMixin):
    """Candidate model with anonymized identifier for unbiased screening."""

    __tablename__ = "candidates"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    # Masked code shown to recruiters to eliminate demographic / geographic bias
    masked_code: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        index=True,
        nullable=False,
    )

    # Protected PII (Personally Identifiable Information)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    gender: Mapped[str | None] = mapped_column(String(20), nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Professional profiles
    current_title: Mapped[str | None] = mapped_column(String(150), nullable=True)
    total_experience_years: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    highest_education: Mapped[str | None] = mapped_column(String(100), nullable=True)
    linkedin_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    github_url: Mapped[str | None] = mapped_column(String(255), nullable=True)

    is_blacklisted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Relationships
    resumes: Mapped[list[Resume]] = relationship("Resume", back_populates="candidate", cascade="all, delete-orphan")
    screenings: Mapped[list[Screening]] = relationship(
        "Screening", back_populates="candidate", cascade="all, delete-orphan"
    )


class Resume(Base, TimestampMixin):
    """Resume document model with raw OCR, anonymized representation, and token accounting."""

    __tablename__ = "resumes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("candidates.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), index=True, nullable=False)  # S3 Key (MinIO/S3)
    file_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)  # SHA-256 for dedup
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), default="application/pdf", nullable=False)

    # Text representations
    ocr_raw_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    anonymized_text: Mapped[str] = mapped_column(Text, default="", nullable=False)

    # Structured parsed data
    parsed_data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    status: Mapped[ResumeStatus] = mapped_column(
        Enum(ResumeStatus, name="resume_status_enum", values_callable=lambda x: [e.value for e in x]),
        default=ResumeStatus.PENDING,
        nullable=False,
        index=True,
    )
    parse_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Token control & cost estimation
    token_usage: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        default=lambda: {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "estimated_cost_usd": 0.0,
        },
        nullable=False,
    )

    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Relationships
    candidate: Mapped[Candidate] = relationship("Candidate", back_populates="resumes")
    screenings: Mapped[list[Screening]] = relationship(
        "Screening", back_populates="resume", cascade="all, delete-orphan"
    )
    attachment_records: Mapped[list[ResumeAttachment]] = relationship(
        "ResumeAttachment", back_populates="resume", cascade="all, delete-orphan"
    )

    # Aliases mapped to V1 columns for Object Storage (MinIO/S3) ergonomics
    @property
    def s3_key(self) -> str:
        return self.storage_path

    @s3_key.setter
    def s3_key(self, value: str) -> None:
        self.storage_path = value

    @property
    def file_name(self) -> str:
        return self.original_filename

    @property
    def file_size(self) -> int:
        return self.file_size_bytes

    @property
    def attachments(self) -> list[dict[str, Any]]:
        """Ưu tiên đọc từ bảng quan hệ `resume_attachments` nếu đã eager-load, fallback về JSONB parsed_data."""
        from sqlalchemy import inspect as sa_inspect

        state = sa_inspect(self)
        if "attachment_records" not in state.unloaded and self.attachment_records:
            return [
                {
                    "id": str(att.id),
                    "fileName": att.original_filename,
                    "s3Key": att.storage_path,
                    "fileSize": att.file_size_bytes,
                    "mimeType": att.mime_type,
                    "fileHash": att.file_hash,
                    "matchMethod": att.match_method,
                    "matchConfidence": att.match_confidence,
                }
                for att in self.attachment_records
            ]
        raw = (self.parsed_data or {}).get("attachments")
        return list(raw) if isinstance(raw, list) else []


class ResumeAttachment(Base, TimestampMixin):
    """Chứng chỉ / bằng cấp đính kèm (AWS, IELTS, bằng đại học...) được ghép tự động với CV chính."""

    __tablename__ = "resume_attachments"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    resume_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("resumes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), index=True, nullable=False)  # S3/R2 key
    file_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), default="application/pdf", nullable=False)
    extracted_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    match_method: Mapped[str] = mapped_column(
        String(50),
        default="folder",
        nullable=False,
        comment="Cách ghép chứng chỉ với CV: folder | pii_email | pii_phone | pii_name | filename_name",
    )
    match_confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)

    # Relationships
    resume: Mapped[Resume] = relationship("Resume", back_populates="attachment_records")


class ResumeDuplicateLog(Base, TimestampMixin):
    """Detection log for exact and near-duplicate CVs to identify fraud/re-application."""

    __tablename__ = "resume_duplicates"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    source_resume_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("resumes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    matched_resume_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("resumes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    similarity_score: Mapped[float] = mapped_column(Float, nullable=False)
    detection_type: Mapped[str] = mapped_column(
        String(50),
        default="exact_hash",
        nullable=False,
    )
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
