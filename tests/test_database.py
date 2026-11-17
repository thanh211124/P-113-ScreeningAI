import pytest
from sqlalchemy import text

from src.db.session import async_session_factory, engine
from src.models import (
    Candidate,
    CompensationReconciliation,
    HITLAction,
    HITLReview,
    Resume,
    ResumeStatus,
    Screening,
    ScreeningStage,
)


@pytest.mark.asyncio
async def test_database_connectivity():
    """Verify Neon PostgreSQL connection and server version."""
    async with engine.connect() as conn:
        res = await conn.execute(text("SELECT version();"))
        version = res.scalar()
        assert version is not None
        assert "PostgreSQL" in version


@pytest.mark.asyncio
async def test_seeded_data_exists():
    """Verify that seed data (Users, Skills, JD) is properly populated."""
    async with async_session_factory() as session:
        # Check users
        users = (await session.execute(text("SELECT role, email FROM users ORDER BY role;"))).fetchall()
        assert len(users) >= 2
        emails = [u[1] for u in users]
        assert "hr_manager@enterprise.com" in emails
        assert "recruiter@enterprise.com" in emails

        # Check standard skills
        skills = (await session.execute(text("SELECT count(*) FROM standard_skills;"))).scalar()
        assert skills >= 7

        # Check sample JD
        jds = (
            await session.execute(text("SELECT code, title FROM job_descriptions WHERE code='JD-BO-01';"))
        ).fetchone()
        assert jds is not None
        assert jds[0] == "JD-BO-01"


@pytest.mark.asyncio
async def test_candidate_screening_and_reconciliation_flow():
    """Verify end-to-end ORM creation: Candidate -> Resume -> Screening -> HITL Review -> Compensation."""
    async with async_session_factory() as session:
        # 1. Fetch test recruiter and sample JD
        recruiter = (await session.execute(text("SELECT id FROM users WHERE role='recruiter' LIMIT 1;"))).fetchone()
        assert recruiter is not None
        recruiter_id = recruiter[0]

        jd = (await session.execute(text("SELECT id FROM job_descriptions WHERE code='JD-BO-01' LIMIT 1;"))).fetchone()
        assert jd is not None
        jd_id = jd[0]

        # 2. Create Candidate with Masked Code for Anti-Bias
        test_masked_code = "CAND-TEST-0001"
        # Cleanup if exists
        await session.execute(text(f"DELETE FROM candidates WHERE masked_code = '{test_masked_code}';"))
        await session.commit()

        candidate = Candidate(
            masked_code=test_masked_code,
            full_name="Le Van Test",
            email="candidate.test@example.com",
            phone="0912345678",
            total_experience_years=4.5,
            highest_education="Đại học Bách Khoa",
        )
        session.add(candidate)
        await session.flush()

        # 3. Create Resume with file hash & anonymized text
        resume = Resume(
            candidate_id=candidate.id,
            original_filename="cv_levan_test.pdf",
            storage_path="s3://documents/cv_levan_test.pdf",
            file_hash="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
            file_size_bytes=102400,
            mime_type="application/pdf",
            anonymized_text="Candidate with 4.5 years experience in Python, FastAPI, PostgreSQL",
            parsed_data={"skills": ["Python", "FastAPI", "PostgreSQL"], "years": 4.5},
            status=ResumeStatus.PARSED,
        )
        session.add(resume)
        await session.flush()

        # 4. Create Screening Record with deterministic & semantic scores
        screening = Screening(
            job_id=jd_id,
            candidate_id=candidate.id,
            resume_id=resume.id,
            stage=ScreeningStage.SCREENED,
            overall_score=88.5,
            skill_score=92.0,
            experience_score=85.0,
            education_score=85.0,
            deterministic_score=90.0,
            semantic_score=87.0,
            score_breakdown={
                "matched_skills": ["Python", "FastAPI", "PostgreSQL"],
                "missing_skills": ["LangGraph"],
                "tenure_verified_months": 54,
            },
            ai_rationale="Ứng viên đáp ứng đầy đủ yêu cầu kinh nghiệm backend và cơ sở dữ liệu.",
            confidence_score=0.92,
        )
        session.add(screening)
        await session.flush()

        # 5. Record HITL Decision (Recruiter approves shortlist)
        hitl = HITLReview(
            screening_id=screening.id,
            reviewer_id=recruiter_id,
            reviewer_role="recruiter",
            action=HITLAction.APPROVE_SHORTLIST,
            previous_stage="screened",
            new_stage="shortlisted",
            original_score=88.5,
            feedback_reason="Kinh nghiệm thực tế phù hợp, đối soát bằng cấp đầy đủ.",
        )
        session.add(hitl)

        # 6. Record 100% Deterministic Compensation Reconciliation
        comp = CompensationReconciliation(
            screening_id=screening.id,
            expected_salary=35000000.0,
            jd_budget_min=30000000.0,
            jd_budget_max=45000000.0,
            currency="VND",
            calculated_gross=35000000.0,
            estimated_pit=3450000.0,
            social_insurance=3675000.0,
            employer_total_cost=42525000.0,
            variance_from_budget_max=10000000.0,
            is_within_budget=True,
            reconciliation_status="compliant",
            calculation_trace={"tax_bracket": "bậc 4", "si_rate": "10.5%", "employer_si_rate": "21.5%"},
        )
        session.add(comp)
        await session.commit()

        # Verify query back
        res_screening = await session.get(Screening, screening.id)
        assert res_screening is not None
        assert res_screening.overall_score == 88.5
        assert res_screening.deterministic_score == 90.0

        # Clean up test candidate (cascades to resume, screening, hitl, comp)
        await session.delete(candidate)
        await session.commit()
