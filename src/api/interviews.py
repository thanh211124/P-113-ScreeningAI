"""US-19..21 routes; all writes lock and recheck the original screening approval."""

from __future__ import annotations

import hashlib
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer, joinedload

from src.db.session import get_db, get_read_db
from src.interview_config import get_interview_settings
from src.models.base import utc_now
from src.models.interview_workflow import (
    InterviewCompensationSnapshot,
    InterviewGenerationJob,
    InterviewPlanRevision,
    InterviewPlanState,
)
from src.models.job import JobDescription
from src.models.screening import Screening
from src.models.user import User
from src.schemas.interview import (
    ActivateRequest,
    CompensationInput,
    ExportRequest,
    GenerateRequest,
    ManagerPreferenceInput,
    PlanContent,
    PlanEdit,
    RevealRequest,
)
from src.security.dependencies import get_current_user
from src.services.compensation_calculator import calculate_compensation, policy_for
from src.services.hitl_service import HITLStatus, derive_hitl_status, get_hitl_version, user_role_str
from src.services.interview_context import (
    build_grounding_sources,
    build_screening_summary,
    context_hash,
    matches_input_hash,
    validate_grounding,
)
from src.services.interview_errors import InterviewError
from src.services.interview_export import export_markdown, question_pdf_disposition, render_pdf
from src.services.interview_jobs import encode_job_mode, on_final_decision, wake_interview_worker
from src.services.interview_repository import (
    activate_revision,
    add_revision,
    check_access,
    check_version,
    load_screening,
    plan_state,
)
from src.services.manager_preferences import build_context, get_preference, preference_out, save_preference
from src.services.pii_vault import access_contact, audit_event

router = APIRouter(tags=["Interview Round 2"])
DB = Annotated[AsyncSession, Depends(get_db)]
ReadDB = Annotated[AsyncSession, Depends(get_read_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]
BASE = "/campaigns/{campaign_id}/screenings/{screening_id}"


def require_enabled():
    if not get_interview_settings().enabled:
        raise InterviewError(503, "INTERVIEW_NOT_ENABLED", "Vòng phỏng vấn chưa được bật; cần áp dụng migration và cấu hình.")


async def scoped(db, campaign_id, screening_id, user, mutation=False):
    require_enabled()
    screening, campaign = await load_screening(db, screening_id, lock=mutation)
    check_access(screening, campaign, user, campaign_id, mutation=mutation)
    return screening, campaign


def revision_out(revision):
    return None if revision is None else {"revisionId": str(revision.id), "revisionNumber": revision.revision_number,
                                         "source": revision.source, **revision.payload}


async def envelope(db, screening, campaign):
    state = await db.get(InterviewPlanState, screening.id)
    active = await db.get(InterviewPlanRevision, state.active_revision_id) if state and state.active_revision_id else None
    job = (await db.scalars(select(InterviewGenerationJob).where(
        InterviewGenerationJob.screening_id == screening.id,
        InterviewGenerationJob.approval_version == get_hitl_version(screening),
    ).order_by(InterviewGenerationJob.created_at.desc(), InterviewGenerationJob.id.desc()).limit(1))).first()
    draft = await db.get(InterviewPlanRevision, job.result_revision_id) if job and job.result_revision_id else None
    if active and draft and draft.revision_number <= active.revision_number:
        draft = None
    status = ("ready_with_draft" if draft else "ready") if active else (job.state if job else "not_generated")
    if status == "succeeded":
        status = "ready_with_draft"
    context = await build_context(db, screening, campaign)
    return {"screeningId": str(screening.id), "maskedCode": screening.candidate.masked_code, "state": status,
            "activeVersion": state.edit_version if state else 0,
            "sourceChanged": bool(active and (active.approval_version != get_hitl_version(screening) or
                                              not matches_input_hash(active.input_hash, context))),
            "activePlan": {"planId": str(state.active_plan_id), **revision_out(active)} if active else None,
            "draft": revision_out(draft),
            "job": {"id": str(job.id), "state": job.state, "attempts": job.attempts, "errorCode": job.error_code} if job else None,
            "groundingSources": build_grounding_sources(context),
            "screeningSummary": build_screening_summary(screening, campaign, context)}


@router.get("/campaigns/{campaign_id}/interviews")
async def list_interviews(campaign_id: uuid.UUID, user: CurrentUser, db: ReadDB,
                          page: Annotated[int, Query(ge=1)] = 1, size: Annotated[int, Query(ge=1, le=100)] = 20):
    require_enabled()
    if user_role_str(user) not in ("hr_manager", "admin"):
        raise InterviewError(403, "CHECKER_ROLE_REQUIRED", "Chỉ HR Manager hoặc Admin mới có quyền truy cập vòng phỏng vấn.")
    campaign = await db.scalar(
        select(JobDescription)
        .options(defer(JobDescription.raw_text))
        .where(JobDescription.id == campaign_id)
    )
    if campaign is None:
        raise InterviewError(404, "CAMPAIGN_NOT_FOUND", "Không tìm thấy đợt tuyển dụng.")
    rows = (
        await db.scalars(
            select(Screening)
            .where(Screening.job_id == campaign_id)
            .options(
                joinedload(Screening.candidate),
                defer(Screening.ai_rationale),
                defer(Screening.score_breakdown),
            )
            .order_by(Screening.rank_position.nullslast(), Screening.id)
        )
    ).all()
    rows = [s for s in rows if derive_hitl_status(s) == HITLStatus.FINAL_SHORTLISTED]
    page_rows = rows[(page - 1) * size:page * size]
    state_map: dict[uuid.UUID, InterviewPlanState] = {}
    job_map: dict[uuid.UUID, InterviewGenerationJob] = {}
    rev_num_map: dict[uuid.UUID, int] = {}
    if page_rows:
        s_ids = [s.id for s in page_rows]
        version_map = {s.id: get_hitl_version(s) for s in page_rows}
        states = (await db.scalars(select(InterviewPlanState).where(InterviewPlanState.screening_id.in_(s_ids)))).all()
        state_map = {st.screening_id: st for st in states}
        jobs = (
            await db.scalars(
                select(InterviewGenerationJob)
                .where(InterviewGenerationJob.screening_id.in_(s_ids))
                .order_by(InterviewGenerationJob.created_at.desc(), InterviewGenerationJob.id.desc())
            )
        ).all()
        for jb in jobs:
            if jb.screening_id not in job_map and jb.approval_version == version_map.get(jb.screening_id):
                job_map[jb.screening_id] = jb
        rev_ids = {
            rid
            for rid in (
                *(st.active_revision_id for st in states),
                *(jb.result_revision_id for jb in job_map.values()),
            )
            if rid is not None
        }
        if rev_ids:
            rev_rows = (
                await db.execute(
                    select(InterviewPlanRevision.id, InterviewPlanRevision.revision_number)
                    .where(InterviewPlanRevision.id.in_(rev_ids))
                )
            ).all()
            rev_num_map = {rid: rnum for rid, rnum in rev_rows}
    items = []
    for s in page_rows:
        state = state_map.get(s.id)
        job = job_map.get(s.id)
        has_active = bool(state and state.active_revision_id)
        active_rev_num = rev_num_map.get(state.active_revision_id, 0) if state and state.active_revision_id else 0
        draft_rev_num = rev_num_map.get(job.result_revision_id, 0) if job and job.result_revision_id else 0
        if job and job.state in ("pending", "running"):
            plan_status = job.state
        elif has_active:
            plan_status = "ready_with_draft" if draft_rev_num > active_rev_num else "ready"
        elif job:
            plan_status = "ready_with_draft" if job.state == "succeeded" else job.state
        else:
            plan_status = "not_generated"
        items.append({
            "screeningId": str(s.id),
            "maskedCode": s.candidate.masked_code,
            "rank": s.rank_position,
            "overallScore": round(float(s.overall_score), 1) if s.overall_score is not None else None,
            "activeVersion": state.edit_version if state else 0,
            "planStatus": plan_status,
        })
    return {"items": items, "total": len(rows), "page": page, "size": size}


@router.post(BASE + "/pii/reveal")
async def reveal_pii(campaign_id: uuid.UUID, screening_id: uuid.UUID, payload: RevealRequest,
                     user: CurrentUser, db: DB, response: Response):
    screening, _ = await scoped(db, campaign_id, screening_id, user)
    contact, audit_id = await access_contact(db, screening, user, payload.reason)
    await db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"screeningId": str(screening_id), "maskedCode": screening.candidate.masked_code,
            "contact": {"".join([k.split('_')[0], *[part.title() for part in k.split('_')[1:]]]): v for k, v in contact.items()},
            "auditId": str(audit_id)}


@router.get(BASE + "/interview/plan")
async def get_plan(campaign_id: uuid.UUID, screening_id: uuid.UUID, user: CurrentUser, db: ReadDB):
    screening, campaign = await scoped(db, campaign_id, screening_id, user)
    return await envelope(db, screening, campaign)


@router.get(BASE + "/interview/preferences")
async def get_manager_preference(campaign_id: uuid.UUID, screening_id: uuid.UUID, user: CurrentUser, db: ReadDB):
    screening, campaign = await scoped(db, campaign_id, screening_id, user)
    return {**preference_out(await get_preference(db, screening.reviewed_by_id, campaign.department), campaign.department),
            "canEdit": screening.reviewed_by_id == user.id}


@router.put(BASE + "/interview/preferences")
async def put_manager_preference(campaign_id: uuid.UUID, screening_id: uuid.UUID, payload: ManagerPreferenceInput,
                                 user: CurrentUser, db: DB):
    screening, campaign = await scoped(db, campaign_id, screening_id, user, mutation=True)
    if screening.reviewed_by_id != user.id:
        raise InterviewError(403, "PREFERENCE_OWNER_REQUIRED", "Chỉ người chốt shortlist được sửa tiêu chí ưu tiên của mình.")
    row = await save_preference(db, user, campaign.department, payload)
    result = preference_out(row, campaign.department)
    await db.commit()
    return {**result, "canEdit": True}


@router.post(BASE + "/interview/generations")
async def request_generation(campaign_id: uuid.UUID, screening_id: uuid.UUID, payload: GenerateRequest,
                              user: CurrentUser, db: DB, response: Response):
    screening, campaign = await scoped(db, campaign_id, screening_id, user, mutation=True)
    state = await plan_state(db, screening.id)
    if payload.mode == "initial" and state.active_revision_id:
        return await envelope(db, screening, campaign)
    if payload.mode == "regenerate":
        replay_key = f"manual:{user.id}:{screening.id}:{payload.request_key}"
        replay_fingerprint = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
        replay = (await db.scalars(select(InterviewGenerationJob).where(InterviewGenerationJob.generation_key == replay_key))).first()
        if replay is not None:
            if replay.request_fingerprint != replay_fingerprint:
                raise InterviewError(409, "IDEMPOTENCY_KEY_CONFLICT", "Khóa request đã dùng với nội dung khác.")
            response.status_code = 200 if replay.state == "succeeded" else 202
            return await envelope(db, screening, campaign)
    check_version(state, payload.expected_version)
    if payload.mode == "initial":
        if state.active_revision_id:
            return await envelope(db, screening, campaign)
        await on_final_decision(db, screening, user.id, difficulty=payload.difficulty)
    elif payload.mode == "retry":
        job = (await db.scalars(select(InterviewGenerationJob).where(
            InterviewGenerationJob.screening_id == screening.id,
            InterviewGenerationJob.approval_version == get_hitl_version(screening),
        ).order_by(InterviewGenerationJob.created_at.desc()).limit(1).with_for_update())).first()
        if job is None or job.state not in ("failed", "pending", "running"):
            raise InterviewError(409, "INTERVIEW_RETRY_UNAVAILABLE", "Không có tác vụ lỗi để thử lại.")
        if job.state == "failed":
            job.mode = encode_job_mode(job.mode, payload.difficulty)
            job.state, job.attempts, job.error_code, job.available_at = "pending", 0, None, utc_now()
    else:
        key = f"manual:{user.id}:{screening.id}:{payload.request_key}"
        fingerprint = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
        prior = (await db.scalars(select(InterviewGenerationJob).where(InterviewGenerationJob.generation_key == key))).first()
        if prior and prior.request_fingerprint != fingerprint:
            raise InterviewError(409, "IDEMPOTENCY_KEY_CONFLICT", "Khóa request đã dùng với nội dung khác.")
        if prior is None:
            db.add(InterviewGenerationJob(id=uuid.uuid4(), screening_id=screening.id, generation_key=key,
                                          approval_version=get_hitl_version(screening),
                                          mode=encode_job_mode("regenerate", payload.difficulty), state="pending",
                                          requested_version=state.edit_version, request_fingerprint=fingerprint, created_by_id=user.id))
    await db.commit()
    wake_interview_worker()
    response.status_code = 202
    return await envelope(db, screening, campaign)


@router.patch(BASE + "/interview/plan")
async def edit_plan(campaign_id: uuid.UUID, screening_id: uuid.UUID, payload: PlanEdit, user: CurrentUser, db: DB):
    screening, campaign = await scoped(db, campaign_id, screening_id, user, mutation=True)
    state = await plan_state(db, screening.id)
    check_version(state, payload.expected_version)
    if not state.active_revision_id:
        raise InterviewError(409, "INTERVIEW_PLAN_NOT_READY", "Chưa có kế hoạch để chỉnh sửa.")
    content = PlanContent.model_validate(payload.model_dump(exclude={"expected_version"}))
    context = await build_context(db, screening, campaign)
    validate_grounding(content, context, allow_ungrounded_manual=True)
    revision = await add_revision(db, state, screening, content, source="manual", input_hash=context_hash(context), user_id=user.id)
    await activate_revision(db, state, screening, revision, user.id)
    await db.commit()
    return await envelope(db, screening, campaign)


@router.post(BASE + "/interview/plan/activate")
async def activate_plan(campaign_id: uuid.UUID, screening_id: uuid.UUID, payload: ActivateRequest, user: CurrentUser, db: DB):
    screening, campaign = await scoped(db, campaign_id, screening_id, user, mutation=True)
    state = await plan_state(db, screening.id)
    check_version(state, payload.expected_version)
    revision = await db.get(InterviewPlanRevision, payload.draft_revision_id)
    if revision is None or revision.screening_id != screening.id:
        raise InterviewError(404, "INTERVIEW_RESOURCE_NOT_FOUND", "Không tìm thấy bản nháp.")
    context = await build_context(db, screening, campaign)
    if not matches_input_hash(revision.input_hash, context):
        raise InterviewError(409, "INTERVIEW_DRAFT_STALE", "Nguồn hồ sơ đã thay đổi.")
    validate_grounding(PlanContent.model_validate(revision.payload), context)
    await activate_revision(db, state, screening, revision, user.id)
    await db.commit()
    return await envelope(db, screening, campaign)


@router.get("/interviews/compensation-policies")
async def compensation_policies(user: CurrentUser, calculation_date: Annotated[str, Query(alias="calculationDate")]):
    from datetime import date

    require_enabled()
    try:
        day = date.fromisoformat(calculation_date)
    except ValueError as exc:
        raise InterviewError(422, "COMPENSATION_INPUT_INVALID", "Ngày tính lương không hợp lệ.") from exc
    return {"items": [policy_for(day)]}


@router.post(BASE + "/interview/compensation/calculate")
async def preview_compensation(campaign_id: uuid.UUID, screening_id: uuid.UUID, payload: CompensationInput, user: CurrentUser, db: DB):
    _, campaign = await scoped(db, campaign_id, screening_id, user)
    return calculate_compensation(payload, budget_min=campaign.min_salary, budget_max=campaign.max_salary, budget_currency=campaign.currency)


@router.post(BASE + "/interview/compensation/calculations", status_code=201)
async def save_compensation(campaign_id: uuid.UUID, screening_id: uuid.UUID, payload: CompensationInput, user: CurrentUser, db: DB):
    screening, campaign = await scoped(db, campaign_id, screening_id, user, mutation=True)
    result = calculate_compensation(payload, budget_min=campaign.min_salary, budget_max=campaign.max_salary, budget_currency=campaign.currency)
    record = InterviewCompensationSnapshot(id=uuid.uuid4(), screening_id=screening.id,
                                           approval_version=get_hitl_version(screening), created_by_id=user.id,
                                           policy_id=result["policy"]["id"], payload=result)
    db.add(record)
    audit_event(db, user.id, screening.id, "INTERVIEW_COMPENSATION_SAVED", {"calculationId": str(record.id)})
    await db.commit()
    return {"savedCalculationId": str(record.id), **result}


@router.get(BASE + "/interview/compensation/calculations")
async def saved_compensations(campaign_id: uuid.UUID, screening_id: uuid.UUID, user: CurrentUser, db: ReadDB):
    screening, _ = await scoped(db, campaign_id, screening_id, user)
    rows = (await db.scalars(select(InterviewCompensationSnapshot).where(
        InterviewCompensationSnapshot.screening_id == screening.id,
    ).order_by(InterviewCompensationSnapshot.created_at.desc(), InterviewCompensationSnapshot.id.desc()).limit(100))).all()
    return {"items": [{"savedCalculationId": str(row.id), "createdAt": row.created_at, **row.payload} for row in rows]}


@router.post(BASE + "/interview/export")
async def export_interview(campaign_id: uuid.UUID, screening_id: uuid.UUID, payload: ExportRequest, user: CurrentUser, db: DB):
    screening, campaign = await scoped(db, campaign_id, screening_id, user)
    state = await plan_state(db, screening.id)
    check_version(state, payload.expected_version)
    revision = await db.get(InterviewPlanRevision, state.active_revision_id) if state.active_revision_id else None
    if revision is None or revision.approval_version != get_hitl_version(screening) or not matches_input_hash(revision.input_hash, await build_context(db, screening, campaign)):
        raise InterviewError(409, "INTERVIEW_DRAFT_STALE", "Chưa có kế hoạch hợp lệ cho lần duyệt này.")
    contact = None
    candidate_label = screening.candidate.masked_code
    if payload.questions_only:
        contact, _ = await access_contact(db, screening, user, "interview_export", "export_questions_pdf", fields=("full_name",))
        candidate_label = str(contact.get("full_name") or "").strip()
        if not candidate_label or candidate_label == screening.candidate.masked_code:
            raise InterviewError(409, "INTERVIEW_CANDIDATE_NAME_UNAVAILABLE", "Chưa có tên thật của ứng viên để xuất PDF.")
    elif payload.include_pii:
        contact, _ = await access_contact(db, screening, user, "interview_export", "export")
    calculation = None
    if payload.calculation_id:
        saved = await db.get(InterviewCompensationSnapshot, payload.calculation_id)
        if saved is None or saved.screening_id != screening.id:
            raise InterviewError(404, "INTERVIEW_RESOURCE_NOT_FOUND", "Không tìm thấy bản tính của hồ sơ.")
        calculation = saved.payload
    document = export_markdown(candidate_label, campaign.title, revision.payload,
                               state.edit_version, contact=contact, calculation=calculation,
                               questions_only=payload.questions_only)
    content = render_pdf(document) if payload.format == "pdf" else document.encode("utf-8")
    disposition = question_pdf_disposition(candidate_label) if payload.questions_only else (
        f'attachment; filename="interview_{screening.candidate.masked_code}_v{state.edit_version}.{payload.format}"'
    )
    audit_event(db, user.id, screening.id, "INTERVIEW_EXPORTED", {"format": payload.format, "version": state.edit_version,
                                                                "includePii": payload.include_pii or payload.questions_only,
                                                                "piiFields": ["full_name"] if payload.questions_only else None,
                                                                "questionsOnly": payload.questions_only})
    await db.commit()
    return Response(content, media_type="application/pdf" if payload.format == "pdf" else "text/markdown; charset=utf-8",
                    headers={"Content-Disposition": disposition, "Cache-Control": "no-store"})
