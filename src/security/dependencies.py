"""Security dependencies and cookie utilities for FastAPI routes."""

from __future__ import annotations

import uuid
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.db.session import get_db
from src.models.user import User, UserRole
from src.security.jwt import decode_access_token

security_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """Extract and validate JWT Bearer token, loading the corresponding active user."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="MISSING_ACCESS_TOKEN",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    try:
        payload = decode_access_token(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="EXPIRED_ACCESS_TOKEN",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="INVALID_ACCESS_TOKEN",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id_str = payload.get("userId")
    email = payload.get("sub")

    query = select(User)
    if user_id_str:
        try:
            u_id = uuid.UUID(user_id_str)
            query = query.where(User.id == u_id)
        except ValueError:
            query = query.where(User.email == email)
    else:
        query = query.where(User.email == email)

    result = await db.execute(query)
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="USER_NOT_FOUND",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="ACCOUNT_DISABLED",
        )

    return user


def require_role(*allowed_roles: UserRole | str):
    """Enforce endpoint authorization based on user roles."""
    normalized = [r.value.lower() if hasattr(r, "value") else str(r).lower() for r in allowed_roles]

    async def role_checker(current_user: Annotated[User, Depends(get_current_user)]) -> User:
        user_role = (
            current_user.role.value.lower() if hasattr(current_user.role, "value") else str(current_user.role).lower()
        )
        if user_role not in normalized and user_role != UserRole.ADMIN.value:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="FORBIDDEN_ROLE",
            )
        return current_user

    return role_checker


require_admin = require_role(UserRole.ADMIN)


# Cookie Management
def set_refresh_cookie(response: Response, raw_token: str) -> None:
    """Attach the HttpOnly refresh token cookie to the response."""
    settings = get_settings()
    max_age_seconds = settings.refresh_token_expire_days * 86400
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=raw_token,
        max_age=max_age_seconds,
        path=settings.refresh_cookie_path,
        secure=settings.refresh_cookie_secure,
        httponly=True,
        samesite=settings.refresh_cookie_samesite,
    )


def clear_refresh_cookie(response: Response) -> None:
    """Clear the refresh token cookie immediately."""
    settings = get_settings()
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=settings.refresh_cookie_path,
        secure=settings.refresh_cookie_secure,
        httponly=True,
        samesite=settings.refresh_cookie_samesite,
    )


def read_refresh_cookie(request: Request) -> str | None:
    """Read the refresh token string from request cookies."""
    settings = get_settings()
    return request.cookies.get(settings.refresh_cookie_name)
