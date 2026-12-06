"""add batch_context and batch_context_mode to cv_extraction_batches

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-07 00:40:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f6a7b8c9d0e1"
down_revision: str | Sequence[str] | None = "e5f6a7b8c9d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("cv_extraction_batches", sa.Column("batch_context", sa.Text(), nullable=True))
    op.add_column(
        "cv_extraction_batches",
        sa.Column(
            "batch_context_mode",
            sa.String(length=16),
            nullable=False,
            server_default="prefer",
        ),
    )


def downgrade() -> None:
    op.drop_column("cv_extraction_batches", "batch_context_mode")
    op.drop_column("cv_extraction_batches", "batch_context")
