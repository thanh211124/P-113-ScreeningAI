"""Durable DB outbox and leased worker. No LLM calls in the Final Gate transaction."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import timedelta

from openai import APIStatusError, APITimeoutError
from pydantic import ValidationError
from sqlalchemy import and_, exists, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from src.db.session import async_read_session_factory, async_session_factory
from src.interview_config import get_interview_settings
from src.models.base import utc_now
from src.models.interview_workflow import InterviewGenerationJob
from src.models.screening import Screening
from src.services.interview_context import PROMPT_VERSION, context_hash, validate_grounding
from src.services.interview_errors import InterviewError
from src.services.interview_planner import generate_interview_plan
from src.services.manager_preferences import build_context

logger = logging.getLogger(__name__)

_WAKE_EVENT: asyncio.Event | None = None


def wake_interview_worker() -> None:
    """Đánh thức ngay lập tức embedded interview worker khi có job mới."""
    if _WAKE_EVENT is not None:
        _WAKE_EVENT.set()


async def run_interview_worker_loop(
    session_factory,
    *,
    stop_event: asyncio.Event | None = None,
) -> None:
    """Vòng lặp nền xử lý InterviewGenerationJob (dùng chung cho embedded lifespan & standalone worker)."""
    global _WAKE_EVENT

    settings = get_interview_settings()
    wake_event = asyncio.Event()
    _WAKE_EVENT = wake_event
    base_interval = max(float(settings.poll_seconds), 5.0)
    idle_wait = base_interval
    last_reconcile_at = 0.0
    read_factory = async_read_session_factory if session_factory is async_session_factory else session_factory
    logger.info("Interview Plan Background Worker started (poll=%.1fs)", settings.poll_seconds)

    try:
        while stop_event is None or not stop_event.is_set():
            wake_event.clear()
            try:
                now_mono = asyncio.get_running_loop().time()
                if now_mono - last_reconcile_at >= 300.0:
                    await reconcile_final_screenings(read_factory, write_factory=session_factory)
                    last_reconcile_at = now_mono

                # Kiểm tra nhanh không mở transaction nếu chưa có job pending/running
                now = utc_now()
                has_due_work = False
                next_available_at = None
                async with read_factory() as rdb:
                    has_due_work = (
                        await rdb.scalar(
                            select(InterviewGenerationJob.id)
                            .where(
                                or_(
                                    and_(InterviewGenerationJob.state == "pending", InterviewGenerationJob.available_at <= now),
                                    and_(InterviewGenerationJob.state == "running", InterviewGenerationJob.lease_until < now),
                                )
                            )
                            .limit(1)
                        )
                    ) is not None
                    if not has_due_work:
                        next_available_at = await rdb.scalar(
                            select(InterviewGenerationJob.available_at)
                            .where(
                                InterviewGenerationJob.state == "pending",
                                InterviewGenerationJob.available_at > now,
                            )
                            .order_by(InterviewGenerationJob.available_at.asc())
                            .limit(1)
                        )

                processed = False
                if has_due_work:
                    processed = await process_one(session_factory)
                    # Drain up to 3 concurrent generation jobs when backlog exists
                    if processed:
                        extra = await asyncio.gather(
                            process_one(session_factory),
                            process_one(session_factory),
                        )
                        processed = processed or any(extra)

                if processed:
                    idle_wait = base_interval
                else:
                    sleep_timeout = idle_wait
                    if next_available_at is not None:
                        until_next = max(1.0, (next_available_at - utc_now()).total_seconds())
                        sleep_timeout = min(idle_wait, until_next)
                    waiters: list[asyncio.Task[object]] = [asyncio.create_task(wake_event.wait())]
                    if stop_event is not None:
                        waiters.append(asyncio.create_task(stop_event.wait()))
                    try:
                        done_waiters, _ = await asyncio.wait(
                            waiters,
                            timeout=sleep_timeout,
                            return_when=asyncio.FIRST_COMPLETED,
                        )
                    finally:
                        for w in waiters:
                            if not w.done():
                                w.cancel()
                        await asyncio.gather(*waiters, return_exceptions=True)
                    if wake_event.is_set() or next_available_at is not None:
                        idle_wait = base_interval
                    elif not done_waiters:
                        idle_wait = min(30.0, idle_wait * 2.0)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                logger.error("Interview worker database operation failed; retrying without logging private data.")
                await asyncio.sleep(settings.poll_seconds)
    finally:
        if _WAKE_EVENT is wake_event:
            _WAKE_EVENT = None
        logger.info("Interview Plan Background Worker stopped.")


def generation_error_code(exc: Exception) -> str:
    if isinstance(exc, InterviewError):
        return exc.code
    if isinstance(exc, (TimeoutError, APITimeoutError)):
        return "INTERVIEW_LLM_TIMEOUT"
    if isinstance(exc, ValidationError):
        return "INTERVIEW_PLAN_SCHEMA_INVALID"
    if isinstance(exc, APIStatusError):
        return {
            401: "INTERVIEW_LLM_AUTH_FAILED",
            402: "INTERVIEW_LLM_PAYMENT_REQUIRED",
            403: "INTERVIEW_LLM_ACCESS_DENIED",
            404: "INTERVIEW_LLM_MODEL_NOT_FOUND",
            429: "INTERVIEW_LLM_RATE_LIMITED",
        }.get(exc.status_code, "INTERVIEW_LLM_REQUEST_FAILED")
    return "INTERVIEW_PLAN_GENERATION_FAILED"


_EXPLICIT_DIFFICULTIES = frozenset({"easy", "medium", "hard"})


def encode_job_mode(base_mode: str, difficulty: str) -> str:
    clean_base = base_mode.split(":", 1)[0]
    if difficulty in _EXPLICIT_DIFFICULTIES:
        return f"{clean_base}:{difficulty}"
    return clean_base


def parse_job_difficulty(mode: str | None) -> str:
    if isinstance(mode, str) and ":" in mode:
        _, _, diff = mode.partition(":")
        if diff in _EXPLICIT_DIFFICULTIES:
            return diff
    return "progressive"


async def on_final_decision(db, screening, actor_id, *, difficulty: str = "progressive"):
    from src.services.hitl_service import HITLStatus, derive_hitl_status, get_hitl_version

    if not get_interview_settings().enabled:
        return
    if derive_hitl_status(screening) != HITLStatus.FINAL_SHORTLISTED:
        await db.execute(update(InterviewGenerationJob).where(
            InterviewGenerationJob.screening_id == screening.id,
            InterviewGenerationJob.state.in_(["pending", "running"]),
        ).values(state="cancelled", lease_token=None, lease_until=None))
        return
    version = get_hitl_version(screening)
    await db.execute(insert(InterviewGenerationJob).values(
        id=uuid.uuid4(), screening_id=screening.id, approval_version=version,
        generation_key=f"initial:{screening.id}:{version}:{PROMPT_VERSION}",
        mode=encode_job_mode("initial", difficulty), state="pending", attempts=0,
        requested_version=0, available_at=utc_now(), created_by_id=actor_id,
    ).on_conflict_do_nothing(index_elements=["generation_key"]))
    wake_interview_worker()


async def reconcile_final_screenings(session_factory, *, write_factory=None):
    """Recovery for legacy approvals and deployments with previously disabled automation."""
    from src.models.job import JobDescription, JobStatus
    from src.services.hitl_service import HITLStatus, derive_hitl_status

    async with session_factory() as db:
        has_job = exists(
            select(InterviewGenerationJob.id).where(
                InterviewGenerationJob.screening_id == Screening.id,
            )
        )
        rows = (
            await db.scalars(
                select(Screening)
                .join(JobDescription, Screening.job_id == JobDescription.id)
                .where(
                    JobDescription.status != JobStatus.ARCHIVED,
                    ~has_job,
                    or_(
                        Screening.flags["hitl_status"].astext == "final_shortlisted",
                        and_(Screening.is_shortlisted.is_(True), Screening.reviewed_by_id.is_not(None)),
                    ),
                )
            )
        ).all()
    if not rows:
        return
    writer = write_factory or session_factory
    async with writer() as wdb:
        for screening in rows:
            if derive_hitl_status(screening) == HITLStatus.FINAL_SHORTLISTED:
                await on_final_decision(wdb, screening, screening.reviewed_by_id)
        await wdb.commit()


async def claim_job(session_factory, screening_id: uuid.UUID | None = None):
    settings = get_interview_settings()
    now = utc_now()
    async with session_factory() as db:
        expired_query = update(InterviewGenerationJob).where(
            InterviewGenerationJob.state == "running", InterviewGenerationJob.lease_until < now,
            InterviewGenerationJob.attempts >= settings.max_attempts,
        )
        if screening_id is not None:
            expired_query = expired_query.where(InterviewGenerationJob.screening_id == screening_id)
        await db.execute(expired_query.values(state="failed", error_code="INTERVIEW_WORKER_LEASE_EXHAUSTED"))
        job_query = select(InterviewGenerationJob).where(
            or_(and_(InterviewGenerationJob.state == "pending", InterviewGenerationJob.available_at <= now),
                and_(InterviewGenerationJob.state == "running", InterviewGenerationJob.lease_until < now)),
            InterviewGenerationJob.attempts < settings.max_attempts,
        )
        if screening_id is not None:
            job_query = job_query.where(InterviewGenerationJob.screening_id == screening_id)
        job = (await db.scalars(job_query.order_by(
            InterviewGenerationJob.available_at, InterviewGenerationJob.id,
        ).with_for_update(skip_locked=True).limit(1))).first()
        if job is None:
            await db.commit()
            return None
        token = uuid.uuid4().hex
        job.state, job.lease_token = "running", token
        job.lease_until = now + timedelta(seconds=settings.lease_seconds)
        job.attempts += 1
        result = (job.id, token, job.screening_id, job.approval_version, parse_job_difficulty(job.mode))
        await db.commit()
        return result


async def process_one(session_factory, generator=generate_interview_plan,
                      screening_id: uuid.UUID | None = None) -> bool:
    from src.services.hitl_service import get_hitl_version
    from src.services.interview_repository import (
        activate_revision,
        add_revision,
        load_screening,
        plan_state,
        require_final,
    )

    claim = await claim_job(session_factory, screening_id=screening_id)
    if claim is None:
        return False
    job_id, token, screening_id, approval_version, difficulty = claim
    try:
        async with session_factory() as db:
            screening, campaign = await load_screening(db, screening_id)
            require_final(screening, campaign, mutation=True)
            if get_hitl_version(screening) != approval_version:
                raise InterviewError(409, "INTERVIEW_DRAFT_STALE", "Lần duyệt đã thay đổi.")
            context = await build_context(db, screening, campaign)
            fingerprint = context_hash(context)
        gen_context = {**context, "difficulty": difficulty} if difficulty != "progressive" else context
        content = await asyncio.wait_for(generator(gen_context), timeout=get_interview_settings().llm_timeout_seconds)
        validate_grounding(content, context)
        async with session_factory() as db:
            screening, campaign = await load_screening(db, screening_id, lock=True)
            job = await db.get(InterviewGenerationJob, job_id, with_for_update=True)
            if job.state != "running" or job.lease_token != token or job.lease_until <= utc_now():
                return True
            require_final(screening, campaign, mutation=True)
            if get_hitl_version(screening) != approval_version or context_hash(await build_context(db, screening, campaign)) != fingerprint:
                raise InterviewError(409, "INTERVIEW_DRAFT_STALE", "Nguồn hồ sơ đã thay đổi.")
            state = await plan_state(db, screening.id)
            revision = await add_revision(db, state, screening, content, source="ai", input_hash=fingerprint, user_id=job.created_by_id)
            if state.active_revision_id is None:
                await activate_revision(db, state, screening, revision, job.created_by_id)
            job.state, job.result_revision_id, job.input_hash = "succeeded", revision.id, fingerprint
            job.lease_token, job.lease_until, job.error_code = None, None, None
            await db.commit()
    except Exception as exc:
        if isinstance(exc, InterviewError):
            logger.warning("Interview generation rejected: %s (%s)", exc.code, exc.message)
        else:
            logger.warning("Interview generation failed: %s", type(exc).__name__)
        async with session_factory() as db:
            job = await db.get(InterviewGenerationJob, job_id, with_for_update=True)
            if job is not None and job.state == "running" and job.lease_token == token:
                code = generation_error_code(exc)
                cancelled = code in ("INTERVIEW_DRAFT_STALE", "INTERVIEW_NOT_FINAL_SHORTLISTED", "CAMPAIGN_ARCHIVED")
                permanent = code in ("INTERVIEW_LLM_AUTH_FAILED", "INTERVIEW_LLM_PAYMENT_REQUIRED",
                                     "INTERVIEW_LLM_ACCESS_DENIED", "INTERVIEW_LLM_MODEL_NOT_FOUND")
                job.state = "cancelled" if cancelled else ("failed" if permanent or job.attempts >= get_interview_settings().max_attempts else "pending")
                job.error_code = code
                job.available_at = utc_now() + timedelta(seconds=5 if job.attempts == 1 else 15)
                job.lease_token, job.lease_until = None, None
                await db.commit()
    return True
