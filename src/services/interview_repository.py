"""Transactional ownership, versioning and materialization for interview plans."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from src.models.candidate import Resume
from src.models.interview import InterviewPlan, InterviewQuestion
from src.models.interview_workflow import InterviewPlanRevision, InterviewPlanState
from src.models.job import JobDescription, JobStatus
from src.models.screening import Screening
from src.models.user import User
from src.schemas.interview import PlanContent
from src.services.hitl_service import HITLStatus, derive_hitl_status, get_hitl_version, user_role_str
from src.services.interview_errors import InterviewError
from src.services.pii_vault import audit_event


async def load_screening(db: AsyncSession, screening_id: uuid.UUID, *, lock: bool = False) -> tuple[Screening, JobDescription]:
    stmt = select(Screening).where(Screening.id == screening_id).options(
        joinedload(Screening.candidate), joinedload(Screening.resume).selectinload(Resume.attachment_records),
    ).execution_options(populate_existing=True)
    if lock:
        stmt = stmt.with_for_update(of=Screening)
    screening = (await db.execute(stmt)).unique().scalar_one_or_none()
    if screening is None:
        raise InterviewError(404, "SCREENING_NOT_FOUND", "Không tìm thấy hồ sơ.")
    job = await db.get(JobDescription, screening.job_id, populate_existing=True)
    if job is None:
        raise InterviewError(404, "CAMPAIGN_NOT_FOUND", "Không tìm thấy đợt tuyển dụng.")
    return screening, job


def check_access(screening: Screening, job: JobDescription, user: User, campaign_id: uuid.UUID,
                 *, mutation: bool = False) -> None:
    role = user_role_str(user)
    if role not in ("hr_manager", "admin"):
        raise InterviewError(403, "CHECKER_ROLE_REQUIRED", "Chỉ HR Manager hoặc Admin mới có quyền truy cập vòng phỏng vấn.")
    if job.id != campaign_id:
        raise InterviewError(404, "CAMPAIGN_NOT_FOUND", "Không tìm thấy đợt tuyển dụng.")
    require_final(screening, job, mutation=mutation)


def require_final(screening: Screening, job: JobDescription, *, mutation: bool = False) -> None:
    if derive_hitl_status(screening) != HITLStatus.FINAL_SHORTLISTED:
        raise InterviewError(403, "INTERVIEW_NOT_FINAL_SHORTLISTED", "Hồ sơ chưa được HR chốt Shortlist.")
    if mutation and job.status == JobStatus.ARCHIVED:
        raise InterviewError(409, "CAMPAIGN_ARCHIVED", "Đợt tuyển dụng đã được lưu trữ.")


async def plan_state(db: AsyncSession, screening_id: uuid.UUID) -> InterviewPlanState:
    # All writers hold the parent Screening lock before creating/locking this row.
    state = await db.get(InterviewPlanState, screening_id, with_for_update=True)
    if state is None:
        state = InterviewPlanState(screening_id=screening_id, edit_version=0, next_revision=1)
        db.add(state)
        await db.flush()
    return state


def check_version(state: InterviewPlanState, expected: int) -> None:
    if state.edit_version != expected:
        raise InterviewError(409, "INTERVIEW_PLAN_VERSION_CONFLICT", "Kế hoạch vừa được cập nhật. Vui lòng tải lại.")


async def add_revision(db: AsyncSession, state: InterviewPlanState, screening: Screening, content: PlanContent,
                       *, source: str, input_hash: str, user_id: uuid.UUID | None) -> InterviewPlanRevision:
    revision = InterviewPlanRevision(id=uuid.uuid4(), screening_id=screening.id, revision_number=state.next_revision,
                                     approval_version=get_hitl_version(screening), source=source, input_hash=input_hash,
                                     payload=content.model_dump(mode="json", by_alias=True), created_by_id=user_id)
    state.next_revision += 1
    db.add(revision)
    await db.flush()
    return revision


async def activate_revision(db: AsyncSession, state: InterviewPlanState, screening: Screening,
                            revision: InterviewPlanRevision, user_id: uuid.UUID | None) -> None:
    if revision.screening_id != screening.id or revision.approval_version != get_hitl_version(screening):
        raise InterviewError(409, "INTERVIEW_DRAFT_STALE", "Bản nháp không còn phù hợp với lần duyệt hiện tại.")
    content = PlanContent.model_validate(revision.payload)
    plan = await db.get(InterviewPlan, state.active_plan_id) if state.active_plan_id else None
    if plan is None:
        plan = InterviewPlan(id=uuid.uuid4(), screening_id=screening.id, job_id=screening.job_id,
                             candidate_id=screening.candidate_id, duration_minutes=content.duration_minutes, status="planned")
        db.add(plan)
        await db.flush()
        state.active_plan_id = plan.id
    plan.duration_minutes = content.duration_minutes
    plan.notes = content.notes
    await db.execute(delete(InterviewQuestion).where(InterviewQuestion.interview_plan_id == plan.id))
    for q in content.questions:
        db.add(InterviewQuestion(id=uuid.uuid4(), interview_plan_id=plan.id, category=q.category,
                                 question_text=q.question_text, rationale=q.rationale, target_skill_or_gap=q.target_skill_or_gap,
                                 context_citation=q.context_citation, evaluation_rubric=q.evaluation_rubric.model_dump(),
                                 order_index=q.order_index))
    previous = str(state.active_revision_id) if state.active_revision_id else None
    state.active_revision_id = revision.id
    state.edit_version += 1
    audit_event(db, user_id, screening.id, "INTERVIEW_PLAN_ACTIVATED", {
        "revisionId": str(revision.id), "version": state.edit_version,
    }, {"revisionId": previous})
    await db.flush()
