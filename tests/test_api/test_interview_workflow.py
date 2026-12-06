"""End-to-end API/worker tests. Refuse to connect to the shared or production DB."""

import base64
import os
import uuid
from datetime import timedelta

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.db.session import get_db
from src.interview_config import get_interview_settings
from src.main import app
from src.models import Candidate, JobDescription, Resume, Screening, User, UserRole
from src.models.base import utc_now
from src.models.hitl import AuditLog
from src.models.interview_workflow import (
    CandidatePIIVault,
    InterviewCompensationSnapshot,
    InterviewGenerationJob,
    InterviewPlanRevision,
)
from src.security.dependencies import get_current_user
from src.services.hitl_service import FinalGateDecision, apply_final_gate_decision
from src.services.interview_jobs import claim_job, process_one
from src.services.pii_vault import protect_candidate, protect_resume


@pytest_asyncio.fixture
async def workflow(monkeypatch):
    url = os.environ.get("INTERVIEW_TEST_DATABASE_URL", "")
    if "127.0.0.1:55439/p113_interview_tests" not in url:
        pytest.skip("Set INTERVIEW_TEST_DATABASE_URL to the isolated interview-test PostgreSQL container.")
    monkeypatch.setenv("INTERVIEW_ENABLED", "true")
    monkeypatch.setenv("INTERVIEW_PII_MODE", "vault")
    monkeypatch.setenv("INTERVIEW_KEYS_JSON", '{"v1":"' + base64.b64encode(b"t" * 32).decode() + '"}')
    get_interview_settings.cache_clear()
    engine = create_async_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    actor_id, manager_id, screening_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    async with factory() as db:
        actor = User(id=actor_id, email=f"interview.{actor_id}@example.test", full_name="Recruiter Test", role=UserRole.RECRUITER, hashed_password="test-only", is_active=True)
        manager = User(id=manager_id, email=f"interview.{manager_id}@example.test", full_name="Manager Test", role=UserRole.HR_MANAGER, hashed_password="test-only", is_active=True)
        db.add_all([actor, manager])
        await db.flush()
        campaign = JobDescription(id=uuid.uuid4(), code=f"TEST-{uuid.uuid4().hex[:12]}", title="Python Developer", department="Engineering",
                                   raw_text="Yêu cầu Python và SQL", created_by_id=actor_id, parsed_criteria={"scoring_mode": "experienced"})
        candidate = Candidate(id=uuid.uuid4(), masked_code=f"CAND-{uuid.uuid4().hex[:10]}", full_name="Ứng viên Kiểm Thử", email="candidate@example.test")
        db.add_all([campaign, candidate])
        await db.flush()
        resume = Resume(id=uuid.uuid4(), candidate_id=candidate.id, original_filename="UngVien_CV.pdf", storage_path="private/original.pdf", file_hash=uuid.uuid4().hex * 2,
                         file_size_bytes=100, ocr_raw_text="Ứng viên Kiểm Thử", anonymized_text="Dự án xử lý dữ liệu bằng Python", parsed_data={})
        db.add(resume)
        await db.flush()
        screening = Screening(id=screening_id, job_id=campaign.id, candidate_id=candidate.id, resume_id=resume.id,
                               overall_score=82, score_breakdown={"missing_mandatory_skills": ["SQL"], "matched_mandatory_skills": ["Python"]},
                               flags={"hitl_status": "pending_review", "hitl_version": 0})
        db.add(screening)
        await db.flush()
        await protect_candidate(db, candidate)
        await protect_resume(db, resume)
        await db.commit()
        campaign_id = campaign.id
    async def session_override():
        async with factory() as db:
            try:
                yield db
                await db.commit()
            except Exception:
                await db.rollback()
                raise
    current_identity = {"id": actor_id}
    async def user_override():
        async with factory() as db:
            return await db.get(User, current_identity["id"])
    app.dependency_overrides[get_db] = session_override
    app.dependency_overrides[get_current_user] = user_override
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield {"client": client, "factory": factory, "campaign_id": campaign_id, "screening_id": screening_id,
                   "manager_id": manager_id, "actor_id": actor_id, "identity": current_identity, "candidate_id": candidate.id}
    finally:
        app.dependency_overrides.clear()
        async with factory() as db:
            await db.execute(delete(AuditLog).where(AuditLog.entity_id == screening_id))
            await db.execute(delete(JobDescription).where(JobDescription.id == campaign_id))
            await db.execute(delete(Candidate).where(Candidate.id == candidate.id))
            await db.execute(delete(User).where(User.id.in_([actor_id, manager_id])))
            await db.commit()
        get_interview_settings.cache_clear()
        await engine.dispose()


async def approve(w):
    from src.services.interview_repository import load_screening
    async with w["factory"]() as db:
        screening, _ = await load_screening(db, w["screening_id"], lock=True)
        manager = await db.get(User, w["manager_id"])
        await apply_final_gate_decision(db, screening=screening, checker=manager, decision=FinalGateDecision.FINAL_SHORTLISTED)
        await db.commit()


async def fake_generate(context):
    from tests.test_services.test_interview_core import make_plan
    return make_plan(context)


@pytest.mark.asyncio
async def test_full_approval_worker_reveal_edit_calculate_export_and_revoke(workflow):
    w = workflow
    client = w["client"]
    base = f"/api/campaigns/{w['campaign_id']}/screenings/{w['screening_id']}"
    assert (await client.get(base + "/interview/plan")).status_code == 403
    assert (await client.post(base + "/pii/reveal", json={})).status_code == 403
    await approve(w)
    async with w["factory"]() as db:
        assert await db.scalar(select(func.count()).select_from(InterviewGenerationJob).where(InterviewGenerationJob.screening_id == w["screening_id"])) == 1
        candidate = await db.get(Candidate, w["candidate_id"])
        assert candidate.email == "" and candidate.full_name == candidate.masked_code
        assert await db.get(CandidatePIIVault, candidate.id) is not None
    assert await process_one(w["factory"], fake_generate)
    plan = (await client.get(base + "/interview/plan")).json()
    assert plan["state"] == "ready", plan
    assert len(plan["activePlan"]["questions"]) == 5
    response = await client.post(base + "/pii/reveal", json={"reason": "interview_contact"})
    assert response.status_code == 200, response.text
    assert response.json()["contact"]["email"] == "candidate@example.test"
    assert response.headers["cache-control"] == "no-store"
    # Legacy detail must audit even without includePii=true.
    legacy = await client.get(base)
    assert legacy.status_code == 200, legacy.text
    assert legacy.json()["candidatePii"]["email"] == "candidate@example.test"
    content = {k: v for k, v in plan["activePlan"].items() if k not in ("planId", "revisionId", "revisionNumber", "source")}
    content["notes"] = "Ghi chú hội đồng"
    update_body = {**content, "expectedVersion": plan["activeVersion"]}
    saved = await client.patch(base + "/interview/plan", json=update_body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["state"] == "ready"
    assert (await client.patch(base + "/interview/plan", json=update_body)).status_code == 409
    version = saved.json()["activeVersion"]
    calc = {"amount": "30000000", "insuranceSalary": "10000000", "region": 1, "calculationDate": "2026-11-22"}
    preview = await client.post(base + "/interview/compensation/calculate", json=calc)
    assert preview.status_code == 200, preview.text
    async with w["factory"]() as db:
        assert await db.scalar(select(func.count()).select_from(InterviewCompensationSnapshot).where(InterviewCompensationSnapshot.screening_id == w["screening_id"])) == 0
    calculation = await client.post(base + "/interview/compensation/calculations", json=calc)
    assert calculation.status_code == 201, calculation.text
    for fmt in ("md", "pdf"):
        exported = await client.post(base + "/interview/export", json={"format": fmt, "expectedVersion": version,
                                     "includePii": True, "reason": "interview_export", "calculationId": calculation.json()["savedCalculationId"]})
        assert exported.status_code == 200, exported.text[:200]
        assert exported.content.startswith(b"%PDF") if fmt == "pdf" else "Phiếu phỏng vấn" in exported.text
    questions_pdf = await client.post(base + "/interview/export", json={
        "format": "pdf", "expectedVersion": version, "questionsOnly": True,
    })
    assert questions_pdf.status_code == 200, questions_pdf.text[:200]
    assert questions_pdf.content.startswith(b"%PDF")
    assert "filename*=UTF-8''%E1%BB%A8ng%20vi%C3%AAn%20Ki%E1%BB%83m%20Th%E1%BB%AD.pdf" in questions_pdf.headers["content-disposition"]
    async with w["factory"]() as db:
        name_access = (await db.scalars(select(AuditLog).where(
            AuditLog.entity_id == w["screening_id"], AuditLog.action == "PII_DE_ANONYMIZED",
        ))).all()
        assert any((row.new_values or {}).get("channel") == "export_questions_pdf"
                   and (row.new_values or {}).get("fields") == ["full_name"] for row in name_access)
    from src.services.interview_repository import load_screening
    async with w["factory"]() as db:
        screening, _ = await load_screening(db, w["screening_id"], lock=True)
        manager = await db.get(User, w["manager_id"])
        await apply_final_gate_decision(db, screening=screening, checker=manager, decision=FinalGateDecision.RETURN_TO_PENDING, reason="Kiểm tra lại chứng chỉ")
        await db.commit()
    assert (await client.get(base + "/interview/plan")).status_code == 403
    async with w["factory"]() as db:
        audits = (await db.scalars(select(AuditLog).where(AuditLog.entity_id == w["screening_id"]))).all()
        accesses = [a for a in audits if (a.new_values or {}).get("eventType") == "PII_UNMASK"]
        assert len(accesses) >= 4


@pytest.mark.asyncio
async def test_worker_lease_and_approval_rollback(workflow):
    from src.services.interview_repository import load_screening
    w = workflow
    async with w["factory"]() as db:
        screening, _ = await load_screening(db, w["screening_id"], lock=True)
        manager = await db.get(User, w["manager_id"])
        await apply_final_gate_decision(db, screening=screening, checker=manager, decision=FinalGateDecision.FINAL_SHORTLISTED)
        await db.rollback()
    async with w["factory"]() as db:
        assert await db.scalar(select(func.count()).select_from(InterviewGenerationJob).where(InterviewGenerationJob.screening_id == w["screening_id"])) == 0
    await approve(w)
    claim = await claim_job(w["factory"])
    assert claim
    # A second worker cannot claim the same unexpired task.
    second = await claim_job(w["factory"])
    assert second is None or second[0] != claim[0]
    async with w["factory"]() as db:
        job = await db.get(InterviewGenerationJob, claim[0])
        job.lease_until = utc_now() - timedelta(seconds=1)
        await db.commit()
    assert await process_one(w["factory"], fake_generate)


@pytest.mark.asyncio
async def test_real_final_gate_api_bulk_mixed_and_pii_list_audit(workflow):
    w = workflow
    w["identity"]["id"] = w["manager_id"]
    base = f"/api/campaigns/{w['campaign_id']}/screenings"
    payload = {"screeningIds": [str(w["screening_id"]), str(uuid.uuid4())], "decision": "FINAL_SHORTLISTED", "reason": "Đủ điều kiện phỏng vấn"}
    result = await w["client"].post(base + "/bulk-final-decision", json=payload)
    assert result.status_code == 200, result.text
    assert result.json()["processedCount"] == 1
    assert result.json()["failedCount"] == 1
    async with w["factory"]() as db:
        jobs = await db.scalar(select(func.count()).select_from(InterviewGenerationJob).where(InterviewGenerationJob.screening_id == w["screening_id"]))
        assert jobs == 1
        before = await db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.entity_id == w["screening_id"]))
    listing = await w["client"].get(base, params={"blindMode": "false", "hitlStatus": "final_shortlisted", "size": 1})
    assert listing.status_code == 200, listing.text
    assert listing.json()["items"][0]["candidatePii"]["email"] == "candidate@example.test"
    async with w["factory"]() as db:
        after = await db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.entity_id == w["screening_id"]))
        assert after == before + 1
    wrong_scope = await w["client"].get(f"/api/campaigns/{uuid.uuid4()}/screenings/{w['screening_id']}/interview/plan")
    assert wrong_scope.status_code == 404


@pytest.mark.asyncio
async def test_regenerate_draft_idempotency_and_activation(workflow):
    w = workflow
    await approve(w)
    await process_one(w["factory"], fake_generate)
    base = f"/api/campaigns/{w['campaign_id']}/screenings/{w['screening_id']}/interview"
    initial = (await w["client"].get(base + "/plan")).json()
    request = {"mode": "regenerate", "expectedVersion": initial["activeVersion"], "requestKey": str(uuid.uuid4())}
    response = await w["client"].post(base + "/generations", json=request)
    assert response.status_code == 202, response.text
    assert (await w["client"].post(base + "/generations", json=request)).status_code == 202
    assert await process_one(w["factory"], fake_generate)
    generated = (await w["client"].get(base + "/plan")).json()
    assert generated["state"] == "ready_with_draft"
    assert generated["activeVersion"] == initial["activeVersion"]
    activated = await w["client"].post(base + "/plan/activate", json={"draftRevisionId": generated["draft"]["revisionId"], "expectedVersion": initial["activeVersion"]})
    assert activated.status_code == 200, activated.text
    assert activated.json()["activeVersion"] == initial["activeVersion"] + 1
    # Replay retains its original meaning after active version changes.
    assert (await w["client"].post(base + "/generations", json=request)).status_code == 200
    async with w["factory"]() as db:
        count = await db.scalar(select(func.count()).select_from(InterviewPlanRevision).where(InterviewPlanRevision.screening_id == w["screening_id"]))
        assert count == 2


@pytest.mark.asyncio
async def test_return_during_generation_prevents_publish(workflow):
    from src.services.interview_repository import load_screening
    w = workflow
    await approve(w)
    async def revoke_then_generate(context):
        async with w["factory"]() as db:
            screening, _ = await load_screening(db, w["screening_id"], lock=True)
            manager = await db.get(User, w["manager_id"])
            await apply_final_gate_decision(db, screening=screening, checker=manager, decision=FinalGateDecision.RETURN_TO_PENDING, reason="Kiểm tra lại hồ sơ trước khi phỏng vấn")
            await db.commit()
        return await fake_generate(context)
    await process_one(w["factory"], revoke_then_generate)
    async with w["factory"]() as db:
        assert await db.scalar(select(func.count()).select_from(InterviewPlanRevision).where(InterviewPlanRevision.screening_id == w["screening_id"])) == 0
        job = (await db.scalars(select(InterviewGenerationJob).where(InterviewGenerationJob.screening_id == w["screening_id"]))).one()
        assert job.state == "cancelled"


@pytest.mark.asyncio
async def test_backfill_dry_run_and_repeat_apply_are_safe(workflow, monkeypatch, capsys):
    from scripts import backfill_interview_pii
    monkeypatch.setattr(backfill_interview_pii, "async_session_factory", workflow["factory"])
    await backfill_interview_pii.run(False, workflow["candidate_id"], 20)
    assert "'applied': False" in capsys.readouterr().out
    await backfill_interview_pii.run(True, workflow["candidate_id"], 20)
    await backfill_interview_pii.run(True, workflow["candidate_id"], 20)
    output = capsys.readouterr().out
    assert "candidate@example.test" not in output
    base = f"/api/campaigns/{workflow['campaign_id']}/screenings/{workflow['screening_id']}"
    await approve(workflow)
    reveal = await workflow["client"].post(base + "/pii/reveal", json={})
    assert reveal.status_code == 200
    assert reveal.json()["contact"]["email"] == "candidate@example.test"
