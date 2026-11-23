"""Add cv_extraction_batches and cv_extraction_items tables for async CV extraction worker.

Revision ID: b2c3d4e5f6a7
Revises: 0c463709dc64
Create Date: 2026-11-22 23:25:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b2c3d4e5f6a7"
down_revision: str | Sequence[str] | None = "0c463709dc64"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cv_extraction_batches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("job_descriptions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "uploaded_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("auto_shortlist", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("min_shortlist_score", sa.Float(), nullable=False, server_default="80"),
        sa.Column("total_files", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicate_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("auto_shortlisted_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_cv_extraction_batches_job_id", "cv_extraction_batches", ["job_id"])
    op.create_index("ix_cv_extraction_batches_status", "cv_extraction_batches", ["status"])

    op.create_table(
        "cv_extraction_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "batch_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("cv_extraction_batches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("job_descriptions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("s3_key", sa.String(length=500), nullable=True),
        sa.Column("file_hash", sa.String(length=64), nullable=True),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mime_type", sa.String(length=128), nullable=False, server_default="application/pdf"),
        sa.Column("attachments_meta", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("stage_label", sa.String(length=160), nullable=True),
        sa.Column("screening_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("masked_code", sa.String(length=64), nullable=True),
        sa.Column("overall_score", sa.Float(), nullable=True),
        sa.Column("verdict", sa.String(length=32), nullable=True),
        sa.Column("knockout_passed", sa.Boolean(), nullable=True),
        sa.Column("is_shortlisted", sa.Boolean(), nullable=True),
        sa.Column("attachment_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lease_token", sa.String(length=64), nullable=True),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_cv_extraction_items_batch_id", "cv_extraction_items", ["batch_id"])
    op.create_index("ix_cv_extraction_items_job_id", "cv_extraction_items", ["job_id"])
    op.create_index("ix_cv_extraction_items_status", "cv_extraction_items", ["status"])
    op.create_index("ix_cv_extraction_items_lease_until", "cv_extraction_items", ["lease_until"])


def downgrade() -> None:
    op.drop_index("ix_cv_extraction_items_lease_until", table_name="cv_extraction_items")
    op.drop_index("ix_cv_extraction_items_status", table_name="cv_extraction_items")
    op.drop_index("ix_cv_extraction_items_job_id", table_name="cv_extraction_items")
    op.drop_index("ix_cv_extraction_items_batch_id", table_name="cv_extraction_items")
    op.drop_table("cv_extraction_items")

    op.drop_index("ix_cv_extraction_batches_status", table_name="cv_extraction_batches")
    op.drop_index("ix_cv_extraction_batches_job_id", table_name="cv_extraction_batches")
    op.drop_table("cv_extraction_batches")
