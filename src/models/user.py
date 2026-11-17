from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.models.base import Base, TimestampMixin, utc_now

if TYPE_CHECKING:
    from src.models.hitl import HITLReview
    from src.models.interview import ManagerPreference
    from src.models.job import JobDescription


class UserRole(enum.StrEnum):
    RECRUITER = "recruiter"
    HR_MANAGER = "hr_manager"
    ADMIN = "admin"


class User(Base, TimestampMixin):
    """User account model supporting multi-role access (Recruiter, HR Manager, Admin)."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role_enum", values_callable=lambda x: [e.value for e in x]),
        default=UserRole.RECRUITER,
        nullable=False,
        index=True,
    )
    department: Mapped[str | None] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Relationships
    refresh_tokens: Mapped[list[RefreshToken]] = relationship(
        "RefreshToken", back_populates="user", cascade="all, delete-orphan"
    )
    created_jobs: Mapped[list[JobDescription]] = relationship(
        "JobDescription", back_populates="creator", foreign_keys="JobDescription.created_by_id"
    )
    reviews: Mapped[list[HITLReview]] = relationship(
        "HITLReview", back_populates="reviewer", foreign_keys="HITLReview.reviewer_id"
    )
    manager_preferences: Mapped[list[ManagerPreference]] = relationship(
        "ManagerPreference", back_populates="manager", cascade="all, delete-orphan"
    )


class RefreshToken(Base):
    """Refresh token storage for secure session handling and revocation."""

    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    # Relationships
    user: Mapped[User] = relationship("User", back_populates="refresh_tokens")
