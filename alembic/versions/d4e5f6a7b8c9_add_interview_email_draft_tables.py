"""Add interview_slots, email_templates, email_drafts, and email_send_logs tables.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-11-28 09:15:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "d4e5f6a7b8c9"
down_revision: str | Sequence[str] | None = "c3d4e5f6a7b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "interview_slots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "screening_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("screenings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "interview_plan_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("interview_plans.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("round_name", sa.String(50), nullable=False, server_default="round1"),
        sa.Column("start_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_utc", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tz", sa.String(64), nullable=False, server_default="Asia/Ho_Chi_Minh"),
        sa.Column("mode", sa.String(20), nullable=False, server_default="online"),
        sa.Column("location_or_link", sa.String(500), nullable=False, server_default=""),
        sa.Column("room_name", sa.String(120), nullable=True),
        sa.Column(
            "interviewer_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "interviewer_names",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("ics_uid", sa.String(255), nullable=False),
        sa.Column("ics_sequence", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(30), nullable=False, server_default="scheduled"),
        sa.Column(
            "created_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_interview_slots_screening_id", "interview_slots", ["screening_id"])
    op.create_index("ix_interview_slots_start_utc", "interview_slots", ["start_utc"])

    op.create_table(
        "email_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("code", sa.String(100), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("round", sa.String(50), nullable=False, server_default="round1"),
        sa.Column("mode", sa.String(20), nullable=False, server_default="online"),
        sa.Column("locale", sa.String(10), nullable=False, server_default="vi"),
        sa.Column("subject_tpl", sa.String(500), nullable=False),
        sa.Column("body_tpl", sa.Text(), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False, server_default="personal"),
        sa.Column(
            "owner_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "parent_template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("email_templates.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_email_templates_code", "email_templates", ["code"])
    op.create_index("ix_email_templates_scope", "email_templates", ["scope"])
    op.create_index("ix_email_templates_owner_id", "email_templates", ["owner_id"])

    op.create_table(
        "email_drafts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "candidate_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("candidates.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "screening_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("screenings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "interview_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("interview_slots.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "source_template_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("email_templates.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("source_template_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("subject_tpl", sa.String(500), nullable=False),
        sa.Column("body_tpl", sa.Text(), nullable=False),
        sa.Column(
            "body_overrides",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column(
            "warnings_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("override_reason", sa.Text(), nullable=True),
        sa.Column(
            "history_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "cc_emails",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("selected_candidate_email", sa.String(255), nullable=True),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_email_drafts_candidate_id", "email_drafts", ["candidate_id"])
    op.create_index("ix_email_drafts_screening_id", "email_drafts", ["screening_id"])
    op.create_index("ix_email_drafts_interview_id", "email_drafts", ["interview_id"])
    op.create_index("ix_email_drafts_status", "email_drafts", ["status"])

    op.create_table(
        "email_send_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "draft_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("email_drafts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "interview_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("interview_slots.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("draft_version", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(120), nullable=False),
        sa.Column(
            "sent_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("to_ref", sa.String(255), nullable=False),
        sa.Column("provider_message_id", sa.String(255), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("rendered_snapshot_ref", sa.String(255), nullable=True),
        sa.UniqueConstraint("idempotency_key", name="uq_email_send_logs_idempotency_key"),
        sa.UniqueConstraint("interview_id", "draft_version", name="uq_email_send_interview_version"),
    )
    op.create_index("ix_email_send_logs_draft_id", "email_send_logs", ["draft_id"])
    op.create_index("ix_email_send_logs_interview_id", "email_send_logs", ["interview_id"])


def downgrade() -> None:
    op.drop_table("email_send_logs")
    op.drop_table("email_drafts")
    op.drop_table("email_templates")
    op.drop_table("interview_slots")
