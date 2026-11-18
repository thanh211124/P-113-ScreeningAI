"""Password hashing and verification utilities compatible with Spring Security BCrypt.

Spring Security's BCryptPasswordEncoder produces standard modular crypt format
BCrypt hashes ($2a$ or $2b$, 10 rounds). This module ensures 100% mutual
interoperability with existing Java user credentials.
"""

from __future__ import annotations

import bcrypt


def hash_password(password: str) -> str:
    """Hash password using BCrypt with 10 rounds (compatible with Spring Security)."""
    salt = bcrypt.gensalt(rounds=10)
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify plain password against a BCrypt hash from Python or Spring Security."""
    if not plain_password or not hashed_password:
        return False
    try:
        # Also support legacy SHA-256 seed hashes if present
        if not hashed_password.startswith(("$2a$", "$2b$", "$2y$")):
            import hashlib

            return hashlib.sha256(plain_password.encode("utf-8")).hexdigest() == hashed_password

        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except Exception:
        return False
