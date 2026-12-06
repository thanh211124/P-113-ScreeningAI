"""Unit tests cho LangGraph Interview Planner Agent (`src/agents/interview_graph.py`)."""

from __future__ import annotations

import pytest

from src.agents.interview_graph import run_interview_graph
from src.schemas.interview import AgendaBlock, EvaluationRubric, InterviewQuestionIn, PlanContent


def _sample_context() -> dict:
    return {
        "cv": "Built payment APIs with Python, FastAPI and PostgreSQL handling 5000 RPS.",
        "jd": "Require strong Python, FastAPI and PostgreSQL optimization skills.",
    }


def _make_plan(first_citation: str, source: str = "cv") -> PlanContent:
    rubric = EvaluationRubric(
        poor="Trả lời mơ hồ, thiếu ví dụ thực tế.",
        acceptable="Giải thích đúng nguyên lý và nêu được tình huống xử lý.",
        excellent="Phân tích sâu trade-off, số liệu thực tế và cách đo lường hiệu năng.",
    )
    valid_cv = "Built payment APIs with Python, FastAPI and PostgreSQL handling 5000 RPS."
    valid_jd = "Require strong Python, FastAPI and PostgreSQL optimization skills."
    return PlanContent(
        duration_minutes=45,
        agenda=[
            AgendaBlock(title="Kỹ thuật cốt lõi", duration_minutes=30),
            AgendaBlock(title="Hỏi đáp & Văn hóa", duration_minutes=15),
        ],
        notes="Tập trung kiểm chứng kiến trúc và tối ưu PostgreSQL.",
        questions=[
            InterviewQuestionIn(
                category="technical_depth",
                question_text="Bạn đã tối ưu truy vấn PostgreSQL như thế nào ở mức 5000 RPS?",
                rationale="Kiểm chứng chiều sâu tối ưu cơ sở dữ liệu.",
                target_skill_or_gap="PostgreSQL",
                context_citation=first_citation,
                citation_source=source,
                evaluation_rubric=rubric,
                order_index=0,
            ),
            InterviewQuestionIn(
                category="project_probe",
                question_text="Kiến trúc FastAPI trong hệ thống thanh toán xử lý concurrency ra sao?",
                rationale="Đánh giá tư duy thiết kế bất đồng bộ.",
                target_skill_or_gap="FastAPI",
                context_citation=valid_cv,
                citation_source="cv",
                evaluation_rubric=rubric,
                order_index=1,
            ),
            InterviewQuestionIn(
                category="missing_skill",
                question_text="Bạn tiếp cận tối ưu độ trễ API Python khi tải tăng đột biến như thế nào?",
                rationale="Đối chiếu yêu cầu hiệu năng của JD.",
                target_skill_or_gap="Python",
                context_citation=valid_jd,
                citation_source="jd",
                evaluation_rubric=rubric,
                order_index=2,
            ),
            InterviewQuestionIn(
                category="document_clarification",
                question_text="Vai trò cụ thể của bạn trong việc triển khai hệ thống thanh toán là gì?",
                rationale="Xác nhận mức độ sở hữu cá nhân trong dự án.",
                target_skill_or_gap="Ownership",
                context_citation=valid_cv,
                citation_source="cv",
                evaluation_rubric=rubric,
                order_index=3,
            ),
            InterviewQuestionIn(
                category="compensation_expectation",
                question_text="Kỳ vọng về lộ trình phát triển và đãi ngộ của bạn cho vị trí này là gì?",
                rationale="Đánh giá mức độ phù hợp kỳ vọng.",
                target_skill_or_gap="Compensation",
                context_citation=None,
                citation_source="none",
                evaluation_rubric=rubric,
                order_index=4,
            ),
        ],
    )


@pytest.mark.asyncio
async def test_interview_graph_skips_repair_when_grounding_is_clean():
    repair_calls = 0

    async def initial_fn(_ctx):
        plan = _make_plan("Built payment APIs with Python, FastAPI and PostgreSQL handling 5000 RPS.")
        return plan, plan.model_dump_json()

    async def repair_fn(_ctx, _prev, _issues):
        nonlocal repair_calls
        repair_calls += 1
        raise AssertionError("Repair should not run when grounding is clean")

    content, trace = await run_interview_graph(
        _sample_context(),
        initial_plan_fn=initial_fn,
        repair_plan_fn=repair_fn,
    )
    assert repair_calls == 0
    assert len(content.questions) == 5
    assert [step["node"] for step in trace] == [
        "generate_initial_plan",
        "snap_and_check_grounding",
        "finalize_plan",
    ]


@pytest.mark.asyncio
async def test_interview_graph_runs_single_self_repair_on_bad_citation():
    repair_calls = 0

    async def initial_fn(_ctx):
        plan = _make_plan("Completely fabricated citation not in CV or JD")
        return plan, plan.model_dump_json()

    async def repair_fn(_ctx, _prev, issues):
        nonlocal repair_calls
        repair_calls += 1
        assert len(issues) >= 1
        repaired = _make_plan("Built payment APIs with Python, FastAPI and PostgreSQL handling 5000 RPS.")
        return repaired, repaired.model_dump_json()

    content, trace = await run_interview_graph(
        _sample_context(),
        initial_plan_fn=initial_fn,
        repair_plan_fn=repair_fn,
    )
    assert repair_calls == 1
    assert content.questions[0].context_citation == "Built payment APIs with Python, FastAPI and PostgreSQL handling 5000 RPS."
    assert [step["node"] for step in trace] == [
        "generate_initial_plan",
        "snap_and_check_grounding",
        "self_repair_plan",
        "snap_and_check_grounding",
        "finalize_plan",
    ]
