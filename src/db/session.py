"""Database session and connection management for PostgreSQL (Neon).

Features:
- Handles connection string normalization (postgresql:// -> postgresql+asyncpg://)
- Sanitizes Neon query params (sslmode, channel_binding) for asyncpg compatibility
- Configures async engine with connection pooling and pre-ping
- Provides async session dependency for FastAPI and standalone scripts
"""

import inspect
from collections.abc import AsyncGenerator
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from fastapi import Request
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from src.config import get_settings


def get_async_database_url(url: str) -> tuple[str, dict]:
    """Normalize database URL for asyncpg and configure SSL for Neon."""
    parsed = urlparse(url)
    scheme = parsed.scheme

    # Convert standard postgresql scheme to asyncpg
    if scheme in ("postgresql", "postgres"):
        scheme = "postgresql+asyncpg"

    query_params = parse_qs(parsed.query)

    # Clean query parameters for asyncpg compatibility
    # asyncpg expects ssl in connect_args, not as libpq query params
    needs_ssl = False
    if "sslmode" in query_params:
        mode = query_params.pop("sslmode")[0]
        if mode in ("require", "verify-ca", "verify-full"):
            needs_ssl = True
    if "ssl" in query_params:
        val = query_params.pop("ssl")[0]
        if val in ("require", "true", "1"):
            needs_ssl = True

    # Strip channel_binding as asyncpg does not support it directly in query
    query_params.pop("channel_binding", None)

    # Reconstruct cleaned URL
    new_query = urlencode(query_params, doseq=True)
    clean_url = urlunparse(
        (
            scheme,
            parsed.netloc,
            parsed.path,
            parsed.params,
            new_query,
            parsed.fragment,
        )
    )

    connect_args = {}
    if needs_ssl or "neon.tech" in clean_url:
        connect_args["ssl"] = "require"

    return clean_url, connect_args


settings = get_settings()
_db_url, _connect_args = get_async_database_url(settings.database_url)

engine = create_async_engine(
    _db_url,
    echo=settings.app_env == "development" and settings.log_level == "DEBUG",
    pool_size=10,
    max_overflow=10,
    pool_pre_ping=False,
    pool_recycle=240,
    connect_args=_connect_args,
)

async_session_factory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)

# Read-only AUTOCOMMIT engine/session factory (bỏ BEGIN/COMMIT RTT khi chỉ SELECT)
readonly_engine = engine.execution_options(isolation_level="AUTOCOMMIT")
async_read_session_factory = async_sessionmaker(
    bind=readonly_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency for obtaining an async database session."""
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def get_read_db(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """Read-only AUTOCOMMIT session (không gửi BEGIN/COMMIT thừa); tôn trọng test override của get_db."""
    override = request.app.dependency_overrides.get(get_db)
    if override is not None:
        result = override()
        if inspect.isasyncgen(result):
            try:
                async for item in result:
                    yield item
            finally:
                await result.aclose()
        else:
            yield await result
        return

    async with async_read_session_factory() as session:
        yield session
