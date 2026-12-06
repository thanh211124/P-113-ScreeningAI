"""Admin Console REST API: User Management, RAG & Document Governance, AI Cost Analytics."""

from __future__ import annotations

import io
import json
import logging
import re
import time
import unicodedata
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from src.api.interview_emails import invalidate_interviewer_cache
from src.config import get_settings
from src.db.session import get_db, get_read_db
from src.models.ai_usage import AIUsageLog
from src.models.candidate import Resume
from src.models.hitl import HITLReview
from src.models.job import JobDescription, JobStatus
from src.models.screening import Screening
from src.models.standard_jd import StandardJDTemplate
from src.models.user import RefreshToken, User, UserRole
from src.schemas.admin import (
    AdminOverviewOut,
    AdminResetPasswordRequest,
    AdminUserCreateRequest,
    AdminUserListOut,
    AdminUserOut,
    AdminUserUpdateRequest,
    AICostCampaignOut,
    AICostDailyPointOut,
    AICostFeatureBreakdownOut,
    AICostModelBreakdownOut,
    AICostSummaryOut,
    AIUsageLogItemOut,
    AIUsageLogListOut,
    ModelPricingItemOut,
    OpenAIBillingConfigOut,
    OpenAIBillingConfigRequest,
    OpenAIProjectKeyOut,
    RagReindexOut,
    RagReindexRequest,
    RagSearchMatchOut,
    RagSearchTestOut,
    RagSearchTestRequest,
    RagTemplateCreateRequest,
    RagTemplateDetailOut,
    RagTemplateListOut,
    RagTemplateSummaryOut,
    RagTemplateUpdateRequest,
)
from src.security.dependencies import invalidate_user_cache, require_admin
from src.security.password import hash_password
from src.services.ai_usage_service import (
    FEATURE_LABELS,
    MODEL_PRICING_PER_1M,
    backfill_historical_resume_usage,
    flush_pending_ai_usage,
)
from src.services.jd_rag_service import (
    _format_pgvector_literal,
    embed_text,
    invalidate_rag_cache,
    retrieve_standard_jds,
    seed_standard_jds,
)
from src.services.openai_billing_service import (
    fetch_openai_billing_snapshot,
    get_effective_admin_key,
    list_organization_api_keys,
    set_runtime_openai_admin_key,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["Admin Console"])

DB = Annotated[AsyncSession, Depends(get_db)]
ReadDB = Annotated[AsyncSession, Depends(get_read_db)]
AdminUser = Annotated[User, Depends(require_admin)]

_ADMIN_OVERVIEW_CACHE_TTL_SECONDS = 15.0
_ADMIN_OVERVIEW_CACHE: tuple[float, AdminOverviewOut] | None = None


def invalidate_admin_overview_cache() -> None:
    global _ADMIN_OVERVIEW_CACHE
    _ADMIN_OVERVIEW_CACHE = None


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------


def _slugify(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value.strip().lower().replace("đ", "d"))
    ascii_only = "".join(ch for ch in folded if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_only).strip("-")
    return slug[:100] or f"rag-doc-{uuid.uuid4().hex[:8]}"


async def _sync_pgvector_column(db: AsyncSession, template_id: uuid.UUID, vec: list[float] | None) -> None:
    if not vec:
        return
    try:
        async with db.begin_nested():
            await db.execute(
                text(
                    "UPDATE standard_jd_templates "
                    "SET embedding_vec = CAST(:vec AS vector) "
                    "WHERE id = :id"
                ),
                {"vec": _format_pgvector_literal(vec), "id": str(template_id)},
            )
    except Exception as exc:  # noqa: BLE001 — DB test không có pgvector vẫn chạy bình thường
        logger.debug("pgvector sync skipped for template %s: %s", template_id, exc)


def _template_to_summary(row: StandardJDTemplate) -> RagTemplateSummaryOut:
    criteria = row.structured_criteria or {}
    mandatory = criteria.get("mandatory_skills") or []
    emb = row.embedding if isinstance(row.embedding, list) else None
    return RagTemplateSummaryOut(
        id=str(row.id),
        slug=row.slug,
        title=row.title,
        role_family=row.role_family,
        level=row.level,
        domain=row.domain,
        summary=row.summary,
        has_embedding=bool(emb and len(emb) > 0),
        embedding_model=row.embedding_model,
        embedding_dim=len(emb) if emb else 0,
        mandatory_skills_count=len(mandatory) if isinstance(mandatory, list) else 0,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _template_to_detail(row: StandardJDTemplate) -> RagTemplateDetailOut:
    base = _template_to_summary(row)
    return RagTemplateDetailOut(
        **base.model_dump(),
        content_text=row.content_text,
        structured_criteria=row.structured_criteria or {},
        rubric_notes=row.rubric_notes or "",
    )


def _extract_uploaded_document_text(filename: str, raw_bytes: bytes) -> str:
    lower = (filename or "").lower()
    if lower.endswith(".pdf"):
        import pymupdf

        doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
        try:
            parts = [page.get_text("text").strip() for page in doc]
        finally:
            doc.close()
        return "\n\n".join(p for p in parts if p)
    if lower.endswith(".docx"):
        from docx import Document

        document = Document(io.BytesIO(raw_bytes))
        parts = [p.text.strip() for p in document.paragraphs if p.text and p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        return "\n".join(parts)
    if lower.endswith((".txt", ".md", ".json")):
        return raw_bytes.decode("utf-8", errors="replace").strip()
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="UNSUPPORTED_RAG_FILE_TYPE",
    )


async def _aggregate_historical_resume_ai(db: AsyncSession) -> tuple[float, int]:
    """Tổng hợp chi phí & token lịch sử lưu trong `resumes.token_usage` (JSONB)."""
    rows = (await db.scalars(select(Resume.token_usage))).all()
    total_cost = 0.0
    total_tokens = 0
    for usage in rows:
        if not isinstance(usage, dict):
            continue
        total_cost += float(usage.get("estimated_cost_usd") or 0.0)
        total_tokens += int(usage.get("total_tokens") or 0)
    return round(total_cost, 6), total_tokens


# -----------------------------------------------------------------------------
# 1. Overview
# -----------------------------------------------------------------------------


@router.get("/overview", response_model=AdminOverviewOut)
async def get_admin_overview(
    _: AdminUser,
    db: DB,
) -> AdminOverviewOut:
    global _ADMIN_OVERVIEW_CACHE
    settings = get_settings()
    now_mono = time.monotonic()
    if settings.app_env != "test" and _ADMIN_OVERVIEW_CACHE is not None and now_mono < _ADMIN_OVERVIEW_CACHE[0]:
        return _ADMIN_OVERVIEW_CACHE[1]
    since_30d = datetime.now(UTC) - timedelta(days=30)

    # Users stats
    role_rows = (
        await db.execute(select(User.role, User.is_active, func.count(User.id)).group_by(User.role, User.is_active))
    ).all()
    users_by_role: dict[str, int] = {"admin": 0, "hr_manager": 0, "recruiter": 0}
    active_users = 0
    inactive_users = 0
    for role_val, is_active_val, cnt in role_rows:
        role_key = role_val.value if hasattr(role_val, "value") else str(role_val)
        users_by_role[role_key] = users_by_role.get(role_key, 0) + int(cnt)
        if is_active_val:
            active_users += int(cnt)
        else:
            inactive_users += int(cnt)

    counts_row = (
        await db.execute(
            select(
                select(func.count(JobDescription.id)).scalar_subquery(),
                select(func.count(Resume.id)).scalar_subquery(),
                select(func.count(Screening.id)).scalar_subquery(),
                select(func.count(StandardJDTemplate.id)).scalar_subquery(),
                select(func.count(StandardJDTemplate.id))
                .where(StandardJDTemplate.embedding.is_not(None))
                .scalar_subquery(),
            )
        )
    ).one()
    total_campaigns = int(counts_row[0] or 0)
    total_resumes = int(counts_row[1] or 0)
    total_screenings = int(counts_row[2] or 0)
    total_rag = int(counts_row[3] or 0)
    embedded_rag = int(counts_row[4] or 0)

    # Đồng bộ log từ worker thread & backfill lịch sử (đã throttle 10 phút)
    await flush_pending_ai_usage(db)
    await backfill_historical_resume_usage(db)

    # AI usage stats (30d + all time từ single source of truth `ai_usage_logs`) trong 1 query
    log_stats = (
        await db.execute(
            select(
                func.coalesce(
                    func.sum(AIUsageLog.estimated_cost_usd).filter(AIUsageLog.created_at >= since_30d),
                    0.0,
                ),
                func.coalesce(
                    func.sum(AIUsageLog.total_tokens).filter(AIUsageLog.created_at >= since_30d),
                    0,
                ),
                func.count(AIUsageLog.id).filter(AIUsageLog.created_at >= since_30d),
                func.coalesce(func.sum(AIUsageLog.estimated_cost_usd), 0.0),
            )
        )
    ).one()

    ai_cost_30d = round(float(log_stats[0] or 0.0), 6)
    ai_tokens_30d = int(log_stats[1] or 0)
    ai_calls_30d = int(log_stats[2] or 0)
    ai_cost_all_time = round(float(log_stats[3] or 0.0), 6)

    # Nếu đã cấu hình OPENAI_ADMIN_API_KEY (sk-admin-...), ưu tiên hóa đơn thật từ OpenAI Platform
    billing_snap = await fetch_openai_billing_snapshot(days=30)
    billing_source = "local_telemetry"
    if billing_snap.synced:
        billing_source = "openai_org_api"
        ai_cost_30d = billing_snap.total_cost_usd
        ai_cost_all_time = max(billing_snap.all_time_cost_usd, ai_cost_30d)
        ai_tokens_30d = billing_snap.total_tokens
        ai_calls_30d = billing_snap.total_calls

    budget = float(settings.ai_monthly_budget_usd)
    usage_pct = round((ai_cost_30d / budget) * 100.0, 2) if budget > 0 else 0.0

    out = AdminOverviewOut(
        total_users=active_users + inactive_users,
        active_users=active_users,
        inactive_users=inactive_users,
        users_by_role=users_by_role,
        total_campaigns=total_campaigns,
        total_resumes=total_resumes,
        total_screenings=total_screenings,
        total_rag_templates=total_rag,
        embedded_rag_templates=embedded_rag,
        ai_cost_30d_usd=ai_cost_30d,
        ai_cost_all_time_usd=ai_cost_all_time,
        ai_tokens_30d=ai_tokens_30d,
        ai_calls_30d=ai_calls_30d,
        monthly_budget_usd=budget,
        budget_usage_pct=usage_pct,
        allow_public_registration=settings.allow_public_registration,
        billing_source=billing_source,
        openai_admin_synced=billing_snap.synced,
        tracked_api_key_name=billing_snap.tracked_api_key_name,
    )
    if settings.app_env != "test":
        _ADMIN_OVERVIEW_CACHE = (time.monotonic() + _ADMIN_OVERVIEW_CACHE_TTL_SECONDS, out)
    return out


# -----------------------------------------------------------------------------
# 2. User Management
# -----------------------------------------------------------------------------


@router.get("/users", response_model=AdminUserListOut)
async def list_admin_users(
    _: AdminUser,
    db: ReadDB,
    q: str | None = Query(default=None, max_length=120),
    role: UserRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
) -> AdminUserListOut:
    stmt = select(User)
    count_stmt = select(func.count(User.id))

    if q and q.strip():
        like = f"%{q.strip()}%"
        cond = or_(
            User.full_name.ilike(like),
            User.email.ilike(like),
            User.department.ilike(like),
        )
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    if role is not None:
        stmt = stmt.where(User.role == role)
        count_stmt = count_stmt.where(User.role == role)

    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
        count_stmt = count_stmt.where(User.is_active == is_active)

    total = int((await db.scalar(count_stmt)) or 0)
    users = (
        await db.scalars(stmt.order_by(User.created_at.desc()).offset((page - 1) * size).limit(size))
    ).all()

    user_ids = [u.id for u in users]
    campaigns_map: dict[uuid.UUID, int] = {}
    active_campaigns_map: dict[uuid.UUID, int] = {}
    reviews_map: dict[uuid.UUID, int] = {}
    if user_ids:
        c_rows = (
            await db.execute(
                select(JobDescription.created_by_id, func.count(JobDescription.id))
                .where(JobDescription.created_by_id.in_(user_ids))
                .group_by(JobDescription.created_by_id)
            )
        ).all()
        campaigns_map = {uid: int(cnt) for uid, cnt in c_rows if uid is not None}

        ac_rows = (
            await db.execute(
                select(JobDescription.created_by_id, func.count(JobDescription.id))
                .where(
                    JobDescription.created_by_id.in_(user_ids),
                    JobDescription.status == JobStatus.PUBLISHED,
                )
                .group_by(JobDescription.created_by_id)
            )
        ).all()
        active_campaigns_map = {uid: int(cnt) for uid, cnt in ac_rows if uid is not None}

        r_rows = (
            await db.execute(
                select(HITLReview.reviewer_id, func.count(HITLReview.id))
                .where(HITLReview.reviewer_id.in_(user_ids))
                .group_by(HITLReview.reviewer_id)
            )
        ).all()
        reviews_map = {uid: int(cnt) for uid, cnt in r_rows if uid is not None}

    items = [
        AdminUserOut(
            id=str(u.id),
            email=u.email,
            full_name=u.full_name,
            role=u.role.value if hasattr(u.role, "value") else str(u.role),
            department=u.department,
            is_active=u.is_active,
            is_verified=u.is_verified,
            campaigns_count=campaigns_map.get(u.id, 0),
            active_campaigns_count=active_campaigns_map.get(u.id, 0),
            reviews_count=reviews_map.get(u.id, 0),
            created_at=u.created_at,
            updated_at=u.updated_at,
        )
        for u in users
    ]
    return AdminUserListOut(items=items, total=total, page=page, size=size)


@router.post("/users", response_model=AdminUserOut, status_code=status.HTTP_201_CREATED)
async def create_admin_user(
    payload: AdminUserCreateRequest,
    _: AdminUser,
    db: DB,
) -> AdminUserOut:
    clean_email = payload.email.strip().lower()
    existing = await db.scalar(select(User).where(User.email == clean_email))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="DUPLICATE_EMAIL")

    user = User(
        email=clean_email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role=payload.role,
        department=payload.department.strip() if payload.department else None,
        is_active=payload.is_active,
        is_verified=True,
    )
    db.add(user)
    await db.commit()
    invalidate_user_cache(user.id)
    invalidate_interviewer_cache()
    invalidate_admin_overview_cache()
    await db.refresh(user)

    return AdminUserOut(
        id=str(user.id),
        email=user.email,
        full_name=user.full_name,
        role=user.role.value if hasattr(user.role, "value") else str(user.role),
        department=user.department,
        is_active=user.is_active,
        is_verified=user.is_verified,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


@router.patch("/users/{user_id}", response_model=AdminUserOut)
async def update_admin_user(
    user_id: uuid.UUID,
    payload: AdminUserUpdateRequest,
    admin_user: AdminUser,
    db: DB,
) -> AdminUserOut:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="USER_NOT_FOUND")

    if user.id == admin_user.id:
        if payload.is_active is False:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="CANNOT_DEACTIVATE_SELF")
        if payload.role is not None and payload.role != UserRole.ADMIN:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="CANNOT_DEMOTE_SELF")

    active_campaigns_count = int(
        (
            await db.scalar(
                select(func.count(JobDescription.id)).where(
                    JobDescription.created_by_id == user.id,
                    JobDescription.status == JobStatus.PUBLISHED,
                )
            )
        )
        or 0
    )

    if payload.is_active is False and active_campaigns_count > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Không thể khóa tài khoản vì đang có {active_campaigns_count} đợt tuyển dụng còn hoạt động. "
                "Vui lòng đóng các đợt tuyển dụng trước."
            ),
        )

    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.role is not None:
        user.role = payload.role
    if payload.department is not None:
        user.department = payload.department.strip() or None
    if payload.is_active is not None:
        user.is_active = payload.is_active
        if not payload.is_active:
            await db.execute(
                update(RefreshToken).where(RefreshToken.user_id == user.id).values(is_revoked=True)
            )

    await db.commit()
    invalidate_user_cache(user.id)
    invalidate_interviewer_cache()
    invalidate_admin_overview_cache()
    await db.refresh(user)
    return AdminUserOut(
        id=str(user.id),
        email=user.email,
        full_name=user.full_name,
        role=user.role.value if hasattr(user.role, "value") else str(user.role),
        department=user.department,
        is_active=user.is_active,
        is_verified=user.is_verified,
        active_campaigns_count=active_campaigns_count,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


@router.post("/users/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_user_password(
    user_id: uuid.UUID,
    payload: AdminResetPasswordRequest,
    _: AdminUser,
    db: DB,
) -> None:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="USER_NOT_FOUND")
    user.hashed_password = hash_password(payload.new_password)
    await db.execute(update(RefreshToken).where(RefreshToken.user_id == user.id).values(is_revoked=True))
    await db.commit()
    invalidate_user_cache(user.id)
    invalidate_interviewer_cache()


# -----------------------------------------------------------------------------
# 3. RAG & Document Management
# -----------------------------------------------------------------------------


@router.get("/rag/templates", response_model=RagTemplateListOut)
async def list_rag_templates(
    _: AdminUser,
    db: ReadDB,
    q: str | None = Query(default=None, max_length=150),
    role_family: str | None = Query(default=None, max_length=100),
    level: str | None = Query(default=None, max_length=50),
) -> RagTemplateListOut:
    settings = get_settings()
    all_rows = (
        await db.scalars(
            select(StandardJDTemplate)
            .options(defer(StandardJDTemplate.content_text), defer(StandardJDTemplate.rubric_notes))
            .order_by(StandardJDTemplate.updated_at.desc())
        )
    ).all()
    role_families = sorted({r.role_family for r in all_rows if r.role_family})
    levels = sorted({r.level for r in all_rows if r.level})
    embedded_total = sum(1 for r in all_rows if isinstance(r.embedding, list) and len(r.embedding) > 0)

    filtered = all_rows
    if q and q.strip():
        needle = q.strip().lower()
        filtered = [
            r
            for r in filtered
            if needle in r.title.lower()
            or needle in r.slug.lower()
            or needle in r.domain.lower()
            or needle in r.summary.lower()
        ]
    if role_family:
        filtered = [r for r in filtered if r.role_family == role_family]
    if level:
        filtered = [r for r in filtered if r.level == level]

    return RagTemplateListOut(
        items=[_template_to_summary(r) for r in filtered],
        total=len(filtered),
        embedded_total=embedded_total,
        role_families=role_families,
        levels=levels,
        embedding_model_config=settings.rag_embedding_model,
    )


@router.get("/rag/templates/{template_id}", response_model=RagTemplateDetailOut)
async def get_rag_template_detail(
    template_id: uuid.UUID,
    _: AdminUser,
    db: ReadDB,
) -> RagTemplateDetailOut:
    row = await db.get(StandardJDTemplate, template_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RAG_TEMPLATE_NOT_FOUND")
    return _template_to_detail(row)


@router.post("/rag/templates", response_model=RagTemplateDetailOut, status_code=status.HTTP_201_CREATED)
async def create_rag_template(
    payload: RagTemplateCreateRequest,
    _: AdminUser,
    db: DB,
) -> RagTemplateDetailOut:
    settings = get_settings()
    slug = _slugify(payload.slug or payload.title)
    existing = await db.scalar(select(StandardJDTemplate).where(StandardJDTemplate.slug == slug))
    if existing is not None:
        slug = f"{slug[:90]}-{uuid.uuid4().hex[:6]}"

    vec: list[float] | None = None
    if payload.compute_embedding:
        vec = await embed_text(f"{payload.title}\n{payload.summary}\n{payload.content_text}")

    row = StandardJDTemplate(
        slug=slug,
        title=payload.title.strip(),
        role_family=payload.role_family.strip(),
        level=payload.level.strip(),
        domain=payload.domain.strip(),
        summary=payload.summary.strip(),
        content_text=payload.content_text.strip(),
        structured_criteria=payload.structured_criteria,
        rubric_notes=payload.rubric_notes.strip(),
        embedding=vec,
        embedding_model=settings.rag_embedding_model if vec else None,
    )
    db.add(row)
    await db.flush()
    await _sync_pgvector_column(db, row.id, vec)
    await db.commit()
    invalidate_rag_cache()
    invalidate_admin_overview_cache()
    await db.refresh(row)
    return _template_to_detail(row)


@router.post("/rag/templates/upload", response_model=RagTemplateDetailOut, status_code=status.HTTP_201_CREATED)
async def upload_rag_document(
    _: AdminUser,
    db: DB,
    file: UploadFile = File(...),
    title: str = Form(...),
    role_family: str = Form(default="general"),
    level: str = Form(default="middle"),
    domain: str = Form(default="general"),
    summary: str = Form(default=""),
    rubric_notes: str = Form(default=""),
    mandatory_skills: str = Form(default=""),
    compute_embedding: bool = Form(default=True),
) -> RagTemplateDetailOut:
    raw = await file.read()
    if not raw or len(raw) > 10 * 1024 * 1024:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="INVALID_FILE_SIZE")

    extracted_text = _extract_uploaded_document_text(file.filename or "", raw)
    if len(extracted_text.strip()) < 10:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="EMPTY_DOCUMENT_TEXT")

    skills_list = [s.strip() for s in re.split(r"[,;\n]+", mandatory_skills) if s.strip()]
    structured: dict[str, Any] = {"mandatory_skills": skills_list, "source_filename": file.filename}
    if (file.filename or "").lower().endswith(".json"):
        try:
            parsed_json = json.loads(extracted_text)
            if isinstance(parsed_json, dict) and isinstance(parsed_json.get("structured_criteria"), dict):
                structured = parsed_json["structured_criteria"]
        except json.JSONDecodeError:
            pass

    auto_summary = summary.strip() or extracted_text[:320].replace("\n", " ").strip()
    req = RagTemplateCreateRequest(
        title=title.strip(),
        role_family=role_family.strip(),
        level=level.strip(),
        domain=domain.strip(),
        summary=auto_summary,
        content_text=extracted_text,
        structured_criteria=structured,
        rubric_notes=rubric_notes.strip(),
        compute_embedding=compute_embedding,
    )
    return await create_rag_template(req, _, db)


@router.patch("/rag/templates/{template_id}", response_model=RagTemplateDetailOut)
async def update_rag_template(
    template_id: uuid.UUID,
    payload: RagTemplateUpdateRequest,
    _: AdminUser,
    db: DB,
) -> RagTemplateDetailOut:
    settings = get_settings()
    row = await db.get(StandardJDTemplate, template_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RAG_TEMPLATE_NOT_FOUND")

    text_changed = False
    if payload.title is not None:
        row.title = payload.title.strip()
        text_changed = True
    if payload.role_family is not None:
        row.role_family = payload.role_family.strip()
    if payload.level is not None:
        row.level = payload.level.strip()
    if payload.domain is not None:
        row.domain = payload.domain.strip()
    if payload.summary is not None:
        row.summary = payload.summary.strip()
        text_changed = True
    if payload.content_text is not None:
        row.content_text = payload.content_text.strip()
        text_changed = True
    if payload.structured_criteria is not None:
        row.structured_criteria = payload.structured_criteria
    if payload.rubric_notes is not None:
        row.rubric_notes = payload.rubric_notes.strip()

    if payload.recompute_embedding and (text_changed or not row.embedding):
        vec = await embed_text(f"{row.title}\n{row.summary}\n{row.content_text}")
        if vec:
            row.embedding = vec
            row.embedding_model = settings.rag_embedding_model
            await db.flush()
            await _sync_pgvector_column(db, row.id, vec)

    await db.commit()
    invalidate_rag_cache()
    invalidate_admin_overview_cache()
    await db.refresh(row)
    return _template_to_detail(row)


@router.delete("/rag/templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rag_template(
    template_id: uuid.UUID,
    _: AdminUser,
    db: DB,
) -> None:
    row = await db.get(StandardJDTemplate, template_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RAG_TEMPLATE_NOT_FOUND")
    await db.delete(row)
    await db.commit()
    invalidate_rag_cache()
    invalidate_admin_overview_cache()


@router.post("/rag/reindex", response_model=RagReindexOut)
async def reindex_rag_library(
    payload: RagReindexRequest,
    _: AdminUser,
    db: DB,
) -> RagReindexOut:
    settings = get_settings()
    seeded = 0
    if payload.seed_from_json:
        seeded = await seed_standard_jds(
            db,
            compute_embeddings=True,
            force_recompute=payload.force_recompute,
        )

    rows = (await db.scalars(select(StandardJDTemplate))).all()
    reindexed = 0
    for row in rows:
        has_emb = isinstance(row.embedding, list) and len(row.embedding) > 0
        if payload.force_recompute or not has_emb:
            vec = await embed_text(f"{row.title}\n{row.summary}\n{row.content_text}")
            if vec:
                row.embedding = vec
                row.embedding_model = settings.rag_embedding_model
                await db.flush()
                await _sync_pgvector_column(db, row.id, vec)
                reindexed += 1

    await db.commit()
    invalidate_rag_cache()
    invalidate_admin_overview_cache()
    refreshed = (await db.scalars(select(StandardJDTemplate))).all()
    embedded_count = sum(1 for r in refreshed if isinstance(r.embedding, list) and len(r.embedding) > 0)
    return RagReindexOut(
        seeded=seeded,
        reindexed=reindexed,
        total_templates=len(refreshed),
        embedded_templates=embedded_count,
    )


@router.post("/rag/search-test", response_model=RagSearchTestOut)
async def test_rag_retrieval(
    payload: RagSearchTestRequest,
    _: AdminUser,
    db: DB,
) -> RagSearchTestOut:
    total = int((await db.scalar(select(func.count(StandardJDTemplate.id)))) or 0)
    matches = await retrieve_standard_jds(
        payload.query,
        db=db,
        role_family=payload.role_family,
        level=payload.level,
        top_k=payload.top_k,
    )
    return RagSearchTestOut(
        matches=[
            RagSearchMatchOut(
                slug=m.slug,
                title=m.title,
                role_family=m.role_family,
                level=m.level,
                domain=m.domain,
                summary=m.summary,
                similarity=round(float(m.similarity), 4),
                retrieval_mode=m.retrieval_mode,
                mandatory_skills=list(m.mandatory_skills),
                rubric_notes=m.rubric_notes,
            )
            for m in matches
        ],
        total_searched=total,
    )


# -----------------------------------------------------------------------------
# 4. AI Cost & Token Governance
# -----------------------------------------------------------------------------


@router.get("/ai-costs/summary", response_model=AICostSummaryOut)
async def get_ai_cost_summary(
    _: AdminUser,
    db: DB,
    days: int = Query(default=30, ge=1, le=365),
    refresh: bool = Query(default=False),
) -> AICostSummaryOut:
    settings = get_settings()
    now = datetime.now(UTC)
    since = now - timedelta(days=days)

    await flush_pending_ai_usage(db)
    await backfill_historical_resume_usage(db)

    logs = (
        await db.scalars(
            select(AIUsageLog).where(AIUsageLog.created_at >= since).order_by(AIUsageLog.created_at.asc())
        )
    ).all()
    all_time_local_cost = float(
        (await db.scalar(select(func.coalesce(func.sum(AIUsageLog.estimated_cost_usd), 0.0)))) or 0.0
    )

    hist_cost = 0.0
    hist_tokens = 0

    daily_map: dict[str, dict[str, Any]] = {}
    for offset in range(min(days, 30)):
        day_str = (now - timedelta(days=min(days, 30) - 1 - offset)).strftime("%Y-%m-%d")
        daily_map[day_str] = {"cost": 0.0, "tokens": 0, "calls": 0}

    feature_map: dict[str, dict[str, Any]] = defaultdict(lambda: {"cost": 0.0, "tokens": 0, "calls": 0})
    model_map: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"cost": 0.0, "prompt": 0, "completion": 0, "total": 0, "calls": 0}
    )
    campaign_map: dict[uuid.UUID, dict[str, Any]] = defaultdict(lambda: {"cost": 0.0, "tokens": 0, "calls": 0})

    total_cost = 0.0
    prompt_tokens = 0
    completion_tokens = 0
    total_tokens = 0
    total_calls = len(logs)

    for row in logs:
        cost = float(row.estimated_cost_usd or 0.0)
        p_tok = int(row.prompt_tokens or 0)
        c_tok = int(row.completion_tokens or 0)
        t_tok = int(row.total_tokens or (p_tok + c_tok))

        total_cost += cost
        prompt_tokens += p_tok
        completion_tokens += c_tok
        total_tokens += t_tok

        day_key = row.created_at.astimezone(UTC).strftime("%Y-%m-%d")
        if day_key not in daily_map:
            daily_map[day_key] = {"cost": 0.0, "tokens": 0, "calls": 0}
        daily_map[day_key]["cost"] += cost
        daily_map[day_key]["tokens"] += t_tok
        daily_map[day_key]["calls"] += 1

        feature_map[row.feature]["cost"] += cost
        feature_map[row.feature]["tokens"] += t_tok
        feature_map[row.feature]["calls"] += 1

        model_map[row.model]["cost"] += cost
        model_map[row.model]["prompt"] += p_tok
        model_map[row.model]["completion"] += c_tok
        model_map[row.model]["total"] += t_tok
        model_map[row.model]["calls"] += 1

        if row.campaign_id is not None:
            campaign_map[row.campaign_id]["cost"] += cost
            campaign_map[row.campaign_id]["tokens"] += t_tok
            campaign_map[row.campaign_id]["calls"] += 1

    # Load campaign titles for top campaigns
    top_campaigns: list[AICostCampaignOut] = []
    if campaign_map:
        c_ids = list(campaign_map.keys())
        c_rows = (
            await db.execute(
                select(JobDescription.id, JobDescription.title, JobDescription.department).where(
                    JobDescription.id.in_(c_ids)
                )
            )
        ).all()
        c_info = {cid: (title, dept) for cid, title, dept in c_rows}
        for cid, stats in sorted(campaign_map.items(), key=lambda kv: kv[1]["cost"], reverse=True)[:8]:
            title, dept = c_info.get(cid, ("Chiến dịch đã xóa", None))
            top_campaigns.append(
                AICostCampaignOut(
                    campaign_id=str(cid),
                    campaign_title=title,
                    department=dept,
                    cost_usd=round(stats["cost"], 6),
                    tokens=stats["tokens"],
                    calls=stats["calls"],
                )
            )

    # Nếu có OpenAI Organization Admin Key (`sk-admin-...`), ghi đè số tiền, token, daily chart & model bằng số thật từ OpenAI
    billing_snap = await fetch_openai_billing_snapshot(days=days, force_refresh=refresh)
    billing_source = "local_telemetry"
    all_time_cost = round(all_time_local_cost, 6)

    if billing_snap.synced:
        billing_source = "openai_org_api"
        total_cost = billing_snap.total_cost_usd
        all_time_cost = max(billing_snap.all_time_cost_usd, total_cost)
        prompt_tokens = billing_snap.prompt_tokens
        completion_tokens = billing_snap.completion_tokens
        total_tokens = billing_snap.total_tokens
        total_calls = billing_snap.total_calls

        # Ghi đè daily_map theo dữ liệu thật của OpenAI
        for d_key in list(daily_map.keys()):
            daily_map[d_key] = {"cost": 0.0, "tokens": 0, "calls": 0}
        for d_key, oai_day in billing_snap.daily_map.items():
            daily_map[d_key] = {
                "cost": float(oai_day.get("cost") or 0.0),
                "tokens": int(oai_day.get("tokens") or 0),
                "calls": int(oai_day.get("calls") or 0),
            }
        model_map = defaultdict(
            lambda: {"cost": 0.0, "prompt": 0, "completion": 0, "total": 0, "calls": 0},
            billing_snap.model_map,
        )

    by_feature = [
        AICostFeatureBreakdownOut(
            feature=feat,
            label=FEATURE_LABELS.get(feat, feat),
            cost_usd=round(stats["cost"], 6),
            tokens=stats["tokens"],
            calls=stats["calls"],
            share_pct=round((stats["cost"] / max(sum(v["cost"] for v in feature_map.values()), 1e-9)) * 100.0, 2)
            if feature_map
            else 0.0,
        )
        for feat, stats in sorted(feature_map.items(), key=lambda kv: kv[1]["cost"], reverse=True)
    ]

    by_model = [
        AICostModelBreakdownOut(
            model=mdl,
            cost_usd=round(stats["cost"], 6),
            prompt_tokens=stats["prompt"],
            completion_tokens=stats["completion"],
            total_tokens=stats["total"],
            calls=stats["calls"],
        )
        for mdl, stats in sorted(model_map.items(), key=lambda kv: kv[1]["cost"], reverse=True)
    ]

    daily_series = [
        AICostDailyPointOut(
            date=day_str,
            cost_usd=round(stats["cost"], 6),
            tokens=stats["tokens"],
            calls=stats["calls"],
        )
        for day_str, stats in sorted(daily_map.items())
    ]

    budget = float(settings.ai_monthly_budget_usd)
    effective_cost = round(total_cost, 6)
    usage_pct = round((effective_cost / budget) * 100.0, 2) if budget > 0 else 0.0

    pricing_table = [
        ModelPricingItemOut(
            model=mdl,
            input_per_1m_usd=in_p,
            output_per_1m_usd=out_p,
        )
        for mdl, (in_p, out_p) in MODEL_PRICING_PER_1M.items()
    ]

    return AICostSummaryOut(
        days=days,
        total_cost_usd=effective_cost,
        total_tokens=total_tokens,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_calls=total_calls,
        avg_cost_per_call_usd=round(effective_cost / total_calls, 6) if total_calls > 0 else 0.0,
        monthly_budget_usd=budget,
        budget_usage_pct=usage_pct,
        historical_resume_cost_usd=hist_cost,
        historical_resume_tokens=hist_tokens,
        all_time_cost_usd=all_time_cost,
        billing_source=billing_source,
        openai_admin_configured=billing_snap.configured,
        openai_admin_synced=billing_snap.synced,
        openai_key_hint=billing_snap.key_hint,
        openai_sync_error=billing_snap.error_message,
        tracked_api_key_id=billing_snap.tracked_api_key_id,
        tracked_api_key_name=billing_snap.tracked_api_key_name,
        current_month_cost_usd=billing_snap.current_month_cost_usd,
        daily_series=daily_series,
        by_feature=by_feature,
        by_model=by_model,
        top_campaigns=top_campaigns,
        pricing_table=pricing_table,
    )


def _upsert_env_vars(env_path: Path, updates: dict[str, str]) -> None:
    lines: list[str] = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()
    seen: set[str] = set()
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        matched_key = None
        for k in updates:
            if stripped.startswith(f"{k}="):
                matched_key = k
                break
        if matched_key is not None:
            new_lines.append(f"{matched_key}={updates[matched_key]}")
            seen.add(matched_key)
        else:
            new_lines.append(line)
    for k, v in updates.items():
        if k not in seen:
            new_lines.append(f"{k}={v}")
    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


@router.get("/ai-costs/openai-keys", response_model=list[OpenAIProjectKeyOut])
async def list_openai_keys_for_admin(
    _: AdminUser,
) -> list[OpenAIProjectKeyOut]:
    items = await list_organization_api_keys(force_refresh=False)
    return [
        OpenAIProjectKeyOut(
            key_id=i.key_id,
            name=i.name,
            redacted_value=i.redacted_value,
            project_id=i.project_id,
            project_name=i.project_name,
            matches_app_key=i.matches_app_key,
        )
        for i in items
    ]


@router.post("/ai-costs/openai-billing-config", response_model=OpenAIBillingConfigOut)
async def configure_openai_billing_key(
    payload: OpenAIBillingConfigRequest,
    _: AdminUser,
) -> OpenAIBillingConfigOut:
    existing_admin_key, existing_proj, existing_key_id = get_effective_admin_key()
    clean_key = (
        payload.admin_api_key.strip()
        if payload.admin_api_key is not None and payload.admin_api_key.strip()
        else existing_admin_key
    )
    clean_proj = (payload.project_id.strip() if payload.project_id is not None else existing_proj)
    clean_api_key_id = (payload.api_key_id or existing_key_id or "auto").strip()

    set_runtime_openai_admin_key(clean_key, clean_proj, clean_api_key_id)
    snap = await fetch_openai_billing_snapshot(days=30, force_refresh=True)

    if payload.persist_to_env and snap.synced:
        try:
            env_file = Path(__file__).resolve().parents[2] / ".env"
            _upsert_env_vars(
                env_file,
                {
                    "OPENAI_ADMIN_API_KEY": clean_key,
                    "OPENAI_ORG_PROJECT_ID": clean_proj,
                    "OPENAI_ORG_API_KEY_ID": clean_api_key_id,
                },
            )
            get_settings.cache_clear()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not persist OPENAI_ADMIN_API_KEY to .env: %s", exc)

    return OpenAIBillingConfigOut(
        configured=snap.configured,
        synced=snap.synced,
        key_hint=snap.key_hint,
        tracked_api_key_id=snap.tracked_api_key_id,
        tracked_api_key_name=snap.tracked_api_key_name,
        total_cost_30d_usd=snap.total_cost_usd,
        all_time_cost_usd=snap.all_time_cost_usd,
        error_message=snap.error_message,
    )


@router.get("/ai-costs/logs", response_model=AIUsageLogListOut)
async def list_ai_usage_logs(
    _: AdminUser,
    db: DB,
    feature: str | None = Query(default=None, max_length=64),
    model: str | None = Query(default=None, max_length=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    days: int = Query(default=30, ge=1, le=365),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=25, ge=1, le=100),
) -> AIUsageLogListOut:
    await flush_pending_ai_usage(db)
    await backfill_historical_resume_usage(db)
    since = datetime.now(UTC) - timedelta(days=days)
    stmt = select(AIUsageLog).where(AIUsageLog.created_at >= since)
    count_stmt = select(func.count(AIUsageLog.id)).where(AIUsageLog.created_at >= since)

    if feature:
        stmt = stmt.where(AIUsageLog.feature == feature)
        count_stmt = count_stmt.where(AIUsageLog.feature == feature)
    if model:
        stmt = stmt.where(AIUsageLog.model == model)
        count_stmt = count_stmt.where(AIUsageLog.model == model)
    if status_filter:
        stmt = stmt.where(AIUsageLog.status == status_filter)
        count_stmt = count_stmt.where(AIUsageLog.status == status_filter)

    total = int((await db.scalar(count_stmt)) or 0)
    rows = (
        await db.scalars(stmt.order_by(AIUsageLog.created_at.desc()).offset((page - 1) * size).limit(size))
    ).all()

    return AIUsageLogListOut(
        items=[
            AIUsageLogItemOut(
                id=str(r.id),
                feature=r.feature,
                feature_label=FEATURE_LABELS.get(r.feature, r.feature),
                provider=r.provider,
                model=r.model,
                prompt_tokens=r.prompt_tokens,
                completion_tokens=r.completion_tokens,
                total_tokens=r.total_tokens,
                estimated_cost_usd=round(float(r.estimated_cost_usd or 0.0), 6),
                latency_ms=r.latency_ms,
                status=r.status,
                error_code=r.error_code,
                campaign_id=str(r.campaign_id) if r.campaign_id else None,
                user_id=str(r.user_id) if r.user_id else None,
                reference_id=r.reference_id,
                created_at=r.created_at,
            )
            for r in rows
        ],
        total=total,
        page=page,
        size=size,
    )
