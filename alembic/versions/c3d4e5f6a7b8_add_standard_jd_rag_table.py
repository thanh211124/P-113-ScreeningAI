"""Add standard_jd_templates table with optional pgvector column for Standard JD RAG.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-11-26 20:05:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "c3d4e5f6a7b8"
down_revision: str | Sequence[str] | None = "b2c3d4e5f6a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "standard_jd_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("slug", sa.String(120), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("role_family", sa.String(100), nullable=False),
        sa.Column("level", sa.String(50), nullable=False),
        sa.Column("domain", sa.String(120), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.Column(
            "structured_criteria",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("rubric_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("embedding", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("embedding_model", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("slug", name="uq_standard_jd_templates_slug"),
    )
    op.create_index("ix_standard_jd_templates_slug", "standard_jd_templates", ["slug"])
    op.create_index("ix_standard_jd_templates_role_family", "standard_jd_templates", ["role_family"])
    op.create_index("ix_standard_jd_templates_level", "standard_jd_templates", ["level"])
    op.create_index("ix_standard_jd_templates_domain", "standard_jd_templates", ["domain"])

    # Bật pgvector nếu PostgreSQL hỗ trợ (Neon hỗ trợ sẵn); nếu local chưa cài extension thì bỏ qua an toàn
    op.execute(
        """
        DO $$
        BEGIN
            CREATE EXTENSION IF NOT EXISTS vector;
            ALTER TABLE standard_jd_templates ADD COLUMN IF NOT EXISTS embedding_vec vector(1536);
            CREATE INDEX IF NOT EXISTS ix_standard_jd_templates_embedding_vec_hnsw
                ON standard_jd_templates
                USING hnsw (embedding_vec vector_cosine_ops);
        EXCEPTION WHEN OTHERS THEN
            RAISE NOTICE 'pgvector extension unavailable, using JSONB/lexical RAG fallback: %', SQLERRM;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_index("ix_standard_jd_templates_domain", table_name="standard_jd_templates")
    op.drop_index("ix_standard_jd_templates_level", table_name="standard_jd_templates")
    op.drop_index("ix_standard_jd_templates_role_family", table_name="standard_jd_templates")
    op.drop_index("ix_standard_jd_templates_slug", table_name="standard_jd_templates")
    op.drop_table("standard_jd_templates")
