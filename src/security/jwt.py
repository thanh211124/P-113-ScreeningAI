"""JWT and Refresh Token management compatible with Java Spring Security.

Generates and validates HS256 JWT tokens containing:
- sub: user email
- userId: user UUID/ID
- role: user role string
- iat / exp: standard timestamps
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

from src.config import get_settings


def create_access_token(
    user_id: str | Any,
    email: str,
    role: str,
    expires_delta: timedelta | None = None,
) -> str:
    """Generate an HS256 JWT access token compatible with Java io.jsonwebtoken."""
    settings = get_settings()
    now = datetime.now(UTC)

    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.jwt_expire_minutes)

    payload = {
        "sub": email,
        "userId": str(user_id),
        "role": str(role).upper(),
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }

    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate an HS256 JWT access token."""
    settings = get_settings()
    return jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=["HS256"],
        options={"require": ["sub", "exp"]},
    )


def generate_raw_refresh_token() -> str:
    """Generate a high-entropy 32-byte URL-safe raw refresh token."""
    return secrets.token_urlsafe(32)


def hash_refresh_token(raw_token: str) -> str:
    """Hash raw refresh token using SHA-256 hex digest for secure DB storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
