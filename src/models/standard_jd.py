"""Standard JD Template model cho RAG trên thư viện JD chuẩn (pgvector + JSONB fallback)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, TimestampMixin


class StandardJDTemplate(Base, TimestampMixin):
    """Thư viện JD chuẩn theo ngành & cấp bậc phục vụ RAG cho JD Parser và CV Screening."""

    __tablename__ = "standard_jd_templates"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    role_family: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    level: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    domain: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    content_text: Mapped[str] = mapped_column(Text, nullable=False)
    structured_criteria: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    rubric_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # Lưu vector dạng JSONB để luôn chạy được kể cả DB chưa cài pgvector;
    # cột native `embedding_vec vector(1536)` được quản lý bổ sung trong migration Alembic cho Neon/pgvector.
    embedding: Mapped[list[float] | None] = mapped_column(JSONB, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(100), nullable=True)

    def __repr__(self) -> str:
        return f"<StandardJDTemplate(slug='{self.slug}', level='{self.level}', domain='{self.domain}')>"
