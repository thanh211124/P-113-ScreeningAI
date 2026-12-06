"""add resume_attachments table

Revision ID: a1b2c3d4e5f6
Revises: 801315cad5ed
Create Date: 2026-11-19 17:17:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | Sequence[str] | None = "801315cad5ed"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "resume_attachments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "resume_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("resumes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_path", sa.String(length=500), nullable=False),
        sa.Column("file_hash", sa.String(length=64), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mime_type", sa.String(length=100), nullable=False, server_default="application/pdf"),
        sa.Column("extracted_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("match_method", sa.String(length=50), nullable=False, server_default="folder"),
        sa.Column("match_confidence", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_resume_attachments_resume_id", "resume_attachments", ["resume_id"])
    op.create_index("ix_resume_attachments_storage_path", "resume_attachments", ["storage_path"])
    op.create_index("ix_resume_attachments_file_hash", "resume_attachments", ["file_hash"])


def downgrade() -> None:
    op.drop_index("ix_resume_attachments_file_hash", table_name="resume_attachments")
    op.drop_index("ix_resume_attachments_storage_path", table_name="resume_attachments")
    op.drop_index("ix_resume_attachments_resume_id", table_name="resume_attachments")
    op.drop_table("resume_attachments")
