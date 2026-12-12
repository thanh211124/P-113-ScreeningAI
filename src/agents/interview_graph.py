"""LangGraph Interview Planner Agent — điều phối sinh kế hoạch phỏng vấn Vòng 2 + Self-Repair Grounding.

Kiến trúc StateGraph (4 nodes, 1 conditional edge thật):
  1. `generate_initial_plan`: gọi LLM sinh `PlanContent` JSON theo schema.
  2. `snap_and_check_grounding`: chuẩn hóa trích dẫn nguyên văn (`_snap_citations_to_source`) và kiểm tra grounding.
     -> Có lỗi & `repair_attempts < max_repairs`: rẽ sang `self_repair_plan` -> quay lại `snap_and_check_grounding`.
     -> Sạch hoặc hết lượt: rẽ sang `finalize_plan` (`validate_grounding`) -> END.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from src.schemas.interview import PlanContent
from src.services.interview_context import find_grounding_issues, validate_grounding
from src.services.interview_errors import InterviewError

logger = logging.getLogger(__name__)

InitialPlanFn = Callable[[dict[str, Any]], Awaitable[tuple[PlanContent, str]]]
RepairPlanFn = Callable[[dict[str, Any], str, list[str]], Awaitable[tuple[PlanContent, str]]]


class InterviewGraphState(TypedDict, total=False):
    context: dict[str, Any]
    content: PlanContent
    raw_reply: str
    issues: list[str]
    repair_attempts: int
    max_repairs: int
    agent_trace: list[dict[str, Any]]


def _trace_step(
    trace: list[dict[str, Any]],
    *,
    node: str,
    status: str,
    detail: str,
    started_at: float,
) -> list[dict[str, Any]]:
    return [
        *trace,
        {
            "node": node,
            "status": status,
            "detail": detail,
            "duration_ms": round((time.perf_counter() - started_at) * 1000.0, 2),
        },
    ]


def route_after_grounding(state: InterviewGraphState) -> str:
    issues = state.get("issues") or []
    attempts = int(state.get("repair_attempts", 0))
    max_repairs = int(state.get("max_repairs", 1))
    if issues and attempts < max_repairs:
        return "self_repair_plan"
    return "finalize_plan"


def build_interview_graph(
    *,
    initial_plan_fn: InitialPlanFn,
    repair_plan_fn: RepairPlanFn,
):
    """Compile LangGraph StateGraph cho quy trình lập kế hoạch phỏng vấn Vòng 2."""
    from src.services.interview_planner import (
        HARD_MAX_GENERATED_QUESTION_WORDS,
        _question_length_issues,
        _snap_citations_to_source,
    )

    async def generate_initial_plan_node(state: InterviewGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        content, raw_reply = await initial_plan_fn(state["context"])
        return {
            "content": content,
            "raw_reply": raw_reply,
            "agent_trace": _trace_step(
                state.get("agent_trace", []),
                node="generate_initial_plan",
                status="completed",
                detail=f"Sinh {len(content.questions)} câu hỏi phỏng vấn Vòng 2",
                started_at=t0,
            ),
        }

    async def snap_and_check_grounding_node(state: InterviewGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        content = state["content"]
        _snap_citations_to_source(content, state["context"])
        issues = find_grounding_issues(content, state["context"]) + _question_length_issues(content)
        return {
            "content": content,
            "issues": issues,
            "agent_trace": _trace_step(
                state.get("agent_trace", []),
                node="snap_and_check_grounding",
                status="clean" if not issues else "needs_repair",
                detail="Đạt kiểm tra nội dung" if not issues else f"Phát hiện {len(issues)} lỗi nội dung",
                started_at=t0,
            ),
        }

    async def self_repair_plan_node(state: InterviewGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        issues = list(state.get("issues") or [])
        attempts = int(state.get("repair_attempts", 0)) + 1
        logger.info("Interview graph self-repair attempt %d (%d issues): %s", attempts, len(issues), " | ".join(issues))
        repaired_content, raw_reply = await repair_plan_fn(state["context"], state.get("raw_reply", "{}"), issues)
        return {
            "content": repaired_content,
            "raw_reply": raw_reply,
            "repair_attempts": attempts,
            "agent_trace": _trace_step(
                state.get("agent_trace", []),
                node="self_repair_plan",
                status="repaired",
                detail=f"Tự sửa {len(issues)} lỗi nội dung (lượt {attempts})",
                started_at=t0,
            ),
        }

    async def finalize_plan_node(state: InterviewGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        content = state["content"]
        remaining = state.get("issues") or []
        if remaining:
            logger.warning("Interview plan still invalid after self-repair: %s", " | ".join(remaining))
        if _question_length_issues(content, max_words=HARD_MAX_GENERATED_QUESTION_WORDS):
            raise InterviewError(422, "INTERVIEW_PLAN_INVALID", "Câu hỏi được sinh quá dài; vui lòng tạo lại.")
        validate_grounding(content, state["context"])
        return {
            "content": content,
            "agent_trace": _trace_step(
                state.get("agent_trace", []),
                node="finalize_plan",
                status="validated",
                detail="Hoàn tất kiểm duyệt grounding & xuất PlanContent",
                started_at=t0,
            ),
        }

    graph = StateGraph(InterviewGraphState)
    graph.add_node("generate_initial_plan", generate_initial_plan_node)
    graph.add_node("snap_and_check_grounding", snap_and_check_grounding_node)
    graph.add_node("self_repair_plan", self_repair_plan_node)
    graph.add_node("finalize_plan", finalize_plan_node)

    graph.set_entry_point("generate_initial_plan")
    graph.add_edge("generate_initial_plan", "snap_and_check_grounding")
    graph.add_conditional_edges(
        "snap_and_check_grounding",
        route_after_grounding,
        ["self_repair_plan", "finalize_plan"],
    )
    graph.add_edge("self_repair_plan", "snap_and_check_grounding")
    graph.add_edge("finalize_plan", END)

    return graph.compile()


async def run_interview_graph(
    context: dict[str, Any],
    *,
    initial_plan_fn: InitialPlanFn,
    repair_plan_fn: RepairPlanFn,
    max_repairs: int = 1,
) -> tuple[PlanContent, list[dict[str, Any]]]:
    """Thực thi LangGraph Interview Planner và trả về `(PlanContent, agent_trace)`."""
    compiled = build_interview_graph(
        initial_plan_fn=initial_plan_fn,
        repair_plan_fn=repair_plan_fn,
    )
    final_state = await compiled.ainvoke(
        {
            "context": context,
            "repair_attempts": 0,
            "max_repairs": max_repairs,
            "agent_trace": [],
        }
    )
    return final_state["content"], list(final_state.get("agent_trace") or [])
