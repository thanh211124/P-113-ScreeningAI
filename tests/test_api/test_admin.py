"""Unit & API contract tests for Admin Console (RBAC, Users, RAG, AI Costs)."""

from __future__ import annotations

import uuid

import pytest
from fastapi import HTTPException

from src.main import app
from src.models.user import User, UserRole
from src.security.dependencies import require_admin, require_role
from src.services.ai_usage_service import estimate_ai_cost, resolve_model_pricing


def _fake_user(role: UserRole) -> User:
    return User(
        id=uuid.uuid4(),
        email=f"{role.value}@test.local",
        full_name=f"Test {role.value}",
        hashed_password="x",
        role=role,
        is_active=True,
        is_verified=True,
    )


def test_admin_routes_registered_on_fastapi_app():
    openapi_paths = app.openapi()["paths"]
    paths = set(openapi_paths.keys())
    assert "/api/admin/overview" in paths
    assert "/api/admin/users" in paths
    # Không cho phép xóa tài khoản người dùng (chỉ khóa/mở khóa)
    assert "delete" not in openapi_paths.get("/api/admin/users/{user_id}", {})
    assert "/api/admin/rag/templates" in paths
    assert "/api/admin/rag/templates/upload" in paths
    assert "/api/admin/rag/reindex" in paths
    assert "/api/admin/rag/search-test" in paths
    assert "/api/admin/ai-costs/summary" in paths
    assert "/api/admin/ai-costs/logs" in paths
    assert "/api/admin/ai-costs/openai-billing-config" in paths


@pytest.mark.asyncio
async def test_require_admin_blocks_recruiter_and_hr_manager():
    recruiter = _fake_user(UserRole.RECRUITER)
    hr_manager = _fake_user(UserRole.HR_MANAGER)
    admin = _fake_user(UserRole.ADMIN)

    with pytest.raises(HTTPException) as exc_rec:
        await require_admin(current_user=recruiter)
    assert exc_rec.value.status_code == 403
    assert exc_rec.value.detail == "FORBIDDEN_ROLE"

    with pytest.raises(HTTPException) as exc_mgr:
        await require_admin(current_user=hr_manager)
    assert exc_mgr.value.status_code == 403

    allowed = await require_admin(current_user=admin)
    assert allowed.id == admin.id


@pytest.mark.asyncio
async def test_require_role_allows_admin_override_for_hr_manager_routes():
    checker = require_role(UserRole.HR_MANAGER)
    admin = _fake_user(UserRole.ADMIN)
    recruiter = _fake_user(UserRole.RECRUITER)

    assert (await checker(current_user=admin)).id == admin.id
    with pytest.raises(HTTPException) as exc:
        await checker(current_user=recruiter)
    assert exc.value.status_code == 403


def test_estimate_ai_cost_deterministic():
    assert resolve_model_pricing("gpt-4o-mini") == (0.15, 0.60)
    assert resolve_model_pricing("openai/gpt-4o") == (2.50, 10.00)
    assert resolve_model_pricing("gpt-4o-mini-2024-07-18") == (0.15, 0.60)
    assert resolve_model_pricing("text-embedding-3-small") == (0.02, 0.0)
    # 1,000,000 input + 500,000 output on gpt-4o-mini => $0.15 + $0.30 = $0.45
    assert estimate_ai_cost("gpt-4o-mini", 1_000_000, 500_000) == 0.45
    # With 500,000 cached prompt tokens on gpt-4o-mini: 500k*0.15 + 500k*0.075 + 500k*0.60 = $0.4125
    assert estimate_ai_cost("gpt-4o-mini", 1_000_000, 500_000, cached_tokens=500_000) == 0.4125
    # Embeddings have 0 output cost
    assert estimate_ai_cost("text-embedding-3-small", 500_000, 0) == 0.01
    # Negative values clamped to 0
    assert estimate_ai_cost("gpt-4o-mini", -10, -5) == 0.0


def test_account_email_accepts_internal_local_and_rejects_invalid():
    from pydantic import ValidationError

    from src.api.auth import LoginRequest
    from src.schemas.admin import AdminUserCreateRequest

    login = LoginRequest(email="Admin@Company.Local", password="secret")
    assert login.email == "admin@company.local"

    created = AdminUserCreateRequest(
        fullName="HR Internal",
        email="hr.manager@company.local",
        password="Password@123",
    )
    assert created.email == "hr.manager@company.local"

    with pytest.raises(ValidationError):
        LoginRequest(email="not-an-email", password="secret")


def test_openai_billing_helpers():
    from src.services.openai_billing_service import (
        _extract_model_from_line_item,
        mask_api_key,
        matches_redacted_key,
    )

    assert _extract_model_from_line_item("gpt-4o-2024-08-06, input") == "gpt-4o-2024-08-06"
    assert _extract_model_from_line_item("gpt-4o-mini, output") == "gpt-4o-mini"
    assert mask_api_key("sk-admin-1234567890abcdef") == "sk-admin-...cdef"
    assert matches_redacted_key(
        "sk-proj-abc1234567890tTsA",
        "sk-proj-********************************************tTsA",
    )
    assert not matches_redacted_key(
        "sk-proj-abc1234567890tTsA",
        "sk-proj-********************************************VyQA",
    )


