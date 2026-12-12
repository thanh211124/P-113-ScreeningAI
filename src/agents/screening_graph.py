"""LangGraph Screening Agent — điều phối luồng sàng lọc CV Hybrid + RAG + Evidence Self-Repair.

Kiến trúc StateGraph (6 nodes, 2 conditional edges thật, 100% có đường tới END):
  1. `hard_knockout_gate` (Python deterministic): lọc năm KN, trần lương, thiếu sạch mandatory skills.
     -> FAIL: rẽ sang `short_circuit_reject` (0 token LLM) -> END.
     -> PASS: rẽ sang `retrieve_jd_benchmark`.
  2. `retrieve_jd_benchmark` (RAG trên thư viện JD chuẩn — pgvector / lexical fallback).
  3. `semantic_score` (AsyncOpenAI Structured Output kèm RAG rubric; fallback deterministic nếu API lỗi).
  4. `verify_evidence` (Python grounding check: đối chiếu từng `evidence_quotes` với `anonymized_text`).
     -> Nếu có trích dẫn `unverified` và `repair_attempts < max_repairs` (chỉ khi dùng LLM thật):
        rẽ sang `self_repair_evidence` -> quay lại `verify_evidence`.
     -> Ngược lại: rẽ sang `compute_weighted_verdict`.
  5. `compute_weighted_verdict` (100% Python arithmetic — No LLM arithmetic): tính `overall_score`,
     `verdict`, `confidence_score`, gắn `rag_references` & `agent_trace` vào `score_breakdown` -> END.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Awaitable, Callable
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.guardrails import guardrails
from src.config import get_settings
from src.models.campaign import ScoringMode
from src.models.campaign_schemas import criteria_list
from src.models.job import JobDescription
from src.models.screening import AIVerdict, ScreeningStage
from src.services.cv_parser import ParsedCV
from src.services.jd_rag_service import (
    StandardJDMatch,
    build_structured_rag_query,
    format_rag_context_for_screening,
    infer_level,
    infer_role_family,
    retrieve_standard_jds,
    serialize_rag_references,
)
from src.services.scoring_modes import get_profile

logger = logging.getLogger(__name__)

CRITICAL_PILLAR_UNGROUNDED_CAP = 75.0
_EXPERIENCE_EVIDENCE_RE = re.compile(
    r"(kinh\s*nghiệm|\d+\s*(?:năm|tháng|years?|months?)|20\d{2}|built|developed|engineered|designed|"
    r"implemented|led|managed|project|dự\s*án|xây\s*dựng|phát\s*triển|triển\s*khai|vận\s*hành|engineer|developer)",
    re.I,
)

EvidenceRepairFn = Callable[
    [ParsedCV, list[str], list[str]],
    Awaitable[tuple[list[str], dict[str, Any]]],
]
RAGRetrieverFn = Callable[[str, str | None, str | None], Awaitable[list[StandardJDMatch]]]


class ScreeningGraphState(TypedDict, total=False):
    # Inputs
    cv_data: ParsedCV
    target: JobDescription
    mode: ScoringMode
    weights: dict[str, float]
    experience_is_hard_filter: bool
    mandatory_skills: list[str]
    preferred_skills: list[str]
    det_skill: float
    det_matched_m: list[str]
    det_missing_m: list[str]
    det_matched_p: list[str]
    preloaded_rag_matches: list[StandardJDMatch] | None
    max_repairs: int
    batch_context: str | None
    batch_context_mode: str

    # Stage 1 outputs
    knockout_passed: bool
    knockout_reasons: list[str]
    salary_exceeded: bool
    # Guardrail: loại câu giống chỉ dẫn cho AI tìm thấy trong CV (rỗng = sạch)
    injection_signals: list[str]

    # RAG outputs
    rag_matches: list[StandardJDMatch]
    rag_context: str
    rag_references: list[dict[str, Any]]

    # Stage 2 outputs
    llm_out: Any
    evaluation_engine: str
    token_usage: dict[str, Any]
    verified_quotes: list[str]
    unverified_quotes: list[str]
    repair_attempts: int

    # Observability & Final result
    agent_trace: list[dict[str, Any]]
    result: Any


def _trace_step(
    trace: list[dict[str, Any]],
    *,
    node: str,
    status: str,
    detail: str,
    started_at: float,
) -> list[dict[str, Any]]:
    duration_ms = round((time.perf_counter() - started_at) * 1000.0, 2)
    return [
        *trace,
        {
            "node": node,
            "status": status,
            "detail": detail,
            "duration_ms": duration_ms,
        },
    ]


def _merge_token_usage(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    if not extra:
        return dict(base)
    out = dict(base)
    out["prompt_tokens"] = int(out.get("prompt_tokens", 0)) + int(extra.get("prompt_tokens", 0))
    out["completion_tokens"] = int(out.get("completion_tokens", 0)) + int(extra.get("completion_tokens", 0))
    out["total_tokens"] = int(out.get("total_tokens", 0)) + int(extra.get("total_tokens", 0))
    out["estimated_cost_usd"] = round(
        float(out.get("estimated_cost_usd", 0.0)) + float(extra.get("estimated_cost_usd", 0.0)),
        6,
    )
    if extra.get("model") and not out.get("model"):
        out["model"] = extra["model"]
    return out


def route_after_gate(state: ScreeningGraphState) -> str:
    return "retrieve_jd_benchmark" if state.get("knockout_passed", False) else "short_circuit_reject"


def route_after_verify(state: ScreeningGraphState) -> str:
    verified = state.get("verified_quotes") or []
    unverified = state.get("unverified_quotes") or []
    attempts = int(state.get("repair_attempts", 0))
    max_repairs = int(state.get("max_repairs", 1))
    engine = str(state.get("evaluation_engine") or "")
    # Đã có >= 3 trích dẫn nguyên văn hợp lệ cho XAI highlight -> bỏ qua lượt repair LLM dư thừa
    if len(verified) >= 3:
        return "compute_weighted_verdict"
    if unverified and attempts < max_repairs and engine == "hybrid_llm":
        return "self_repair_evidence"
    return "compute_weighted_verdict"


_DEFAULT_SCREENING_GRAPH: Any | None = None


def build_screening_graph(
    *,
    db: AsyncSession | None = None,
    llm_evaluator: Any = None,
    evidence_repairer: EvidenceRepairFn | None = None,
    rag_retriever: RAGRetrieverFn | None = None,
):
    """Compile LangGraph StateGraph cho quy trình sàng lọc CV Hybrid + RAG."""
    global _DEFAULT_SCREENING_GRAPH
    is_default = db is None and llm_evaluator is None and evidence_repairer is None and rag_retriever is None
    if is_default and _DEFAULT_SCREENING_GRAPH is not None:
        return _DEFAULT_SCREENING_GRAPH
    from src.services.screening_service import (
        POTENTIAL_MATCH_THRESHOLD,
        STRONG_MATCH_THRESHOLD,
        EvaluationResult,
        _deterministic_stage2_fallback,
        _evaluate_with_openai,
        _repair_evidence_with_openai,
        _score_education_deterministic,
        _score_experience_deterministic,
        run_hard_knockout_gates,
        verify_evidence_quotes,
    )

    zero_tokens = {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "estimated_cost_usd": 0.0,
    }

    async def hard_knockout_gate_node(state: ScreeningGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        knockout_passed, knockout_reasons, salary_exceeded = run_hard_knockout_gates(
            state["cv_data"],
            state["target"],
            mode=state["mode"],
            experience_is_hard_filter=state["experience_is_hard_filter"],
            mandatory_skills=state["mandatory_skills"],
            matched_mandatory=state["det_matched_m"],
        )
        detail = (
            "Đạt toàn bộ luật loại cứng Vòng 1"
            if knockout_passed
            else f"Loại tại Hard Gate: {'; '.join(knockout_reasons)}"
        )
        injection_signals = guardrails.scan_document(state["cv_data"].anonymized_text)
        return {
            "knockout_passed": knockout_passed,
            "knockout_reasons": knockout_reasons,
            "salary_exceeded": salary_exceeded,
            "injection_signals": injection_signals,
            "agent_trace": _trace_step(
                state.get("agent_trace", []),
                node="hard_knockout_gate",
                status="passed" if knockout_passed else "rejected",
                detail=detail,
                started_at=t0,
            ),
        }

    async def short_circuit_reject_node(state: ScreeningGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        cv_data = state["cv_data"]
        knockout_reasons = state.get("knockout_reasons", [])
        trace = _trace_step(
            state.get("agent_trace", []),
            node="short_circuit_reject",
            status="short_circuited",
            detail="Ngắt sớm không gọi LLM để tiết kiệm 100% token & tránh ảo giác",
            started_at=t0,
        )
        rationale = (
            f"[{cv_data.masked_code}] BỊ LOẠI TẠI VÒNG 1 (Hard Knockout Gate — không gọi LLM): "
            + "; ".join(knockout_reasons)
            + "."
        )
        batch_context = (state.get("batch_context") or "").strip() or None
        batch_context_mode = state.get("batch_context_mode") or "prefer"
        sc_score_breakdown: dict[str, Any] = {
            "evaluation_engine": "stage1_short_circuit",
            "orchestrator": "langgraph_screening_agent_v1",
            "skill_score": 0.0,
            "experience_score": 0.0,
            "education_score": 0.0,
            "domain_score": 0.0,
            "overall_score": 0.0,
            "deterministic_score": 0.0,
            "semantic_score": 0.0,
            "scoring_mode": state["mode"].value,
            "weights_used": state["weights"],
            "matched_mandatory_skills": state["det_matched_m"],
            "missing_mandatory_skills": state["det_missing_m"],
            "matched_preferred_skills": state["det_matched_p"],
            "evidence_quotes": [],
            "rag_references": [],
            "agent_trace": trace,
        }
        sc_flags: dict[str, Any] = {
            "knockout_passed": False,
            "knockout_reasons": knockout_reasons,
            "date_overlap_detected": cv_data.date_overlap_detected,
            "date_overlap_months": cv_data.date_overlap_months,
            "employment_gap_detected": cv_data.employment_gap_detected,
            "max_employment_gap_years": cv_data.max_employment_gap_years,
            "salary_expectation_exceeded": bool(state.get("salary_exceeded", False)),
            "missing_mandatory_skills": state["det_missing_m"],
            "anomalies": list(cv_data.anomalies),
            "prompt_injection_suspected": bool(state.get("injection_signals")),
            "injection_signals": list(state.get("injection_signals") or []),
        }
        if batch_context:
            sc_score_breakdown["batch_context"] = batch_context
            sc_score_breakdown["batch_context_mode"] = batch_context_mode
            sc_score_breakdown["batch_context_status"] = "skipped"
            sc_score_breakdown["batch_context_match"] = None
            sc_score_breakdown["batch_context_note"] = (
                "Bỏ qua kiểm tra điều kiện batch do hồ sơ đã không đạt Vòng 1 (Hard Knockout Gate)."
            )
            sc_flags["batch_context_applied"] = True
            sc_flags["batch_context_mode"] = batch_context_mode
            sc_flags["batch_context_status"] = "skipped"
            sc_flags["batch_context_passed"] = True

        result = EvaluationResult(
            knockout_passed=False,
            knockout_reasons=knockout_reasons,
            skill_score=0.0,
            experience_score=0.0,
            education_score=0.0,
            domain_score=0.0,
            overall_score=0.0,
            deterministic_score=0.0,
            semantic_score=0.0,
            verdict=AIVerdict.NOT_FIT,
            stage=ScreeningStage.REJECTED,
            is_rejected=True,
            confidence_score=1.0,
            ai_rationale=rationale,
            score_breakdown=sc_score_breakdown,
            flags=sc_flags,
            token_usage=dict(zero_tokens),
        )
        return {"agent_trace": trace, "result": result}

    async def retrieve_jd_benchmark_node(state: ScreeningGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        preloaded = state.get("preloaded_rag_matches")
        matches: list[StandardJDMatch]
        if preloaded is not None:
            matches = list(preloaded)
        else:
            target = state["target"]
            criteria = target.parsed_criteria or {}
            domain_hint = str(criteria.get("domain") or target.department or "") or None
            role_family = infer_role_family(
                target.title,
                mandatory_skills=state["mandatory_skills"],
                domain=domain_hint,
                scoring_mode=state["mode"].value,
            )
            level_hint = infer_level(
                target.title,
                scoring_mode=state["mode"].value,
                experience_years_min=float(target.experience_years_min or 0.0) or None,
                explicit_level=str(criteria.get("level") or "") or None,
            )
            query_text = build_structured_rag_query(
                target.title,
                role_family=role_family,
                level=level_hint,
                mandatory_skills=state["mandatory_skills"],
                domain=domain_hint,
            )
            try:
                if rag_retriever is not None:
                    matches = await rag_retriever(query_text, level_hint, domain_hint)
                else:
                    matches = await retrieve_standard_jds(
                        query_text,
                        db=db,
                        role_family=role_family,
                        level=level_hint,
                        domain=domain_hint,
                        use_embeddings=db is not None,
                    )
            except Exception as exc:  # noqa: BLE001 — RAG không bao giờ làm hỏng luồng chấm điểm
                logger.warning("RAG retrieval failed (%s), continuing without benchmark.", type(exc).__name__)
                matches = []

        rag_context = format_rag_context_for_screening(matches)
        rag_refs = serialize_rag_references(matches)
        mode_used = matches[0].retrieval_mode if matches else "none"
        detail = (
            f"Truy xuất {len(matches)} JD chuẩn ({mode_used}): {', '.join(m.title for m in matches[:2])}"
            if matches
            else "Không có JD chuẩn phù hợp (chấm trực tiếp theo JD chiến dịch)"
        )
        return {
            "rag_matches": matches,
            "rag_context": rag_context,
            "rag_references": rag_refs,
            "agent_trace": _trace_step(
                state.get("agent_trace", []),
                node="retrieve_jd_benchmark",
                status="retrieved" if matches else "skipped",
                detail=detail,
                started_at=t0,
            ),
        }

    async def semantic_score_node(state: ScreeningGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        cv_data = state["cv_data"]
        target = state["target"]
        mode = state["mode"]
        mandatory_skills = state["mandatory_skills"]
        preferred_skills = state["preferred_skills"]
        rag_context = state.get("rag_context") or None

        evaluation_engine = "hybrid_llm"
        token_usage = dict(zero_tokens)
        try:
            if llm_evaluator is not None:
                llm_out, token_usage = await llm_evaluator(
                    cv_data, target, mode, mandatory_skills, preferred_skills
                )
            else:
                llm_out, token_usage = await _evaluate_with_openai(
                    cv_data,
                    target,
                    mode,
                    mandatory_skills,
                    preferred_skills,
                    rag_context=rag_context,
                    batch_context=state.get("batch_context"),
                    batch_context_mode=state.get("batch_context_mode") or "prefer",
                )
            detail = (
                f"LLM chấm 4 chiều (Skill={llm_out.skill_score:.1f}, Exp={llm_out.experience_score:.1f}, "
                f"Edu={llm_out.education_score:.1f}, Domain={llm_out.domain_score:.1f})"
            )
            status_label = "completed"
        except Exception as exc:  # noqa: BLE001 — fallback an toàn nếu chưa có key hoặc API timeout
            logger.warning(
                "Stage 2 LLM evaluation unavailable for %s (%s). Falling back to deterministic scorer.",
                cv_data.masked_code,
                exc,
            )
            llm_out = _deterministic_stage2_fallback(cv_data, target, mode, mandatory_skills, preferred_skills)
            evaluation_engine = "deterministic_fallback"
            token_usage = dict(zero_tokens)
            detail = f"Fallback deterministic scorer ({type(exc).__name__})"
            status_label = "fallback"

        return {
            "llm_out": llm_out,
            "evaluation_engine": evaluation_engine,
            "token_usage": token_usage,
            "agent_trace": _trace_step(
                state.get("agent_trace", []),
                node="semantic_score",
                status=status_label,
                detail=detail,
                started_at=t0,
            ),
        }

    async def verify_evidence_node(state: ScreeningGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        llm_out = state["llm_out"]
        verified, unverified = verify_evidence_quotes(
            list(llm_out.evidence_quotes),
            state["cv_data"].anonymized_text,
        )
        detail = f"Khớp nguyên văn {len(verified)}/{len(verified) + len(unverified)} trích dẫn CV"
        return {
            "verified_quotes": verified,
            "unverified_quotes": unverified,
            "agent_trace": _trace_step(
                state.get("agent_trace", []),
                node="verify_evidence",
                status="verified" if not unverified else "needs_repair",
                detail=detail,
                started_at=t0,
            ),
        }

    async def self_repair_evidence_node(state: ScreeningGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        llm_out = state["llm_out"]
        attempts = int(state.get("repair_attempts", 0)) + 1
        unverified = list(state.get("unverified_quotes") or [])
        verified = list(state.get("verified_quotes") or [])
        token_usage = dict(state.get("token_usage") or zero_tokens)

        repair_fn = evidence_repairer or _repair_evidence_with_openai
        try:
            repaired_quotes, extra_tokens = await repair_fn(state["cv_data"], verified, unverified)
            if repaired_quotes:
                llm_out = llm_out.model_copy(update={"evidence_quotes": repaired_quotes})
            token_usage = _merge_token_usage(token_usage, extra_tokens)
            status_label = "repaired"
            detail = f"Tự sửa {len(unverified)} trích dẫn chưa nguyên văn (lượt {attempts})"
        except Exception as exc:  # noqa: BLE001 — không làm lỗi cả hồ sơ nếu lượt self-repair gặp lỗi mạng
            logger.debug("Evidence self-repair skipped (%s).", type(exc).__name__)
            status_label = "skipped"
            detail = f"Bỏ qua self-repair ({type(exc).__name__})"

        return {
            "llm_out": llm_out,
            "repair_attempts": attempts,
            "token_usage": token_usage,
            "agent_trace": _trace_step(
                state.get("agent_trace", []),
                node="self_repair_evidence",
                status=status_label,
                detail=detail,
                started_at=t0,
            ),
        }

    async def compute_weighted_verdict_node(state: ScreeningGraphState) -> dict[str, Any]:
        t0 = time.perf_counter()
        cv_data = state["cv_data"]
        target = state["target"]
        mode = state["mode"]
        weights = state["weights"]
        llm_out = state["llm_out"]
        evaluation_engine = state["evaluation_engine"]
        rag_references = list(state.get("rag_references") or [])

        # Re-verify toàn bộ trích dẫn nguyên văn lần cuối và PRUNE sạch trích dẫn không khớp
        raw_quotes = list(llm_out.evidence_quotes or [])
        verified_quotes, unverified_quotes = verify_evidence_quotes(raw_quotes, cv_data.anonymized_text)
        pruned_count = len(unverified_quotes)

        skill_score = round(float(llm_out.skill_score), 2)
        experience_score = round(float(llm_out.experience_score), 2)
        education_score = round(float(llm_out.education_score), 2)
        domain_score = round(float(llm_out.domain_score), 2)

        xai_warnings: list[str] = []
        confidence_penalty = 0.0
        injection_signals = list(state.get("injection_signals") or [])
        if injection_signals:
            xai_warnings.append(
                "CV chứa câu giống chỉ dẫn cho AI (" + ", ".join(injection_signals) + ") — AI đã được dặn bỏ qua; "
                "đề nghị recruiter kiểm tra trước khi shortlist."
            )

        if pruned_count > 0:
            total_raw = max(1, len(verified_quotes) + pruned_count)
            unverified_ratio = pruned_count / total_raw
            # Giảm confidence tương xứng từ -10% đến -15% khi còn trích dẫn không khớp nguyên văn
            confidence_penalty = round(0.10 + 0.05 * unverified_ratio, 2)
            xai_warnings.append(
                f"Đã loại bỏ {pruned_count}/{total_raw} trích dẫn không khớp nguyên văn với CV sau khi tự sửa "
                f"(giảm độ tin cậy -{int(round(confidence_penalty * 100))}%)."
            )

            # Kiểm tra các trụ cột trọng yếu (Kỹ năng & Kinh nghiệm) nếu mất sạch dẫn chứng xác thực -> giới hạn trần điểm
            matched_skills_lower = [
                s.strip().casefold()
                for s in (*llm_out.matched_mandatory_skills, *state["det_matched_p"])
                if s and s.strip()
            ]
            has_skill_evidence = any(
                any(skill in q.casefold() for skill in matched_skills_lower) for q in verified_quotes
            ) if matched_skills_lower else bool(verified_quotes)
            has_exp_evidence = any(_EXPERIENCE_EVIDENCE_RE.search(q) for q in verified_quotes)

            if not has_skill_evidence and skill_score > CRITICAL_PILLAR_UNGROUNDED_CAP:
                xai_warnings.append(
                    f"Trụ cột Kỹ năng thiếu dẫn chứng nguyên văn xác thực sau khi lọc -> "
                    f"giới hạn trần điểm từ {skill_score:.1f} xuống {CRITICAL_PILLAR_UNGROUNDED_CAP:.1f}."
                )
                skill_score = CRITICAL_PILLAR_UNGROUNDED_CAP

            if mode != ScoringMode.OJT and not has_exp_evidence and experience_score > CRITICAL_PILLAR_UNGROUNDED_CAP:
                xai_warnings.append(
                    f"Trụ cột Kinh nghiệm thiếu dẫn chứng nguyên văn xác thực sau khi lọc -> "
                    f"giới hạn trần điểm từ {experience_score:.1f} xuống {CRITICAL_PILLAR_UNGROUNDED_CAP:.1f}."
                )
                experience_score = CRITICAL_PILLAR_UNGROUNDED_CAP

        overall_score = round(
            weights["skill_weight"] * skill_score
            + weights["experience_weight"] * experience_score
            + weights["education_weight"] * education_score
            + weights["domain_weight"] * domain_score,
            2,
        )

        det_exp = _score_experience_deterministic(cv_data.total_experience_years, target, mode)
        det_edu = _score_education_deterministic(cv_data.highest_education, target.education_level)
        det_w_sum = weights["skill_weight"] + weights["experience_weight"] + weights["education_weight"]
        deterministic_score = (
            round(
                (
                    weights["skill_weight"] * state["det_skill"]
                    + weights["experience_weight"] * det_exp
                    + weights["education_weight"] * det_edu
                )
                / det_w_sum,
                2,
            )
            if det_w_sum > 0
            else overall_score
        )
        semantic_score = overall_score

        if overall_score >= STRONG_MATCH_THRESHOLD:
            verdict = AIVerdict.STRONG_MATCH
            stage = ScreeningStage.SCREENED
            is_rejected = False
        elif overall_score >= POTENTIAL_MATCH_THRESHOLD:
            verdict = AIVerdict.POTENTIAL_MATCH
            stage = ScreeningStage.SCREENED
            is_rejected = False
        else:
            verdict = AIVerdict.NOT_FIT
            stage = ScreeningStage.REJECTED
            is_rejected = True

        confidence = 0.92 if evaluation_engine == "hybrid_llm" else 0.78
        if not cv_data.work_timeline and mode == ScoringMode.EXPERIENCED:
            confidence -= 0.12
        if cv_data.employment_gap_detected:
            confidence -= 0.05
        if cv_data.date_overlap_detected:
            confidence -= 0.08
        if confidence_penalty > 0:
            confidence -= confidence_penalty
        if injection_signals:
            confidence -= 0.10
        confidence_score = round(max(0.3, min(1.0, confidence)), 2)

        rationale = llm_out.ai_rationale.strip()
        if verified_quotes and "Dẫn chứng" not in rationale:
            quotes_str = " ; ".join(f'"{q}"' for q in verified_quotes[:3])
            rationale = f"{rationale}\nDẫn chứng từ CV: {quotes_str}"

        trace_detail = f"Python tính điểm tổng {overall_score:.1f}/100 -> {verdict.value}"
        if pruned_count > 0:
            trace_detail += f" (đã lọc {pruned_count} trích dẫn ảo, giảm confidence -{int(round(confidence_penalty * 100))}%)"

        trace = _trace_step(
            state.get("agent_trace", []),
            node="compute_weighted_verdict",
            status="completed_with_warnings" if xai_warnings else "completed",
            detail=trace_detail,
            started_at=t0,
        )

        batch_context = (state.get("batch_context") or "").strip() or None
        batch_context_mode = state.get("batch_context_mode") or "prefer"
        anomalies = list(cv_data.anomalies)
        batch_context_status: str | None = None
        batch_context_match: bool | None = None
        batch_context_note: str | None = None
        batch_context_passed = True

        if batch_context:
            if evaluation_engine != "hybrid_llm":
                batch_context_status = "unverified"
                batch_context_match = None
                batch_context_passed = True
                batch_context_note = (
                    "Không thể tự động kiểm tra điều kiện lọc của batch do LLM tạm gián đoạn — đề nghị HR xem thủ công."
                )
                anomalies.append(batch_context_note)
            elif getattr(llm_out, "batch_context_match", None) is True:
                batch_context_status = "matched"
                batch_context_match = True
                batch_context_passed = True
                batch_context_note = (
                    str(getattr(llm_out, "batch_context_note", "") or "").strip()
                    or "Hồ sơ đáp ứng điều kiện lọc bổ sung của đợt tải lên."
                )
            elif getattr(llm_out, "batch_context_match", None) is False:
                batch_context_status = "unmatched"
                batch_context_match = False
                batch_context_note = (
                    str(getattr(llm_out, "batch_context_note", "") or "").strip()
                    or "Hồ sơ chưa đáp ứng điều kiện lọc bổ sung của đợt tải lên."
                )
                if batch_context_mode == "strict":
                    batch_context_passed = False
                    anomalies.append(f"Chưa đạt điều kiện lọc bắt buộc của batch: {batch_context_note}")
            else:
                batch_context_status = "unverified"
                batch_context_match = None
                batch_context_passed = True
                batch_context_note = (
                    str(getattr(llm_out, "batch_context_note", "") or "").strip()
                    or "CV chưa nêu rõ thông tin để xác nhận điều kiện lọc của batch — đề nghị HR kiểm tra."
                )

        score_breakdown: dict[str, Any] = {
            "evaluation_engine": evaluation_engine,
            "orchestrator": "langgraph_screening_agent_v1",
            "skill_score": skill_score,
            "experience_score": experience_score,
            "education_score": education_score,
            "domain_score": domain_score,
            "overall_score": overall_score,
            "deterministic_score": deterministic_score,
            "semantic_score": semantic_score,
            "scoring_mode": mode.value,
            "weights_used": weights,
            "matched_mandatory_skills": list(llm_out.matched_mandatory_skills),
            "missing_mandatory_skills": list(llm_out.missing_mandatory_skills),
            "matched_preferred_skills": state["det_matched_p"],
            # Đã prune toàn bộ trích dẫn không khớp nguyên văn để không bao giờ lưu DB / hiện lên UI
            "evidence_quotes": verified_quotes,
            "verified_evidence_quotes": verified_quotes,
            "unverified_evidence_quotes": [],
            "pruned_evidence_count": pruned_count,
            "xai_warnings": xai_warnings,
            "rag_references": rag_references,
            "agent_trace": trace,
        }
        if batch_context:
            score_breakdown["batch_context"] = batch_context
            score_breakdown["batch_context_mode"] = batch_context_mode
            score_breakdown["batch_context_status"] = batch_context_status
            score_breakdown["batch_context_match"] = batch_context_match
            score_breakdown["batch_context_note"] = batch_context_note

        flags: dict[str, Any] = {
            "knockout_passed": True,
            "knockout_reasons": [],
            "date_overlap_detected": cv_data.date_overlap_detected,
            "date_overlap_months": cv_data.date_overlap_months,
            "employment_gap_detected": cv_data.employment_gap_detected,
            "max_employment_gap_years": cv_data.max_employment_gap_years,
            "salary_expectation_exceeded": False,
            "missing_mandatory_skills": list(llm_out.missing_mandatory_skills),
            "anomalies": anomalies,
            "prompt_injection_suspected": bool(injection_signals),
            "injection_signals": injection_signals,
        }
        if batch_context:
            flags["batch_context_applied"] = True
            flags["batch_context_mode"] = batch_context_mode
            flags["batch_context_status"] = batch_context_status
            flags["batch_context_passed"] = batch_context_passed

        result = EvaluationResult(
            knockout_passed=True,
            knockout_reasons=[],
            skill_score=skill_score,
            experience_score=experience_score,
            education_score=education_score,
            domain_score=domain_score,
            overall_score=overall_score,
            deterministic_score=deterministic_score,
            semantic_score=semantic_score,
            verdict=verdict,
            stage=stage,
            is_rejected=is_rejected,
            confidence_score=confidence_score,
            ai_rationale=rationale,
            score_breakdown=score_breakdown,
            flags=flags,
            token_usage=dict(state.get("token_usage") or zero_tokens),
        )
        return {"agent_trace": trace, "result": result}

    graph = StateGraph(ScreeningGraphState)
    graph.add_node("hard_knockout_gate", hard_knockout_gate_node)
    graph.add_node("short_circuit_reject", short_circuit_reject_node)
    graph.add_node("retrieve_jd_benchmark", retrieve_jd_benchmark_node)
    graph.add_node("semantic_score", semantic_score_node)
    graph.add_node("verify_evidence", verify_evidence_node)
    graph.add_node("self_repair_evidence", self_repair_evidence_node)
    graph.add_node("compute_weighted_verdict", compute_weighted_verdict_node)

    graph.set_entry_point("hard_knockout_gate")
    graph.add_conditional_edges(
        "hard_knockout_gate",
        route_after_gate,
        ["short_circuit_reject", "retrieve_jd_benchmark"],
    )
    graph.add_edge("short_circuit_reject", END)
    graph.add_edge("retrieve_jd_benchmark", "semantic_score")
    graph.add_edge("semantic_score", "verify_evidence")
    graph.add_conditional_edges(
        "verify_evidence",
        route_after_verify,
        ["self_repair_evidence", "compute_weighted_verdict"],
    )
    graph.add_edge("self_repair_evidence", "verify_evidence")
    graph.add_edge("compute_weighted_verdict", END)

    compiled = graph.compile()
    if is_default:
        _DEFAULT_SCREENING_GRAPH = compiled
    return compiled


async def run_screening_graph(
    cv_data: ParsedCV,
    target: JobDescription,
    *,
    db: AsyncSession | None = None,
    llm_evaluator: Any = None,
    evidence_repairer: EvidenceRepairFn | None = None,
    rag_retriever: RAGRetrieverFn | None = None,
    preloaded_rag_matches: list[StandardJDMatch] | None = None,
    batch_context: str | None = None,
    batch_context_mode: str = "prefer",
):
    """Entrypoint thực thi LangGraph Screening Agent và trả về `EvaluationResult`."""
    from src.services.screening_service import (
        _match_skills_deterministic,
        _resolve_scoring_mode,
        _resolve_weights,
    )

    criteria = target.parsed_criteria or {}
    mode = _resolve_scoring_mode(target)
    weights = _resolve_weights(target, mode)
    experience_is_hard_filter = bool(
        criteria.get("experience_is_hard_filter", get_profile(mode).experience_is_hard_filter)
    )
    mandatory_skills = criteria_list(criteria, "mandatory_skills")
    preferred_skills = criteria_list(criteria, "preferred_skills")
    det_skill, det_matched_m, det_missing_m, det_matched_p = _match_skills_deterministic(
        cv_data.skills, mandatory_skills, preferred_skills
    )

    # Nếu caller dùng custom mock `llm_evaluator` mà không truyền `evidence_repairer`,
    # mặc định tắt self-repair LLM thật để unit test offline không gọi OpenAI API.
    default_max_repairs = (
        0
        if (llm_evaluator is not None and evidence_repairer is None)
        else get_settings().screening_evidence_max_repairs
    )

    compiled = build_screening_graph(
        db=db,
        llm_evaluator=llm_evaluator,
        evidence_repairer=evidence_repairer,
        rag_retriever=rag_retriever,
    )
    final_state = await compiled.ainvoke(
        {
            "cv_data": cv_data,
            "target": target,
            "mode": mode,
            "weights": weights,
            "experience_is_hard_filter": experience_is_hard_filter,
            "mandatory_skills": mandatory_skills,
            "preferred_skills": preferred_skills,
            "det_skill": det_skill,
            "det_matched_m": det_matched_m,
            "det_missing_m": det_missing_m,
            "det_matched_p": det_matched_p,
            "preloaded_rag_matches": preloaded_rag_matches,
            "max_repairs": default_max_repairs,
            "batch_context": batch_context,
            "batch_context_mode": batch_context_mode,
            "repair_attempts": 0,
            "agent_trace": [],
        }
    )
    return final_state["result"]
