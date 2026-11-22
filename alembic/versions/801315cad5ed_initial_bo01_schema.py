"""initial_bo01_schema

Revision ID: 801315cad5ed
Revises:
Create Date: 2026-11-17 18:59:00.310060
"""

from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.util.concurrency import await_only

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "801315cad5ed"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema using the master V1 SQL migration."""
    migration_file = Path(__file__).resolve().parents[2] / "migrations" / "V1__init_schema.sql"
    sql_content = migration_file.read_text(encoding="utf-8")
    # asyncpg supports multi-statement SQL through its raw connection,
    # while SQLAlchemy's prepared statements accept only one statement.
    raw_connection = op.get_bind().connection
    await_only(raw_connection.driver_connection.execute(sql_content))


def downgrade() -> None:
    """Downgrade schema in reverse foreign-key order."""
    tables = [
        "interview_questions",
        "interview_plans",
        "manager_preferences",
        "document_reconciliations",
        "compensation_reconciliations",
        "audit_logs",
        "hitl_reviews",
        "screenings",
        "resume_duplicates",
        "resumes",
        "candidates",
        "jd_skills",
        "job_descriptions",
        "standard_skills",
        "refresh_tokens",
        "users",
    ]
    for table in tables:
        op.execute(sa.text(f"DROP TABLE IF EXISTS {table} CASCADE;"))
