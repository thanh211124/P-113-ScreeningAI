"""UC-02 — Khởi tạo đợt tuyển dụng & tải lên JD (Recruiter = Maker).

Không dùng bảng riêng: mỗi đợt tuyển dụng = 1 dòng `job_descriptions` (schema V1 của nhóm).
- Tên đợt              -> job_descriptions.title
- Trạng thái           -> job_descriptions.status (draft → published ⇄ closed; tự đóng khi quá end_date)
- Tiêu chí đã bóc tách -> các cột lương/kinh nghiệm/học vấn + parsed_criteria (JSONB)
- Chế độ chấm điểm     -> parsed_criteria['scoring_mode'] + job_descriptions.weights
- Mô tả, thời gian, nguồn JD -> parsed_criteria['campaign'] (CAMPAIGN_META_KEY)
- Kỹ năng chuẩn hoá    -> bảng jd_skills

Endpoints (mount dưới /api và /api/v1):
- GET    /campaigns/scoring-modes      danh sách chế độ chấm điểm + trọng số
- POST   /campaigns/jd/preview         đọc thử JD (không lưu) để recruiter kiểm tra
- POST   /campaigns                    tạo đợt + JD (multipart: file PDF/DOCX/TXT hoặc jdText)
- GET    /campaigns                    danh sách (lọc status / mode / q, phân trang)
- GET    /campaigns/{id}               chi tiết + tiêu chí đã bóc tách
- PATCH  /campaigns/{id}               sửa thông tin, đổi mode, đổi trạng thái, chỉnh tiêu chí JD
- PUT    /campaigns/{id}/jd            thay JD mới (parse lại)
- DELETE /campaigns/{id}               xoá đợt (chỉ khi chưa có hồ sơ sàng lọc)

Phân quyền: Recruiter chỉ thấy/sửa đợt do mình tạo; HR Manager & Admin thấy/sửa tất cả.
Khi đợt đã có hồ sơ sàng lọc (screenings.job_id) thì khoá JD + mode để điểm số cũ không lệch chuẩn.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Annotated, Any, TypeAlias

from fastapi import APIRouter, Depends, FastAPI, File, Form, Query, Request, UploadFile, status
from fastapi.responses import JSONResponse
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer, joinedload

from src.config import get_settings
from src.db.session import get_db, get_read_db
from src.models.campaign import JDSourceType, ScoringMode
from src.models.campaign_schemas import (
    CampaignDetail,
    CampaignListResponse,
    CampaignSummary,
    CampaignUpdate,
    JDPreviewResponse,
    JobDescriptionOut,
    ParsedJDOut,
    ScoringModeInfo,
    criteria_list,
)
from src.models.job import JDSkill, JobDescription, JobLevel, JobStatus, StandardSkill
from src.models.screening import Screening
from src.models.user import User, UserRole
from src.security import require_role
from src.services.jd_ai_parser import parse_jd
from src.services.jd_parser import JDParseError, ParsedJD, detect_source_type, extract_text
from src.services.scoring_modes import SCORING_MODES, apply_scoring_mode

router = APIRouter(prefix="/campaigns", tags=["Recruitment Campaigns (UC-02)"])

CampaignUser: TypeAlias = Annotated[
    User, Depends(require_role(UserRole.RECRUITER, UserRole.HR_MANAGER, UserRole.ADMIN))
]
DB: TypeAlias = Annotated[AsyncSession, Depends(get_db)]
ReadDB: TypeAlias = Annotated[AsyncSession, Depends(get_read_db)]

DEFAULT_DEPARTMENT = "Chưa phân loại"
CAMPAIGN_META_KEY = "campaign"

# Không còn chế độ "Lưu trữ" (archived): vòng đời đợt chỉ là draft → published ⇄ closed.
# Giá trị `archived` vẫn còn trong job_status_enum (schema nhóm) — dòng cũ được chuyển về `closed`
# khi đọc (xem `close_expired_campaigns`).
_ALLOWED_TRANSITIONS: dict[JobStatus, set[JobStatus]] = {
    JobStatus.DRAFT: {JobStatus.PUBLISHED},
    JobStatus.PUBLISHED: {JobStatus.CLOSED},
    JobStatus.CLOSED: {JobStatus.PUBLISHED},
    JobStatus.ARCHIVED: set(),
}

# Ngày kết thúc đợt tính theo giờ Việt Nam (UTC+7) — đợt hết hạn từ 00:00 ngày sau end_date.
_CAMPAIGN_TZ = timezone(timedelta(hours=7))
_ISO_DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"


# -----------------------------------------------------------------------------
# Errors — trả {code, message} để frontend (normalizeError) hiển thị được thông điệp tiếng Việt
# -----------------------------------------------------------------------------


class CampaignError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


async def _campaign_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, JDParseError):
        status_code = 413 if exc.code == "JD_FILE_TOO_LARGE" else 422
        if exc.code == "UNSUPPORTED_JD_FORMAT":
            status_code = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
        return JSONResponse(status_code=status_code, content={"code": exc.code, "message": exc.message})
    assert isinstance(exc, CampaignError)
    return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": exc.message})


def register_campaign_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(CampaignError, _campaign_error_handler)
    app.add_exception_handler(JDParseError, _campaign_error_handler)


# -----------------------------------------------------------------------------
# Helpers — metadata đợt tuyển dụng trong parsed_criteria
# -----------------------------------------------------------------------------


def _role(user: User) -> str:
    return user.role.value if hasattr(user.role, "value") else str(user.role)


def _can_see_all(user: User) -> bool:
    return _role(user) in (UserRole.HR_MANAGER.value, UserRole.ADMIN.value)


def _new_code() -> str:
    return f"JD-{datetime.now(UTC):%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


def _meta(job: JobDescription) -> dict[str, Any]:
    value = (job.parsed_criteria or {}).get(CAMPAIGN_META_KEY)
    return dict(value) if isinstance(value, dict) else {}


def _set_meta(job: JobDescription, **changes: Any) -> None:
    """Ghi đè vài khoá trong parsed_criteria['campaign'] — gán dict mới để SQLAlchemy nhận thay đổi JSONB."""
    criteria = dict(job.parsed_criteria or {})
    meta = _meta(job)
    for key, value in changes.items():
        meta[key] = value.isoformat() if isinstance(value, date) else value
    criteria[CAMPAIGN_META_KEY] = meta
    job.parsed_criteria = criteria


def _meta_date(meta: dict[str, Any], key: str) -> date | None:
    raw = meta.get(key)
    if not raw:
        return None
    try:
        return date.fromisoformat(str(raw))
    except ValueError:
        return None


def _today() -> date:
    return datetime.now(_CAMPAIGN_TZ).date()


def _is_expired(job: JobDescription, today: date | None = None) -> bool:
    end = _meta_date(_meta(job), "end_date")
    return end is not None and end < (today or _today())


def _needs_auto_close(job: JobDescription) -> bool:
    """Đợt đang tuyển nhưng đã quá ngày kết thúc, hoặc dòng cũ ở trạng thái `archived` (đã bỏ)."""
    return job.status == JobStatus.ARCHIVED or (job.status == JobStatus.PUBLISHED and _is_expired(job))


async def close_expired_campaigns(db: AsyncSession, job_id: uuid.UUID | None = None) -> int:
    """Tự chuyển sang `closed`: đợt `published` đã quá `end_date`, và đợt `archived` cũ. Trả về số dòng đổi.

    So sánh chuỗi ISO `YYYY-MM-DD` trong parsed_criteria['campaign']['end_date'] (đúng thứ tự thời gian),
    chỉ áp dụng cho giá trị đúng định dạng để không lỗi cast với dữ liệu lạ.
    """
    end_text = JobDescription.parsed_criteria[CAMPAIGN_META_KEY]["end_date"].astext
    expired = and_(
        JobDescription.status == JobStatus.PUBLISHED,
        end_text.op("~")(_ISO_DATE_PATTERN),
        end_text < _today().isoformat(),
    )
    stmt = (
        update(JobDescription)
        .where(or_(expired, JobDescription.status == JobStatus.ARCHIVED))
        .values(status=JobStatus.CLOSED, updated_at=func.now())
        .execution_options(synchronize_session=False)
    )
    if job_id is not None:
        stmt = stmt.where(JobDescription.id == job_id)
    result = await db.execute(stmt)
    changed = int(result.rowcount or 0)
    if changed and db.in_transaction():
        await db.commit()
    return changed


def _scoring_mode(job: JobDescription) -> ScoringMode:
    # JD cũ (seed) chưa có scoring_mode -> mặc định Experienced.
    try:
        return ScoringMode((job.parsed_criteria or {}).get("scoring_mode") or ScoringMode.EXPERIENCED)
    except ValueError:
        return ScoringMode.EXPERIENCED


def _source_type(meta: dict[str, Any]) -> JDSourceType:
    try:
        return JDSourceType(meta.get("jd_source_type") or JDSourceType.TEXT)
    except ValueError:
        return JDSourceType.TEXT


async def _read_jd_input(jd_file: UploadFile | None, jd_text: str | None) -> tuple[str, JDSourceType, str | None]:
    """Trả về (text, loại nguồn, tên file). Bắt buộc đúng 1 trong 2: file hoặc text."""
    has_file = jd_file is not None and bool(jd_file.filename)
    has_text = bool(jd_text and jd_text.strip())
    if has_file == has_text:
        raise CampaignError(
            422,
            "JD_SOURCE_REQUIRED",
            "Vui lòng tải lên đúng 1 file JD (PDF/DOCX/TXT) hoặc dán nội dung JD.",
        )
    if has_text:
        return jd_text or "", JDSourceType.TEXT, None

    assert jd_file is not None
    max_bytes = get_settings().max_jd_file_size_mb * 1024 * 1024
    content = await jd_file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise JDParseError("JD_FILE_TOO_LARGE", f"File JD vượt quá {get_settings().max_jd_file_size_mb} MB.")
    source_type = detect_source_type(jd_file.filename, content)
    filename = (jd_file.filename or "")[-255:] or None
    return extract_text(content, source_type), source_type, filename


_SKILL_INDEX_TTL_SECONDS = 300.0
_SKILL_INDEX_CACHE: tuple[float, list[tuple[str, list[str]]], dict[str, uuid.UUID]] | None = None
_CLOSE_EXPIRED_TTL_SECONDS = 300.0
_LAST_AUTO_CLOSE_AT: float = 0.0
_LAST_AUTO_CLOSE_DAY: date | None = None
_CAMPAIGN_CACHE_TTL_SECONDS = 60.0
_CAMPAIGN_LIST_CACHE: dict[tuple[str, str, str, str, int, int], tuple[float, CampaignListResponse]] = {}
_CAMPAIGN_DETAIL_CACHE: dict[tuple[str, str], tuple[float, CampaignDetail]] = {}


def invalidate_campaign_cache(job_id: uuid.UUID | str | None = None) -> None:
    """Clear campaign list/detail caches after campaign or screening updates."""
    _CAMPAIGN_LIST_CACHE.clear()
    if job_id is None:
        _CAMPAIGN_DETAIL_CACHE.clear()
        return
    target = str(job_id)
    for k in [key for key in _CAMPAIGN_DETAIL_CACHE if key[1] == target]:
        _CAMPAIGN_DETAIL_CACHE.pop(k, None)


async def _load_skill_index(db: AsyncSession) -> tuple[list[tuple[str, list[str]]], dict[str, uuid.UUID]]:
    global _SKILL_INDEX_CACHE
    settings = get_settings()
    now_mono = time.monotonic()
    if settings.app_env != "test" and _SKILL_INDEX_CACHE is not None:
        expires_at, cached_vocab, cached_ids = _SKILL_INDEX_CACHE
        if now_mono < expires_at:
            return [(n, list(a)) for n, a in cached_vocab], dict(cached_ids)

    rows = (await db.execute(select(StandardSkill.id, StandardSkill.name, StandardSkill.aliases))).all()
    vocab = [(name, list(aliases or [])) for _, name, aliases in rows]
    skill_ids = {name.lower(): skill_id for skill_id, name, _ in rows}
    if settings.app_env != "test":
        _SKILL_INDEX_CACHE = (now_mono + _SKILL_INDEX_TTL_SECONDS, [(n, list(a)) for n, a in vocab], dict(skill_ids))
    return vocab, skill_ids


def _apply_parsed(
    job: JobDescription,
    parsed: ParsedJD,
    raw_text: str,
    mode: ScoringMode,
    *,
    department: str | None,
    fallback_department: str | None,
) -> None:
    """Ghi kết quả parser vào JD. Giữ nguyên tên đợt (title) và metadata đợt."""
    meta = _meta(job)
    job.department = (department or parsed.department or fallback_department or DEFAULT_DEPARTMENT)[:100]
    job.location = parsed.location[:100] if parsed.location else None
    job.level = parsed.level or (JobLevel.INTERN if mode == ScoringMode.OJT else JobLevel.MID)
    job.employment_type = parsed.employment_type
    job.experience_years_min = parsed.experience_years_min or 0.0
    job.experience_years_max = parsed.experience_years_max
    job.education_level = parsed.education_level
    job.min_salary = parsed.min_salary
    job.max_salary = parsed.max_salary
    job.currency = parsed.currency
    job.raw_text = raw_text
    criteria, job.weights = apply_scoring_mode(parsed.to_criteria(), mode)
    if parsed.title:
        criteria["parsed_title"] = parsed.title
    criteria[CAMPAIGN_META_KEY] = meta
    job.parsed_criteria = criteria


async def _sync_jd_skills(db: AsyncSession, job_id: uuid.UUID, criteria: dict[str, Any], skill_ids: dict[str, uuid.UUID]) -> None:
    """Đồng bộ bảng jd_skills với danh sách kỹ năng — chỉ map kỹ năng có trong standard_skills."""
    await db.execute(delete(JDSkill).where(JDSkill.job_id == job_id))
    seen: set[uuid.UUID] = set()
    for key, mandatory in (("mandatory_skills", True), ("preferred_skills", False)):
        for name in criteria_list(criteria, key):
            skill_id = skill_ids.get(name.lower())
            if skill_id and skill_id not in seen:
                seen.add(skill_id)
                db.add(JDSkill(job_id=job_id, skill_id=skill_id, is_mandatory=mandatory, weight=1.0 if mandatory else 0.5))


async def _screening_count(db: AsyncSession, job_id: uuid.UUID) -> int:
    return int(await db.scalar(select(func.count()).select_from(Screening).where(Screening.job_id == job_id)) or 0)


async def _get_campaign(
    db: AsyncSession,
    campaign_id: uuid.UUID,
    user: User,
    *,
    defer_raw_text: bool = False,
) -> JobDescription:
    stmt = (
        select(JobDescription)
        .options(joinedload(JobDescription.creator))
        .where(JobDescription.id == campaign_id)
        .execution_options(populate_existing=True)
    )
    if defer_raw_text:
        stmt = stmt.options(defer(JobDescription.raw_text))
    job = (await db.execute(stmt)).unique().scalar_one_or_none()
    # Không phân biệt "không tồn tại" và "không có quyền" — tránh lộ ID đợt của người khác.
    if not job or (not _can_see_all(user) and job.created_by_id != user.id):
        raise CampaignError(404, "CAMPAIGN_NOT_FOUND", "Không tìm thấy đợt tuyển dụng.")
    if _needs_auto_close(job) and await close_expired_campaigns(db, job.id):
        job.status = JobStatus.CLOSED
    return job


def _to_summary_fields(job: JobDescription) -> dict[str, Any]:
    meta = _meta(job)
    return {
        "id": str(job.id),
        "code": job.code,
        "name": job.title,
        "department": job.department,
        "scoring_mode": _scoring_mode(job),
        "status": job.status,
        "start_date": _meta_date(meta, "start_date"),
        "end_date": _meta_date(meta, "end_date"),
        "jd_source_type": _source_type(meta),
        "jd_source_filename": meta.get("jd_source_filename"),
        "mandatory_skill_count": len(criteria_list(job.parsed_criteria or {}, "mandatory_skills")),
        "created_by_id": str(job.created_by_id) if job.created_by_id else None,
        "created_by_name": job.creator.full_name if job.creator else None,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
    }


def _to_job_out(job: JobDescription) -> JobDescriptionOut:
    criteria = job.parsed_criteria or {}
    return JobDescriptionOut(
        id=str(job.id),
        code=job.code,
        title=job.title,
        department=job.department,
        level=job.level,
        employment_type=job.employment_type,
        location=job.location,
        min_salary=float(job.min_salary) if job.min_salary is not None else None,
        max_salary=float(job.max_salary) if job.max_salary is not None else None,
        currency=job.currency,
        experience_years_min=job.experience_years_min,
        experience_years_max=job.experience_years_max,
        education_level=job.education_level,
        raw_text=job.raw_text,
        weights=job.weights or {},
        experience_is_hard_filter=bool(criteria.get("experience_is_hard_filter", True)),
        mandatory_skills=criteria_list(criteria, "mandatory_skills"),
        preferred_skills=criteria_list(criteria, "preferred_skills"),
        responsibilities=criteria_list(criteria, "responsibilities"),
        requirements=criteria_list(criteria, "requirements"),
        nice_to_have=criteria_list(criteria, "nice_to_have"),
        benefits=criteria_list(criteria, "benefits"),
        warnings=criteria_list(criteria, "warnings"),
        experience_field=criteria.get("experience_field"),
        project_requirements=criteria_list(criteria, "project_requirements"),
        majors=criteria_list(criteria, "majors"),
        min_gpa=criteria.get("min_gpa"),
        gpa_scale=criteria.get("gpa_scale"),
        certificates=[c for c in criteria.get("certificates") or [] if isinstance(c, dict) and c.get("name")],
        domain_knowledge=[d for d in criteria.get("domain_knowledge") or [] if isinstance(d, dict) and d.get("name")],
        summary=criteria.get("summary"),
        domain=criteria.get("domain"),
        skill_evidence=criteria.get("skill_evidence") or {},
        parser=criteria.get("parser"),
        ai_model=criteria.get("ai_model"),
        edited_by_recruiter=bool(criteria.get("edited_by_recruiter", False)),
    )


async def _to_detail(db: AsyncSession, job: JobDescription, *, screening_count: int | None = None) -> CampaignDetail:
    count = screening_count if screening_count is not None else await _screening_count(db, job.id)
    return CampaignDetail(
        **_to_summary_fields(job),
        description=_meta(job).get("description"),
        screening_count=count,
        is_locked=count > 0,
        job=_to_job_out(job),
    )


def _validate_dates(start: date | None, end: date | None) -> None:
    if start and end and end < start:
        raise CampaignError(422, "INVALID_DATE_RANGE", "Ngày kết thúc phải sau hoặc bằng ngày bắt đầu.")


def _clean_skills(skills: list[str]) -> list[str]:
    out: list[str] = []
    for s in skills:
        name = s.strip()[:150]
        if name and name.lower() not in {o.lower() for o in out}:
            out.append(name)
    return out


_TEXT_SECTIONS = ("responsibilities", "requirements", "nice_to_have", "benefits")


def _clean_lines(lines: list[str]) -> list[str]:
    """Bỏ dòng trống, cắt khoảng trắng và giới hạn độ dài mỗi dòng."""
    return [line.strip()[:1000] for line in lines if line and line.strip()]


def _clean(value: str | None) -> str | None:
    return value.strip() if value and value.strip() else None


def _ensure_editable(job: JobDescription) -> None:
    if job.status == JobStatus.ARCHIVED:
        raise CampaignError(409, "CAMPAIGN_ARCHIVED", "Đợt tuyển dụng đã đóng vĩnh viễn, không thể chỉnh sửa.")


def _locked_error() -> CampaignError:
    return CampaignError(
        409,
        "CAMPAIGN_LOCKED",
        "Đợt đã có hồ sơ được sàng lọc — không thể đổi JD hoặc chế độ chấm điểm.",
    )


# -----------------------------------------------------------------------------
# Endpoints
# -----------------------------------------------------------------------------


@router.get("/scoring-modes", response_model=list[ScoringModeInfo])
async def list_scoring_modes(_: CampaignUser) -> list[ScoringModeInfo]:
    """Danh sách chế độ chấm điểm (Experienced / OJT) kèm trọng số mặc định."""
    return [
        ScoringModeInfo(
            mode=p.mode,
            label=p.label,
            description=p.description,
            weights=p.weights,
            experience_is_hard_filter=p.experience_is_hard_filter,
            focus=p.focus,
        )
        for p in SCORING_MODES.values()
    ]


@router.post("/jd/preview", response_model=JDPreviewResponse)
async def preview_jd(
    _: CampaignUser,
    db: DB,
    jd_file: Annotated[UploadFile | None, File(alias="jdFile")] = None,
    jd_text: Annotated[str | None, Form(alias="jdText")] = None,
) -> JDPreviewResponse:
    """Đọc thử JD và trả về tiêu chí bóc tách — không ghi DB."""
    text, source_type, filename = await _read_jd_input(jd_file, jd_text)
    vocab, _ = await _load_skill_index(db)
    parsed = await parse_jd(text, known_skills=vocab, db=db)
    return JDPreviewResponse(
        source_type=source_type,
        filename=filename,
        text_length=len(text),
        raw_text=text,
        parsed=ParsedJDOut(**parsed.to_criteria()),
    )


@router.post("", response_model=CampaignDetail, status_code=status.HTTP_201_CREATED)
async def create_campaign(
    current_user: CampaignUser,
    db: DB,
    name: Annotated[str, Form(min_length=1, max_length=255)],
    scoring_mode: Annotated[ScoringMode, Form(alias="scoringMode")],
    description: Annotated[str | None, Form(max_length=5000)] = None,
    department: Annotated[str | None, Form(max_length=100)] = None,
    start_date: Annotated[date | None, Form(alias="startDate")] = None,
    end_date: Annotated[date | None, Form(alias="endDate")] = None,
    jd_file: Annotated[UploadFile | None, File(alias="jdFile")] = None,
    jd_text: Annotated[str | None, Form(alias="jdText")] = None,
) -> CampaignDetail:
    """Tạo đợt tuyển dụng mới (= 1 job_descriptions ở trạng thái draft) kèm JD đã parse và chế độ chấm."""
    _validate_dates(start_date, end_date)
    text, source_type, filename = await _read_jd_input(jd_file, jd_text)
    vocab, skill_ids = await _load_skill_index(db)
    parsed = await parse_jd(text, known_skills=vocab, db=db)

    job = JobDescription(
        code=_new_code(),
        title=name.strip()[:255],
        status=JobStatus.DRAFT,
        created_by_id=current_user.id,
        parsed_criteria={},
    )
    _apply_parsed(
        job,
        parsed,
        text,
        scoring_mode,
        department=_clean(department),
        fallback_department=current_user.department,
    )
    _set_meta(
        job,
        description=_clean(description),
        start_date=start_date,
        end_date=end_date,
        jd_source_type=source_type.value,
        jd_source_filename=filename,
    )
    db.add(job)
    await db.flush()
    await _sync_jd_skills(db, job.id, job.parsed_criteria, skill_ids)
    await db.commit()
    invalidate_campaign_cache(job.id)
    return await _to_detail(db, await _get_campaign(db, job.id, current_user), screening_count=0)


@router.get("", response_model=CampaignListResponse)
async def list_campaigns(
    current_user: CampaignUser,
    db: ReadDB,
    status_filter: Annotated[JobStatus | None, Query(alias="status")] = None,
    scoring_mode: Annotated[ScoringMode | None, Query(alias="scoringMode")] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> CampaignListResponse:
    """Danh sách đợt tuyển dụng (mới nhất trước). Recruiter chỉ thấy đợt của mình."""
    global _LAST_AUTO_CLOSE_AT, _LAST_AUTO_CLOSE_DAY
    settings = get_settings()
    scope_key = "ALL" if _can_see_all(current_user) else str(current_user.id)
    list_cache_key = (
        scope_key,
        status_filter.value if status_filter else "",
        scoring_mode.value if scoring_mode else "",
        (q or "").strip().lower(),
        page,
        size,
    )
    now_mono = time.monotonic()
    if settings.app_env != "test":
        cached = _CAMPAIGN_LIST_CACHE.get(list_cache_key)
        if cached is not None and now_mono < cached[0]:
            return cached[1]

    today_vn = _today()
    if (
        settings.app_env == "test"
        or _LAST_AUTO_CLOSE_DAY != today_vn
        or (now_mono - _LAST_AUTO_CLOSE_AT) >= _CLOSE_EXPIRED_TTL_SECONDS
    ):
        changed = await close_expired_campaigns(db)  # đợt hết hạn mà vẫn "Đang tuyển" → "Đã đóng" trước khi lọc
        if changed:
            invalidate_campaign_cache()
        _LAST_AUTO_CLOSE_DAY = today_vn
        _LAST_AUTO_CLOSE_AT = now_mono

    conditions = []
    if not _can_see_all(current_user):
        conditions.append(JobDescription.created_by_id == current_user.id)
    if status_filter:
        conditions.append(JobDescription.status == status_filter)
    if scoring_mode:
        mode_value = JobDescription.parsed_criteria["scoring_mode"].astext
        if scoring_mode == ScoringMode.EXPERIENCED:
            # JD cũ chưa có scoring_mode được coi là Experienced.
            conditions.append(or_(mode_value == scoring_mode.value, mode_value.is_(None)))
        else:
            conditions.append(mode_value == scoring_mode.value)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        conditions.append(
            or_(
                JobDescription.title.ilike(pattern),
                JobDescription.code.ilike(pattern),
                JobDescription.department.ilike(pattern),
            )
        )

    stmt = (
        select(JobDescription, func.count().over().label("_total_count"))
        .options(defer(JobDescription.raw_text), joinedload(JobDescription.creator))
        .where(*conditions)
        .order_by(JobDescription.created_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    result_rows = (await db.execute(stmt)).unique().all()
    if result_rows:
        total = int(result_rows[0][1] or 0)
        rows = [r[0] for r in result_rows]
    else:
        rows = []
        if page > 1:
            base = select(JobDescription.id).where(*conditions)
            total = int(await db.scalar(select(func.count()).select_from(base.subquery())) or 0)
        else:
            total = 0

    out = CampaignListResponse(
        items=[CampaignSummary(**_to_summary_fields(j)) for j in rows],
        total=total,
        page=page,
        size=size,
    )
    if settings.app_env != "test":
        if len(_CAMPAIGN_LIST_CACHE) >= 64:
            _CAMPAIGN_LIST_CACHE.clear()
        _CAMPAIGN_LIST_CACHE[list_cache_key] = (time.monotonic() + _CAMPAIGN_CACHE_TTL_SECONDS, out)
    return out


@router.get("/{campaign_id}", response_model=CampaignDetail)
async def get_campaign(campaign_id: uuid.UUID, current_user: CampaignUser, db: ReadDB) -> CampaignDetail:
    settings = get_settings()
    scope_key = "ALL" if _can_see_all(current_user) else str(current_user.id)
    cache_key = (scope_key, str(campaign_id))
    now_mono = time.monotonic()
    if settings.app_env != "test":
        cached = _CAMPAIGN_DETAIL_CACHE.get(cache_key)
        if cached is not None and now_mono < cached[0]:
            return cached[1]

    count_subq = (
        select(func.count(Screening.id))
        .where(Screening.job_id == JobDescription.id)
        .scalar_subquery()
    )
    stmt = (
        select(JobDescription, count_subq.label("_screening_count"))
        .options(joinedload(JobDescription.creator))
        .where(JobDescription.id == campaign_id)
        .execution_options(populate_existing=True)
    )
    row = (await db.execute(stmt)).unique().first()
    job = row[0] if row else None
    if not job or (not _can_see_all(current_user) and job.created_by_id != current_user.id):
        raise CampaignError(404, "CAMPAIGN_NOT_FOUND", "Không tìm thấy đợt tuyển dụng.")
    if _needs_auto_close(job) and await close_expired_campaigns(db, job.id):
        job.status = JobStatus.CLOSED
        invalidate_campaign_cache(job.id)
    sc_count = int(row[1] or 0) if row else 0
    detail = await _to_detail(db, job, screening_count=sc_count)
    if settings.app_env != "test":
        if len(_CAMPAIGN_DETAIL_CACHE) >= 64:
            _CAMPAIGN_DETAIL_CACHE.clear()
        _CAMPAIGN_DETAIL_CACHE[cache_key] = (time.monotonic() + _CAMPAIGN_CACHE_TTL_SECONDS, detail)
    return detail


@router.patch("/{campaign_id}", response_model=CampaignDetail)
async def update_campaign(
    campaign_id: uuid.UUID,
    payload: CampaignUpdate,
    current_user: CampaignUser,
    db: DB,
) -> CampaignDetail:
    """Cập nhật đợt: thông tin chung, chế độ chấm, trạng thái, hoặc chỉnh tiêu chí JD."""
    job = await _get_campaign(db, campaign_id, current_user)
    _ensure_editable(job)

    fields = payload.model_fields_set
    current_mode = _scoring_mode(job)
    mode_changed = "scoring_mode" in fields and payload.scoring_mode is not None and payload.scoring_mode != current_mode
    if (mode_changed or payload.jd is not None) and await _screening_count(db, job.id) > 0:
        raise _locked_error()

    if "name" in fields and payload.name:
        job.title = payload.name.strip()
    if "department" in fields and payload.department:
        job.department = payload.department.strip()

    meta = _meta(job)
    start = payload.start_date if "start_date" in fields else _meta_date(meta, "start_date")
    end = payload.end_date if "end_date" in fields else _meta_date(meta, "end_date")
    _validate_dates(start, end)
    meta_changes: dict[str, Any] = {}
    if "description" in fields:
        meta_changes["description"] = _clean(payload.description)
    if "start_date" in fields:
        meta_changes["start_date"] = payload.start_date
    if "end_date" in fields:
        meta_changes["end_date"] = payload.end_date
    if meta_changes:
        _set_meta(job, **meta_changes)

    if mode_changed and payload.scoring_mode is not None:
        job.parsed_criteria, job.weights = apply_scoring_mode(job.parsed_criteria or {}, payload.scoring_mode)

    if payload.jd is not None:
        jd = payload.jd
        jd_fields = jd.model_fields_set
        criteria = dict(job.parsed_criteria or {})
        # Cột NOT NULL: chỉ ghi khi có giá trị.
        for attr in ("title", "department", "level", "employment_type", "currency"):
            if attr in jd_fields and getattr(jd, attr) is not None:
                value = getattr(jd, attr)
                setattr(job, attr, value.strip() if isinstance(value, str) else value)
        # Cột cho phép NULL: gửi null / chuỗi rỗng = xoá giá trị.
        for attr in ("location", "education_level"):
            if attr in jd_fields:
                setattr(job, attr, _clean(getattr(jd, attr)))
        for key in ("summary", "domain", "experience_field"):
            if key in jd_fields:
                criteria[key] = _clean(getattr(jd, key))
        for key in ("min_gpa", "gpa_scale"):
            if key in jd_fields:
                criteria[key] = getattr(jd, key)
        if criteria.get("min_gpa") is not None and criteria.get("gpa_scale") is None:
            criteria["gpa_scale"] = 4.0 if criteria["min_gpa"] <= 4 else 10.0
        for key in ("project_requirements", "majors"):
            if key in jd_fields and getattr(jd, key) is not None:
                criteria[key] = _clean_lines(getattr(jd, key))
        if "certificates" in jd_fields and jd.certificates is not None:
            old = {str(c.get("name", "")).casefold(): c for c in criteria.get("certificates") or [] if isinstance(c, dict)}
            criteria["certificates"] = [
                {
                    "name": c.name.strip(),
                    "min_score": c.min_score,
                    "is_mandatory": c.is_mandatory,
                    "accept_expired": c.accept_expired,
                    # giữ câu căn cứ cũ nếu recruiter chỉ sửa điểm / loại
                    "evidence": (old.get(c.name.strip().casefold()) or {}).get("evidence"),
                }
                for c in jd.certificates
                if c.name.strip()
            ]
        if "domain_knowledge" in jd_fields and jd.domain_knowledge is not None:
            old_dk = {str(d.get("name", "")).casefold(): d for d in criteria.get("domain_knowledge") or [] if isinstance(d, dict)}
            criteria["domain_knowledge"] = [
                {
                    "name": d.name.strip(),
                    "is_mandatory": d.is_mandatory,
                    "evidence": (old_dk.get(d.name.strip().casefold()) or {}).get("evidence"),
                }
                for d in jd.domain_knowledge
                if d.name.strip()
            ]
        for attr in ("experience_years_max", "min_salary", "max_salary"):
            if attr in jd_fields:
                setattr(job, attr, getattr(jd, attr))
        if "experience_years_min" in jd_fields:
            job.experience_years_min = jd.experience_years_min or 0.0
            criteria["experience_years_min"] = job.experience_years_min
            criteria["min_years_experience"] = job.experience_years_min
        if job.experience_years_max is not None and job.experience_years_max < job.experience_years_min:
            raise CampaignError(422, "INVALID_EXPERIENCE_RANGE", "Số năm kinh nghiệm tối đa phải >= tối thiểu.")
        if job.min_salary is not None and job.max_salary is not None and job.max_salary < job.min_salary:
            raise CampaignError(422, "INVALID_SALARY_RANGE", "Lương tối đa phải >= lương tối thiểu.")
        for key in ("mandatory_skills", "preferred_skills"):
            if key in jd_fields and getattr(jd, key) is not None:
                criteria[key] = _clean_skills(getattr(jd, key))
        for key in _TEXT_SECTIONS:
            if key in jd_fields and getattr(jd, key) is not None:
                criteria[key] = _clean_lines(getattr(jd, key))
        if "title" in jd_fields and jd.title:
            # Recruiter đã xác nhận chức danh -> bỏ cảnh báo/tên do parser đoán.
            criteria.pop("parsed_title", None)
        criteria["edited_by_recruiter"] = True
        job.parsed_criteria = criteria
        _, skill_ids = await _load_skill_index(db)
        await _sync_jd_skills(db, job.id, criteria, skill_ids)

    if "status" in fields and payload.status and payload.status != job.status:
        if payload.status not in _ALLOWED_TRANSITIONS[job.status]:
            raise CampaignError(
                409,
                "INVALID_STATUS_TRANSITION",
                f"Không thể chuyển trạng thái từ '{job.status.value}' sang '{payload.status.value}'.",
            )
        if payload.status == JobStatus.PUBLISHED and _is_expired(job):
            raise CampaignError(
                422,
                "CAMPAIGN_EXPIRED",
                "Đợt tuyển dụng đã quá ngày kết thúc — hãy gia hạn ngày kết thúc trước khi mở đợt.",
            )
        job.status = payload.status
    elif job.status == JobStatus.PUBLISHED and _is_expired(job):
        # Sửa ngày kết thúc về quá khứ khi đợt đang tuyển → tự đóng.
        job.status = JobStatus.CLOSED

    await db.commit()
    invalidate_campaign_cache(job.id)
    return await _to_detail(db, await _get_campaign(db, campaign_id, current_user))


@router.put("/{campaign_id}/jd", response_model=CampaignDetail)
async def replace_campaign_jd(
    campaign_id: uuid.UUID,
    current_user: CampaignUser,
    db: DB,
    jd_file: Annotated[UploadFile | None, File(alias="jdFile")] = None,
    jd_text: Annotated[str | None, Form(alias="jdText")] = None,
) -> CampaignDetail:
    """Thay JD của đợt và parse lại toàn bộ tiêu chí (ghi đè chỉnh sửa tay trước đó)."""
    job = await _get_campaign(db, campaign_id, current_user)
    _ensure_editable(job)
    if await _screening_count(db, job.id) > 0:
        raise _locked_error()

    text, source_type, filename = await _read_jd_input(jd_file, jd_text)
    vocab, skill_ids = await _load_skill_index(db)
    parsed = await parse_jd(text, known_skills=vocab, db=db)
    _apply_parsed(job, parsed, text, _scoring_mode(job), department=None, fallback_department=job.department)
    _set_meta(job, jd_source_type=source_type.value, jd_source_filename=filename)
    await _sync_jd_skills(db, job.id, job.parsed_criteria, skill_ids)
    await db.commit()
    invalidate_campaign_cache(job.id)
    return await _to_detail(db, await _get_campaign(db, campaign_id, current_user))


@router.delete("/{campaign_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_campaign(campaign_id: uuid.UUID, current_user: CampaignUser, db: DB) -> None:
    """Xoá đợt (JD + jd_skills). Đợt đã có hồ sơ sàng lọc không xoá được — chỉ đóng đợt."""
    job = await _get_campaign(db, campaign_id, current_user)
    if await _screening_count(db, job.id) > 0:
        raise CampaignError(
            409,
            "CAMPAIGN_HAS_SCREENINGS",
            "Đợt đã có hồ sơ sàng lọc — không thể xoá, hãy đóng đợt.",
        )
    # Core DELETE: tránh ORM cascade lazy-load (không chạy được trong async session).
    await db.execute(delete(JDSkill).where(JDSkill.job_id == job.id))
    await db.execute(delete(JobDescription).where(JobDescription.id == job.id))
    await db.commit()
    invalidate_campaign_cache(job.id)
    from src.api.screenings import invalidate_screening_cache

    invalidate_screening_cache(job.id)
