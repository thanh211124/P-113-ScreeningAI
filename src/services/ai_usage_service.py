"""Centralized AI Token Usage & Cost Tracking Service for Admin Cost Governance.

Cách tính chi phí AI trong hệ thống:
1. OpenAI Chat / Embeddings / Vision API KHÔNG trả số tiền USD trực tiếp trong response,
   mà trả `usage` gồm: `prompt_tokens`, `completion_tokens`, `total_tokens` và
   `prompt_tokens_details.cached_tokens` (token đọc từ Prompt Cache được giảm 50% đơn giá input).
2. Hệ thống tính chi phí xác định theo bảng đơn giá chuẩn của từng model (hỗ trợ cả tên model
   có prefix OpenRouter như `openai/gpt-4o-mini` và hậu tố snapshot như `gpt-4o-mini-2024-07-18`).
3. Toàn bộ 5 điểm gọi AI đều được gắn telemetry:
   - `cv_screening`: Chấm điểm ngữ nghĩa CV (`screening_service.py`)
   - `cv_screening_repair`: Sửa trích dẫn bằng chứng CV (`screening_service.py`)
   - `interview_plan`: Sinh kế hoạch & bộ câu hỏi phỏng vấn (`interview_planner.py`)
   - `jd_parsing`: Bóc tách tiêu chí JD bằng LLM (`jd_ai_parser.py`)
   - `ocr_vision`: Vision OCR đọc CV scan / ảnh (`ocr_service.py`)
   - `rag_embedding`: Tạo vector embedding cho RAG (`jd_rag_service.py`)
4. Tự động backfill dữ liệu lịch sử từ `resumes.token_usage` (các CV đã chấm trước khi tạo bảng
   `ai_usage_logs`) với khóa chống trùng `reference_id = "resume:<id>"`.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import deque
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import get_settings
from src.db.session import async_session_factory
from src.models.ai_usage import AIUsageLog
from src.models.candidate import Resume
from src.models.screening import Screening

logger = logging.getLogger(__name__)

# Đơn giá chuẩn USD trên 1,000,000 token: (input_per_1m, cached_input_per_1m, output_per_1m)
MODEL_PRICING_PER_1M_FULL: dict[str, tuple[float, float, float]] = {
    "gpt-4o-mini": (0.15, 0.075, 0.60),
    "gpt-4o": (2.50, 1.25, 10.00),
    "gpt-4.1-mini": (0.40, 0.10, 1.60),
    "gpt-4.1-nano": (0.10, 0.025, 0.40),
    "gpt-4.1": (2.00, 0.50, 8.00),
    "gemini-2.5-flash-lite": (0.10, 0.025, 0.40),
    "gemini-2.5-flash": (0.30, 0.075, 2.50),
    "o4-mini": (1.10, 0.275, 4.40),
    "o3-mini": (1.10, 0.55, 4.40),
    "text-embedding-3-small": (0.02, 0.02, 0.0),
    "text-embedding-3-large": (0.13, 0.13, 0.0),
}

# Tương thích ngược cho bảng hiển thị (input_per_1m, output_per_1m)
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    k: (v[0], v[2]) for k, v in MODEL_PRICING_PER_1M_FULL.items()
}

FEATURE_LABELS: dict[str, str] = {
    "cv_screening": "Sàng lọc & Chấm điểm CV",
    "cv_screening_repair": "Sửa trích dẫn bằng chứng CV",
    "interview_plan": "Sinh kế hoạch & câu hỏi phỏng vấn",
    "jd_parsing": "Phân tích JD bằng AI",
    "ocr_vision": "OCR Vision Fallback (PDF/Ảnh scan)",
    "rag_embedding": "Tạo Vector Embedding (RAG)",
}

# Hàng đợi an toàn luồng cho các hàm đồng bộ (Vision OCR) & async non-blocking telemetry
_PENDING_THREAD_LOGS: deque[dict[str, Any]] = deque(maxlen=2000)
_BG_FLUSH_TASK: asyncio.Task[Any] | None = None
_LAST_BACKFILL_AT: float = 0.0
_BACKFILL_TTL_SECONDS = 600.0


def _schedule_background_flush() -> None:
    """Đẩy log telemetry ở nền để không cộng +450ms độ trễ DB vào hot path gọi LLM."""
    global _BG_FLUSH_TASK
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if _BG_FLUSH_TASK is not None and not _BG_FLUSH_TASK.done():
        return

    async def _runner() -> None:
        await asyncio.sleep(0.05)
        await flush_pending_ai_usage()

    _BG_FLUSH_TASK = loop.create_task(_runner())


def normalize_model_name(model: str) -> str:
    """Chuẩn hóa tên model: bỏ prefix provider (`openai/gpt-4o-mini` -> `gpt-4o-mini`)."""
    raw = (model or "").strip().lower()
    if "/" in raw:
        raw = raw.rsplit("/", 1)[-1]
    return raw or "gpt-4o-mini"


def resolve_model_pricing_full(model: str) -> tuple[float, float, float]:
    """Trả về (input_per_1m, cached_input_per_1m, output_per_1m)."""
    normalized = normalize_model_name(model)
    if normalized in MODEL_PRICING_PER_1M_FULL:
        return MODEL_PRICING_PER_1M_FULL[normalized]
    # Sort dài trước để `gpt-4o-mini-2024-07-18` khớp `gpt-4o-mini` thay vì `gpt-4o`!
    for prefix in sorted(MODEL_PRICING_PER_1M_FULL.keys(), key=len, reverse=True):
        if normalized.startswith(prefix):
            return MODEL_PRICING_PER_1M_FULL[prefix]
    return (0.15, 0.075, 0.60)


def resolve_model_pricing(model: str) -> tuple[float, float]:
    """Trả về (input_per_1m, output_per_1m) theo tên model."""
    in_p, _, out_p = resolve_model_pricing_full(model)
    return (in_p, out_p)


def extract_cached_tokens(usage: object | None) -> int:
    """Đọc số prompt token được phục vụ từ OpenAI Prompt Cache (nếu có)."""
    if usage is None:
        return 0
    details = getattr(usage, "prompt_tokens_details", None)
    if details is not None:
        return max(0, int(getattr(details, "cached_tokens", 0) or 0))
    if isinstance(usage, dict):
        d = usage.get("prompt_tokens_details") or usage.get("input_token_details") or {}
        if isinstance(d, dict):
            return max(0, int(d.get("cached_tokens") or d.get("cache_read") or 0))
    return 0


def estimate_ai_cost(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    *,
    cached_tokens: int = 0,
) -> float:
    """Tính chi phí ước lượng (USD) có tính chiết khấu cached prompt tokens chuẩn OpenAI."""
    in_price, cached_price, out_price = resolve_model_pricing_full(model)
    p_total = max(0, int(prompt_tokens or 0))
    c_cached = min(p_total, max(0, int(cached_tokens or 0)))
    p_uncached = p_total - c_cached
    c_out = max(0, int(completion_tokens or 0))

    usd = (p_uncached * in_price + c_cached * cached_price + c_out * out_price) / 1_000_000.0
    return round(usd, 6)


def enqueue_ai_usage_from_thread(
    *,
    feature: str,
    model: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cached_tokens: int = 0,
    total_tokens: int | None = None,
    provider: str = "openai",
    status: str = "success",
    extra_metadata: dict[str, Any] | None = None,
) -> None:
    """Ghi nhận usage từ thread đồng bộ (Vision OCR) vào bộ đệm để async loop đẩy xuống DB."""
    settings = get_settings()
    if settings.app_env == "test":
        return
    p_tok = max(0, int(prompt_tokens or 0))
    c_tok = max(0, int(completion_tokens or 0))
    t_tok = max(0, int(total_tokens if total_tokens is not None else p_tok + c_tok))
    _PENDING_THREAD_LOGS.append(
        {
            "feature": feature,
            "provider": provider,
            "model": normalize_model_name(model),
            "prompt_tokens": p_tok,
            "completion_tokens": c_tok,
            "total_tokens": t_tok,
            "estimated_cost_usd": estimate_ai_cost(model, p_tok, c_tok, cached_tokens=cached_tokens),
            "status": status,
            "extra_metadata": {**(extra_metadata or {}), "cached_tokens": cached_tokens},
        }
    )


async def flush_pending_ai_usage(db: AsyncSession | None = None) -> int:
    """Đẩy các bản ghi từ worker thread (Vision OCR) xuống bảng `ai_usage_logs`."""
    if not _PENDING_THREAD_LOGS:
        return 0
    items: list[dict[str, Any]] = []
    while _PENDING_THREAD_LOGS:
        items.append(_PENDING_THREAD_LOGS.popleft())
    try:
        if db is not None:
            for item in items:
                db.add(AIUsageLog(**item))
            await db.flush()
            return len(items)
        async with async_session_factory() as session:
            for item in items:
                session.add(AIUsageLog(**item))
            await session.commit()
            return len(items)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Flush pending AI usage skipped: %s", exc)
        return 0


async def record_ai_usage(
    *,
    feature: str,
    model: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cached_tokens: int = 0,
    total_tokens: int | None = None,
    estimated_cost_usd: float | None = None,
    provider: str = "openai",
    latency_ms: int | None = None,
    status: str = "success",
    error_code: str | None = None,
    user_id: uuid.UUID | None = None,
    campaign_id: uuid.UUID | None = None,
    reference_id: str | None = None,
    extra_metadata: dict[str, Any] | None = None,
    db: AsyncSession | None = None,
) -> None:
    """Ghi log sử dụng AI (best-effort, không bao giờ làm sập luồng chính)."""
    settings = get_settings()
    if settings.app_env == "test" and db is None:
        return

    await flush_pending_ai_usage(db=db)

    clean_model = normalize_model_name(model)
    p_tok = max(0, int(prompt_tokens or 0))
    c_tok = max(0, int(completion_tokens or 0))
    t_tok = max(0, int(total_tokens if total_tokens is not None else p_tok + c_tok))
    cost = (
        round(float(estimated_cost_usd), 6)
        if estimated_cost_usd is not None
        else estimate_ai_cost(clean_model, p_tok, c_tok, cached_tokens=cached_tokens)
    )

    meta = dict(extra_metadata or {})
    if cached_tokens > 0:
        meta["cached_tokens"] = int(cached_tokens)
    if model and model != clean_model:
        meta["raw_model"] = model

    payload: dict[str, Any] = {
        "feature": feature,
        "provider": "openrouter" if "/" in (model or "") else provider,
        "model": clean_model,
        "prompt_tokens": p_tok,
        "completion_tokens": c_tok,
        "total_tokens": t_tok,
        "estimated_cost_usd": cost,
        "latency_ms": latency_ms,
        "status": status,
        "error_code": error_code,
        "user_id": user_id,
        "campaign_id": campaign_id,
        "reference_id": reference_id,
        "extra_metadata": meta,
    }

    if db is None:
        _PENDING_THREAD_LOGS.append(payload)
        _schedule_background_flush()
        return

    try:
        db.add(AIUsageLog(**payload))
        await db.flush()
    except Exception as exc:  # noqa: BLE001 — telemetry không được chặn nghiệp vụ chính
        logger.debug("AI usage telemetry write skipped (%s): %s", feature, exc)


async def backfill_historical_resume_usage(db: AsyncSession, *, force: bool = False) -> int:
    """Đồng bộ idempotent lịch sử `resumes.token_usage` có thật vào `ai_usage_logs` (throttle 10 phút)."""
    global _LAST_BACKFILL_AT
    now_mono = time.monotonic()
    if (
        not force
        and get_settings().app_env != "test"
        and _LAST_BACKFILL_AT > 0
        and (now_mono - _LAST_BACKFILL_AT) < _BACKFILL_TTL_SECONDS
    ):
        return 0
    _LAST_BACKFILL_AT = now_mono
    existing_refs = set(
        (
            await db.scalars(
                select(AIUsageLog.reference_id).where(AIUsageLog.reference_id.like("resume:%"))
            )
        ).all()
    )

    resume_rows = (
        await db.execute(select(Resume.id, Resume.token_usage, Resume.created_at))
    ).all()
    if not resume_rows:
        return 0

    # Map resume_id -> job_id qua bảng screenings để gắn đúng chiến dịch
    scr_rows = (await db.execute(select(Screening.resume_id, Screening.job_id))).all()
    resume_to_job = {r_id: j_id for r_id, j_id in scr_rows}

    inserted = 0
    for r_id, usage, created_at in resume_rows:
        if not isinstance(usage, dict):
            continue
        t_tok = int(usage.get("total_tokens") or 0)
        p_tok = int(usage.get("prompt_tokens") or 0)
        c_tok = int(usage.get("completion_tokens") or 0)
        if t_tok <= 0 and p_tok <= 0 and c_tok <= 0:
            continue

        ref_key = f"resume:{r_id}"
        if ref_key in existing_refs:
            continue

        raw_model = str(usage.get("model") or "gpt-4o-mini")
        clean_model = normalize_model_name(raw_model)
        cost = float(usage.get("estimated_cost_usd") or 0.0)
        if cost <= 0:
            cost = estimate_ai_cost(clean_model, p_tok, c_tok)

        db.add(
            AIUsageLog(
                feature="cv_screening",
                provider="openrouter" if "/" in raw_model else "openai",
                model=clean_model,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                total_tokens=t_tok or (p_tok + c_tok),
                estimated_cost_usd=round(cost, 6),
                status="success",
                campaign_id=resume_to_job.get(r_id),
                reference_id=ref_key,
                extra_metadata={"source": "historical_backfill", "raw_model": raw_model},
                created_at=created_at,
            )
        )
        existing_refs.add(ref_key)
        inserted += 1

    if inserted > 0:
        await db.commit()
    return inserted
