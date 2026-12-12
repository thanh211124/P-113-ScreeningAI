"""Unit tests cho LangGraph Screening Agent (`src/agents/screening_graph.py`)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.agents.screening_graph import run_screening_graph
from src.models.screening import AIVerdict, ScreeningStage
from src.services.cv_parser import CandidatePII, ParsedCV
from src.services.screening_service import CandidateEvaluationLLM


def _make_job(*, min_exp: float = 2.0) -> SimpleNamespace:
    return SimpleNamespace(
        title="Senior Backend Engineer (Python / FastAPI)",
        department="Engineering",
        experience_years_min=min_exp,
        max_salary=None,
        currency="VND",
        education_level="Đại học",
        weights={
            "skill_weight": 0.4,
            "experience_weight": 0.3,
            "education_weight": 0.15,
            "domain_weight": 0.15,
        },
        parsed_criteria={
            "scoring_mode": "experienced",
            "experience_is_hard_filter": True,
            "mandatory_skills": ["Python", "FastAPI", "PostgreSQL"],
            "preferred_skills": ["Docker", "Redis"],
            "domain": "SaaS Backend",
        },
    )


def _make_cv(*, exp_years: float = 4.0, skills: list[str] | None = None) -> ParsedCV:
    return ParsedCV(
        source_type="pdf",
        file_hash="hash-lg01",
        masked_code="CAND-LG01",
        pii=CandidatePII(full_name="Test User", email="test@example.com"),
        raw_text="Senior Backend Engineer with 4 years of Python, FastAPI, PostgreSQL, Docker.",
        anonymized_text=(
            "WORK EXPERIENCE\n"
            "Senior Backend Engineer (2022 - 2026): Built high-throughput REST APIs using Python, FastAPI, PostgreSQL and Docker.\n"
            "EDUCATION\n"
            "B.Sc. Computer Science - University of Engineering."
        ),
        skills=skills if skills is not None else ["Python", "FastAPI", "PostgreSQL", "Docker"],
        total_experience_years=exp_years,
        highest_education="Đại học",
    )


@pytest.mark.asyncio
async def test_screening_graph_short_circuits_on_hard_gate_fail_with_zero_llm_calls():
    llm_calls = 0

    async def fake_llm(*_args, **_kwargs):
        nonlocal llm_calls
        llm_calls += 1
        raise AssertionError("LLM must not be called when Stage 1 hard gate fails")

    res = await run_screening_graph(
        _make_cv(exp_years=0.5),
        _make_job(min_exp=3.0),
        llm_evaluator=fake_llm,
    )

    assert llm_calls == 0
    assert res.knockout_passed is False
    assert res.verdict == AIVerdict.NOT_FIT
    assert res.stage == ScreeningStage.REJECTED
    nodes = [step["node"] for step in res.score_breakdown["agent_trace"]]
    assert nodes == ["hard_knockout_gate", "short_circuit_reject"]
    assert res.score_breakdown["orchestrator"] == "langgraph_screening_agent_v1"


@pytest.mark.asyncio
async def test_screening_graph_runs_rag_score_verify_and_verdict():
    async def fake_llm(*_args, **_kwargs):
        return (
            CandidateEvaluationLLM(
                skill_score=90.0,
                experience_score=85.0,
                education_score=80.0,
                domain_score=85.0,
                matched_mandatory_skills=["Python", "FastAPI", "PostgreSQL"],
                missing_mandatory_skills=[],
                evidence_quotes=[
                    "Built high-throughput REST APIs using Python, FastAPI, PostgreSQL and Docker.",
                ],
                ai_rationale="Tổng quan: Ứng viên phù hợp cao với vị trí Backend Python.",
            ),
            {"model": "gpt-4o-mini", "prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150, "estimated_cost_usd": 0.0001},
        )

    res = await run_screening_graph(
        _make_cv(),
        _make_job(),
        llm_evaluator=fake_llm,
    )

    assert res.knockout_passed is True
    assert res.verdict == AIVerdict.STRONG_MATCH
    assert res.overall_score == pytest.approx(86.25)
    assert len(res.score_breakdown["rag_references"]) >= 1
    assert res.score_breakdown["rag_references"][0]["slug"] == "backend-python-senior"
    nodes = [step["node"] for step in res.score_breakdown["agent_trace"]]
    assert nodes == [
        "hard_knockout_gate",
        "retrieve_jd_benchmark",
        "semantic_score",
        "verify_evidence",
        "compute_weighted_verdict",
    ]


@pytest.mark.asyncio
async def test_screening_graph_self_repairs_unverified_evidence_once():
    repair_calls = 0

    async def fake_llm(*_args, **_kwargs):
        return (
            CandidateEvaluationLLM(
                skill_score=82.0,
                experience_score=80.0,
                education_score=80.0,
                domain_score=80.0,
                matched_mandatory_skills=["Python", "FastAPI", "PostgreSQL"],
                missing_mandatory_skills=[],
                evidence_quotes=["This hallucinated quote does not exist anywhere in CV"],
                ai_rationale="Tổng quan: Phù hợp tốt.",
            ),
            {"model": "gpt-4o-mini", "prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150, "estimated_cost_usd": 0.0001},
        )

    async def fake_repair(_cv, _verified, _unverified):
        nonlocal repair_calls
        repair_calls += 1
        return (
            ["Built high-throughput REST APIs using Python, FastAPI, PostgreSQL and Docker."],
            {"model": "gpt-4o-mini", "prompt_tokens": 40, "completion_tokens": 20, "total_tokens": 60, "estimated_cost_usd": 0.00005},
        )

    res = await run_screening_graph(
        _make_cv(),
        _make_job(),
        llm_evaluator=fake_llm,
        evidence_repairer=fake_repair,
    )

    assert repair_calls == 1
    assert len(res.score_breakdown["verified_evidence_quotes"]) == 1
    assert len(res.score_breakdown["unverified_evidence_quotes"]) == 0
    assert res.token_usage["total_tokens"] == 210
    nodes = [step["node"] for step in res.score_breakdown["agent_trace"]]
    assert nodes == [
        "hard_knockout_gate",
        "retrieve_jd_benchmark",
        "semantic_score",
        "verify_evidence",
        "self_repair_evidence",
        "verify_evidence",
        "compute_weighted_verdict",
    ]


@pytest.mark.asyncio
async def test_screening_graph_prunes_unverified_quotes_and_penalizes_confidence():
    valid_quote = "Built high-throughput REST APIs using Python, FastAPI, PostgreSQL and Docker."
    bad_quote = "Invented 10 years of Rust kernel development not in CV"

    async def fake_llm(*_args, **_kwargs):
        return (
            CandidateEvaluationLLM(
                skill_score=90.0,
                experience_score=88.0,
                education_score=80.0,
                domain_score=85.0,
                matched_mandatory_skills=["Python", "FastAPI", "PostgreSQL"],
                missing_mandatory_skills=[],
                evidence_quotes=[valid_quote, bad_quote],
                ai_rationale="Tổng quan: Ứng viên phù hợp cao.",
            ),
            {"model": "gpt-4o-mini", "prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150, "estimated_cost_usd": 0.0001},
        )

    async def partial_repair(_cv, _verified, _unverified):
        # Sau 1 vòng self-repair vẫn còn 1 trích dẫn không khớp nguyên văn
        return (
            [valid_quote, bad_quote],
            {"model": "gpt-4o-mini", "prompt_tokens": 30, "completion_tokens": 15, "total_tokens": 45, "estimated_cost_usd": 0.00003},
        )

    res = await run_screening_graph(
        _make_cv(),
        _make_job(),
        llm_evaluator=fake_llm,
        evidence_repairer=partial_repair,
    )

    # Hallucinated quote bị prune sạch khỏi payload trả ra DB/Frontend
    assert res.score_breakdown["evidence_quotes"] == [valid_quote]
    assert res.score_breakdown["verified_evidence_quotes"] == [valid_quote]
    assert res.score_breakdown["unverified_evidence_quotes"] == []
    assert res.score_breakdown["pruned_evidence_count"] == 1
    assert bad_quote not in res.ai_rationale

    # Confidence bị trừ tương xứng (baseline 0.92 - 0.12 no work_timeline = 0.80 -> trừ thêm 0.12 = 0.68)
    assert res.confidence_score <= 0.70
    assert any("loại bỏ 1/2 trích dẫn" in w for w in res.score_breakdown["xai_warnings"])


@pytest.mark.asyncio
async def test_screening_graph_caps_critical_pillars_when_all_quotes_pruned():
    from src.agents.screening_graph import CRITICAL_PILLAR_UNGROUNDED_CAP

    async def fake_llm(*_args, **_kwargs):
        return (
            CandidateEvaluationLLM(
                skill_score=95.0,
                experience_score=92.0,
                education_score=80.0,
                domain_score=85.0,
                matched_mandatory_skills=["Python", "FastAPI", "PostgreSQL"],
                missing_mandatory_skills=[],
                evidence_quotes=["Totally hallucinated quote 1", "Totally hallucinated quote 2"],
                ai_rationale="Tổng quan: Phù hợp.",
            ),
            {"model": "gpt-4o-mini", "prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150, "estimated_cost_usd": 0.0001},
        )

    async def failing_repair(_cv, _verified, _unverified):
        return (
            ["Still hallucinated after repair"],
            {"model": "gpt-4o-mini", "prompt_tokens": 30, "completion_tokens": 15, "total_tokens": 45, "estimated_cost_usd": 0.00003},
        )

    res = await run_screening_graph(
        _make_cv(),
        _make_job(),
        llm_evaluator=fake_llm,
        evidence_repairer=failing_repair,
    )

    assert res.score_breakdown["evidence_quotes"] == []
    assert res.score_breakdown["pruned_evidence_count"] == 1
    assert res.skill_score == CRITICAL_PILLAR_UNGROUNDED_CAP
    assert res.experience_score == CRITICAL_PILLAR_UNGROUNDED_CAP
    # Overall score phải được tính lại theo điểm đã cap: 0.4*75 + 0.3*75 + 0.15*80 + 0.15*85 = 77.25
    assert res.overall_score == pytest.approx(77.25)
    assert len(res.score_breakdown["xai_warnings"]) >= 3


def test_route_after_verify_skips_repair_when_at_least_three_verified_quotes():
    from src.agents.screening_graph import route_after_verify

    state_enough = {
        "verified_quotes": ["q1", "q2", "q3"],
        "unverified_quotes": ["slightly-off-quote"],
        "repair_attempts": 0,
        "max_repairs": 1,
        "evaluation_engine": "hybrid_llm",
    }
    assert route_after_verify(state_enough) == "compute_weighted_verdict"

    state_insufficient = {
        "verified_quotes": ["q1", "q2"],
        "unverified_quotes": ["bad-quote"],
        "repair_attempts": 0,
        "max_repairs": 1,
        "evaluation_engine": "hybrid_llm",
    }
    assert route_after_verify(state_insufficient) == "self_repair_evidence"
