"""Database initialization and migration runner for Neon PostgreSQL.

Applies:
- migrations/V1__init_schema.sql (Flyway-style core schema, enums, indexes, constraints)
- migrations/V2__seed_initial_data.sql (Roles, test accounts, ESCO/O*NET skills, sample JD)
"""

import asyncio
import logging
import sys
from pathlib import Path

from src.db.session import engine

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("db.init")

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"


async def run_sql_migration(file_path: Path):
    """Read and execute a raw SQL migration script using asyncpg's multi-statement support."""
    if not file_path.exists():
        raise FileNotFoundError(f"Migration file not found: {file_path}")

    logger.info("Applying SQL migration: %s", file_path.name)
    sql_script = file_path.read_text(encoding="utf-8")

    async with engine.begin() as conn:
        raw_conn = await conn.get_raw_connection()
        # raw_conn.driver_connection is the underlying asyncpg.Connection
        await raw_conn.driver_connection.execute(sql_script)

    logger.info("Successfully applied %s", file_path.name)


async def init_database(reset: bool = False):
    """Initialize database schema and seed data on Neon PostgreSQL."""
    try:
        if reset:
            logger.warning("Resetting public schema on Neon PostgreSQL...")
            async with engine.begin() as conn:
                raw_conn = await conn.get_raw_connection()
                await raw_conn.driver_connection.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            logger.info("Public schema reset completed.")

        # 1. Apply V1 Schema
        v1_path = MIGRATIONS_DIR / "V1__init_schema.sql"
        await run_sql_migration(v1_path)

        # 2. Apply V2 Seed Data
        v2_path = MIGRATIONS_DIR / "V2__seed_initial_data.sql"
        await run_sql_migration(v2_path)

        logger.info("Database initialization and migration completed successfully!")
    except Exception as exc:
        logger.exception("Database migration failed: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    reset_flag = "--reset" in sys.argv
    asyncio.run(init_database(reset=reset_flag))
