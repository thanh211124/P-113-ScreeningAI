"""Seed or promote a default System Admin account (idempotent).

Usage:
    python scripts/seed_admin.py
    ADMIN_EMAIL=admin@company.local ADMIN_PASSWORD=Admin@123 python scripts/seed_admin.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from src.db.session import async_session_factory  # noqa: E402
from src.models.user import User, UserRole  # noqa: E402
from src.security.password import hash_password  # noqa: E402


async def main() -> None:
    email = os.getenv("ADMIN_EMAIL", "admin@company.local").strip().lower()
    password = os.getenv("ADMIN_PASSWORD", "Admin@123")
    full_name = os.getenv("ADMIN_FULL_NAME", "System Administrator")

    async with async_session_factory() as db:
        user = await db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(
                email=email,
                full_name=full_name,
                hashed_password=hash_password(password),
                role=UserRole.ADMIN,
                department="System Administration",
                is_active=True,
                is_verified=True,
            )
            db.add(user)
            await db.commit()
            print(f"[seed_admin] Created admin user: {email}")
        else:
            user.role = UserRole.ADMIN
            user.hashed_password = hash_password(password)
            user.is_active = True
            user.is_verified = True
            await db.commit()
            print(f"[seed_admin] Updated password and ensured active ADMIN: {email}")


if __name__ == "__main__":
    asyncio.run(main())
