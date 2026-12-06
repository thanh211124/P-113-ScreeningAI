"""Authentication endpoints (Register, Login, Refresh, Logout, Current User)
migrated from Java Spring Security to FastAPI.
"""

from __future__ import annotations

import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.db.session import get_db
from src.models.base import utc_now
from src.models.user import RefreshToken, User, UserRole
from src.security import (
    clear_refresh_cookie,
    create_access_token,
    generate_raw_refresh_token,
    get_current_user,
    hash_password,
    hash_refresh_token,
    read_refresh_cookie,
    set_refresh_cookie,
    verify_google_id_token,
    verify_password,
)

router = APIRouter(tags=["Authentication"])


# -----------------------------------------------------------------------------
# DTO Schemas (camelCase serialized for 100% Java frontend contract parity)
# -----------------------------------------------------------------------------

_ACCOUNT_EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")


def validate_account_email(value: str) -> str:
    """Cho phép cả email chuẩn lẫn domain nội bộ (.local, .internal) nhưng chặn chuỗi sai định dạng."""
    cleaned = (value or "").strip().lower()
    if not cleaned or len(cleaned) > 150 or ".." in cleaned or not _ACCOUNT_EMAIL_RE.match(cleaned):
        raise ValueError("Địa chỉ email không hợp lệ.")
    return cleaned


AccountEmail = Annotated[str, AfterValidator(validate_account_email)]


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class RegisterRequest(CamelModel):
    full_name: str = Field(..., min_length=1, max_length=150, description="Họ và tên")
    email: AccountEmail = Field(..., description="Email đăng ký")
    password: str = Field(..., min_length=6, max_length=100, description="Mật khẩu (6-100 ký tự)")
    role: UserRole | None = Field(default=UserRole.RECRUITER, description="Vai trò (mặc định recruiter)")


class LoginRequest(CamelModel):
    email: AccountEmail = Field(..., description="Email đăng nhập")
    password: str = Field(..., description="Mật khẩu")


class GoogleLoginRequest(CamelModel):
    id_token: str = Field(..., description="Google OAuth ID Token")


class AuthResponse(CamelModel):
    access_token: str
    user_id: str
    email: str
    role: str


class CurrentUserResponse(CamelModel):
    id: str
    full_name: str
    email: str
    avatar_url: str | None = None
    role: str
    department: str | None = None
    created_at: datetime
    updated_at: datetime


# -----------------------------------------------------------------------------
# Helper Functions
# -----------------------------------------------------------------------------

async def issue_tokens(
    user: User,
    response: Response,
    db: AsyncSession,
) -> AuthResponse:
    """Issue JWT access token and rotate/create secure refresh token."""
    settings = get_settings()
    access_token = create_access_token(
        user_id=str(user.id),
        email=user.email,
        role=user.role.value if hasattr(user.role, "value") else str(user.role),
    )

    # Generate and persist raw refresh token
    raw_refresh = generate_raw_refresh_token()
    token_hash = hash_refresh_token(raw_refresh)
    expires_at = datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days)

    db_refresh_token = RefreshToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=expires_at,
        is_revoked=False,
    )
    db.add(db_refresh_token)
    await db.commit()

    set_refresh_cookie(response, raw_refresh)

    return AuthResponse(
        access_token=access_token,
        user_id=str(user.id),
        email=user.email,
        role=user.role.value if hasattr(user.role, "value") else str(user.role),
    )


# -----------------------------------------------------------------------------
# Endpoints
# -----------------------------------------------------------------------------

@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(
    request: RegisterRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthResponse:
    """Tạo tài khoản mới, trả về access token và lưu refresh token trong cookie."""
    settings = get_settings()
    if not settings.allow_public_registration and settings.app_env != "test":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="PUBLIC_REGISTRATION_DISABLED",
        )
    clean_email = request.email.strip().lower()

    # Prevent privilege escalation via self-registration:
    # - ADMIN role can never be self-assigned via public register endpoint.
    # - HR_MANAGER self-registration is blocked in production environment.
    requested_role = request.role or UserRole.RECRUITER
    if requested_role == UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="ADMIN_SELF_REGISTRATION_FORBIDDEN",
        )
    if requested_role == UserRole.HR_MANAGER and get_settings().app_env == "production":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="PRIVILEGED_ROLE_REGISTRATION_FORBIDDEN",
        )

    # Check duplicate email
    existing = await db.execute(select(User).where(User.email == clean_email))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="DUPLICATE_EMAIL",
        )

    # Hash with BCrypt (compatible with Spring Security)
    password_hash = hash_password(request.password)

    user = User(
        email=clean_email,
        hashed_password=password_hash,
        full_name=request.full_name.strip(),
        role=requested_role,
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    await db.flush()

    return await issue_tokens(user, response, db)


@router.post("/login", response_model=AuthResponse)
async def login(
    request: LoginRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthResponse:
    """Xác thực bằng email và mật khẩu, trả về access token và lưu refresh token trong cookie."""
    clean_email = request.email.strip().lower()

    result = await db.execute(select(User).where(User.email == clean_email))
    user = result.scalar_one_or_none()

    if not user or not verify_password(request.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="INVALID_CREDENTIALS",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="ACCOUNT_DISABLED",
        )

    return await issue_tokens(user, response, db)


@router.post("/google", response_model=AuthResponse)
async def login_with_google(
    request: GoogleLoginRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthResponse:
    """Xác thực Google ID token, tạo tài khoản nếu chưa tồn tại và trả về thông tin đăng nhập."""
    try:
        payload = verify_google_id_token(request.id_token)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    clean_email = payload["email"].strip().lower()
    full_name = payload.get("name") or clean_email.split("@")[0]

    # Find user by email
    result = await db.execute(select(User).where(User.email == clean_email))
    user = result.scalar_one_or_none()

    if user:
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="ACCOUNT_DISABLED",
            )
        # Sync full_name if not previously set (flushed to session, committed in issue_tokens)
        if not user.full_name and full_name:
            user.full_name = full_name
            await db.flush()
    else:
        # Auto-create user via Google OAuth (role recruiter by default)
        random_pw = secrets.token_urlsafe(32)
        user = User(
            email=clean_email,
            hashed_password=hash_password(random_pw),
            full_name=full_name,
            role=UserRole.RECRUITER,
            is_active=True,
            is_verified=True,
        )
        db.add(user)
        await db.flush()

    return await issue_tokens(user, response, db)


@router.post("/refresh", response_model=AuthResponse)
async def refresh_token(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthResponse:
    """Dùng refresh token trong cookie để cấp access token mới và xoay vòng refresh token."""
    raw_token = read_refresh_cookie(request)
    if not raw_token:
        clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="MISSING_REFRESH_TOKEN",
        )

    t_hash = hash_refresh_token(raw_token)
    stmt = (
        select(RefreshToken)
        .where(RefreshToken.token_hash == t_hash)
        .with_for_update()
    )
    res = await db.execute(stmt)
    token_record = res.scalar_one_or_none()

    now = utc_now()
    if not token_record or token_record.is_revoked or token_record.expires_at < now:
        clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="INVALID_REFRESH_TOKEN",
        )

    # Load associated user
    user_res = await db.execute(select(User).where(User.id == token_record.user_id))
    user = user_res.scalar_one_or_none()

    if not user or not user.is_active:
        token_record.is_revoked = True
        await db.commit()
        clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="ACCOUNT_DISABLED",
        )

    # Revoke old token atomically as part of token rotation
    token_record.is_revoked = True
    await db.flush()

    try:
        return await issue_tokens(user, response, db)
    except Exception:
        # Guarantee revocation is committed even if issuance fails, preventing reuse
        try:
            await db.commit()
        except Exception:
            await db.rollback()
        clear_refresh_cookie(response)
        raise


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Thu hồi refresh token của phiên hiện tại và xóa cookie đăng nhập."""
    raw_token = read_refresh_cookie(request)
    if raw_token:
        t_hash = hash_refresh_token(raw_token)
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == t_hash)
            .values(is_revoked=True)
        )
        await db.commit()

    clear_refresh_cookie(response)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Thu hồi toàn bộ refresh token của người dùng trên mọi thiết bị và xóa cookie hiện tại."""
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == current_user.id)
        .values(is_revoked=True)
    )
    await db.commit()
    clear_refresh_cookie(response)


@router.get("/me", response_model=CurrentUserResponse)
async def get_current_user_profile(
    current_user: Annotated[User, Depends(get_current_user)],
) -> CurrentUserResponse:
    """Trả về thông tin tài khoản đang đăng nhập từ access token."""
    return CurrentUserResponse(
        id=str(current_user.id),
        full_name=current_user.full_name,
        email=current_user.email,
        avatar_url=None,
        role=current_user.role.value if hasattr(current_user.role, "value") else str(current_user.role),
        department=current_user.department,
        created_at=current_user.created_at,
        updated_at=current_user.updated_at,
    )
