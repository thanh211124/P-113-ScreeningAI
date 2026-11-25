"""Hybrid Screening Engine — Dual-Engine Pipeline (Deterministic Hard Gates + AsyncOpenAI Semantic Scoring).

Kiến trúc 2 giai đoạn (True Hybrid Architecture):
- Stage 1 (Deterministic Hard Knockout Gates — 100% Python Code):
  Kiểm tra số năm KN (theo mode Experienced/OJT), trần ngân sách lương, thiếu sạch mandatory skills,
  và chồng lấn thời gian nghiêm trọng (> 3 tháng).
  -> Nếu FAIL: Short-circuit ngay lập tức, KHÔNG gọi LLM (tiết kiệm 100% token & chống hallucination),
     gán 0 điểm, verdict = NOT_FIT, sinh rationale trực tiếp từ knockout_reasons.
- Stage 2 (Semantic Scoring & Evidence Grounding — AsyncOpenAI + Pydantic Structured Output):
  Chỉ gọi LLM khi Stage 1 PASS. Chỉ gửi `anonymized_text` (tuyệt đối không gửi PII).
  LLM chấm 4 chiều ngữ nghĩa + trích dẫn nguyên văn (evidence_quotes) + giải thích khách quan.
  -> Điểm tổng `overall_score` và phân loại `verdict` VẪN do Python tính 100% từ `target.weights` (No LLM arithmetic).
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from src.config import get_settings
from src.models.campaign import ScoringMode
from src.models.campaign_schemas import criteria_list
from src.models.job import JobDescription
from src.models.screening import AIVerdict, ScreeningStage
from src.services.cv_parser import ParsedCV
from src.services.scoring_modes import get_profile

logger = logging.getLogger(__name__)

STRONG_MATCH_THRESHOLD = 80.0
POTENTIAL_MATCH_THRESHOLD = 65.0

# Ước lượng chi phí token (USD / 1M tokens) cho gpt-4o-mini / gpt-4o
_MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
}

_EDUCATION_RANK: dict[str, int] = {
    "trung cấp": 1,
    "cao đẳng": 2,
    "đại học": 3,
    "thạc sĩ": 4,
    "tiến sĩ": 5,
}

_STOP_WORDS: set[str] = {
    "the", "and", "for", "with", "that", "this", "from", "have", "will", "are", "was", "were",
    "your", "our", "you", "can", "all", "not", "but", "into", "more", "about", "work", "working",
    "của", "và", "các", "cho", "với", "trong", "được", "những", "nhiều", "một", "theo",
    "trên", "như", "hoặc", "khi", "để", "tại", "từ", "có", "là", "làm", "việc", "yêu", "cầu",
    "kinh", "nghiệm", "ứng", "viên", "công", "ty", "dự", "án", "hệ", "thống",
}


# -----------------------------------------------------------------------------
# Stage 2 Pydantic Structured Output Schema
# -----------------------------------------------------------------------------


class CandidateEvaluationLLM(BaseModel):
    skill_score: float = Field(ge=0, le=100, description="Semantic match against mandatory & preferred technical skills")
    experience_score: float = Field(
        ge=0, le=100, description="Quality, depth, and relevance of work experience and projects"
    )
    education_score: float = Field(
        ge=0, le=100, description="Alignment of academic major, degrees, and relevant certifications"
    )
    domain_score: float = Field(ge=0, le=100, description="Relevance to industry vertical (e.g., Fintech, AI, Logistics)")
    matched_mandatory_skills: list[str] = Field(description="Mandatory skills explicitly or semantically demonstrated")
    missing_mandatory_skills: list[str] = Field(description="Mandatory skills completely absent")
    evidence_quotes: list[str] = Field(
        description="Direct verbatim text excerpts from CV proving candidate qualifications"
    )
    ai_rationale: str = Field(description="Objective, concise justification explaining candidate fit")


# Type alias cho injectable LLM evaluator (dùng cho unit test / mock-first)
LLMEvaluatorFn = Callable[
    [ParsedCV, JobDescription, ScoringMode, list[str], list[str]],
    Awaitable[tuple[CandidateEvaluationLLM, dict[str, Any]]],
]


@dataclass
class EvaluationResult:
    # Stage 1: Hard Gate
    knockout_passed: bool
    knockout_reasons: list[str]

    # Stage 2: 4 cột điểm & tổng điểm (0 - 100)
    skill_score: float
    experience_score: float
    education_score: float
    domain_score: float
    overall_score: float
    deterministic_score: float
    semantic_score: float

    # Phân loại & lý giải
    verdict: AIVerdict
    stage: ScreeningStage
    is_rejected: bool
    confidence_score: float
    ai_rationale: str

    # Dữ liệu JSONB & kiểm soát chi phí
    score_breakdown: dict[str, Any] = field(default_factory=dict)
    flags: dict[str, Any] = field(default_factory=dict)
    token_usage: dict[str, Any] = field(
        default_factory=lambda: {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "estimated_cost_usd": 0.0,
        }
    )


# -----------------------------------------------------------------------------
# Helpers — Config, Weights & Deterministic Reference Metrics
# -----------------------------------------------------------------------------


def _resolve_scoring_mode(target: JobDescription) -> ScoringMode:
    raw = (target.parsed_criteria or {}).get("scoring_mode")
    try:
        return ScoringMode(raw) if raw else ScoringMode.EXPERIENCED
    except ValueError:
        return ScoringMode.EXPERIENCED


def _resolve_weights(target: JobDescription, mode: ScoringMode) -> dict[str, float]:
    raw_weights = target.weights or get_profile(mode).weights
    keys = ("skill_weight", "experience_weight", "education_weight", "domain_weight")
    weights = {k: float(raw_weights.get(k, 0.0)) for k in keys}
    total = sum(weights.values())
    if total <= 0:
        return dict(get_profile(mode).weights)
    if abs(total - 1.0) > 1e-6:
        weights = {k: v / total for k, v in weights.items()}
    return weights


def _estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    in_price, out_price = _MODEL_PRICING_PER_1M.get(model, (0.15, 0.60))
    return round((prompt_tokens * in_price + completion_tokens * out_price) / 1_000_000.0, 6)


def _match_skills_deterministic(
    cv_skills: list[str],
    mandatory_skills: list[str],
    preferred_skills: list[str],
) -> tuple[float, list[str], list[str], list[str]]:
    cv_set = {s.lower() for s in cv_skills}
    matched_mandatory = [s for s in mandatory_skills if s.lower() in cv_set]
    missing_mandatory = [s for s in mandatory_skills if s.lower() not in cv_set]
    matched_preferred = [s for s in preferred_skills if s.lower() in cv_set]

    total_weight = len(mandatory_skills) * 1.0 + len(preferred_skills) * 0.5
    if total_weight == 0:
        return 75.0, matched_mandatory, missing_mandatory, matched_preferred

    earned = len(matched_mandatory) * 1.0 + len(matched_preferred) * 0.5
    return round(min(100.0, (earned / total_weight) * 100.0), 2), matched_mandatory, missing_mandatory, matched_preferred


def _score_experience_deterministic(cv_years: float, target: JobDescription, mode: ScoringMode) -> float:
    if mode == ScoringMode.OJT:
        return round(min(100.0, 75.0 + min(cv_years, 2.0) * 12.5), 2)
    min_req = float(target.experience_years_min or 0.0)
    if min_req <= 0:
        return 100.0 if cv_years >= 1.0 else round(70.0 + cv_years * 30.0, 2)
    return 100.0 if cv_years >= min_req else round(max(0.0, (cv_years / min_req) * 100.0), 2)


def _score_education_deterministic(cv_edu: str | None, jd_edu: str | None) -> float:
    cv_rank = _EDUCATION_RANK.get((cv_edu or "").strip().lower(), 0)
    jd_rank = _EDUCATION_RANK.get((jd_edu or "").strip().lower(), 0)
    if jd_rank == 0:
        return 90.0 if cv_rank >= 3 else (75.0 if cv_rank > 0 else 70.0)
    if cv_rank >= jd_rank:
        return 100.0
    if cv_rank == 0:
        return 50.0
    return 65.0 if (jd_rank - cv_rank) == 1 else 30.0


def _tokenize_domain(text: str) -> set[str]:
    tokens = re.findall(r"[a-zA-ZÀ-ỹ0-9+#.]{3,}", text.lower())
    return {t for t in tokens if t not in _STOP_WORDS and not t.isdigit()}


def _score_domain_deterministic(cv_data: ParsedCV, target: JobDescription) -> float:
    criteria = target.parsed_criteria or {}
    jd_parts = [
        target.title or "",
        target.department or "",
        *criteria_list(criteria, "responsibilities"),
        *criteria_list(criteria, "requirements"),
    ]
    jd_tokens = _tokenize_domain(" ".join(jd_parts))
    if not jd_tokens:
        return 75.0
    cv_tokens = _tokenize_domain(cv_data.anonymized_text)
    if not cv_tokens:
        return 0.0
    overlap = len(jd_tokens & cv_tokens)
    denom = min(len(jd_tokens), 40)
    return round(max(0.0, min(100.0, ((overlap / denom) / 0.55) * 100.0)), 2)


def _select_evidence_quotes_deterministic(cv_data: ParsedCV, matched_skills: list[str], limit: int = 3) -> list[str]:
    if not cv_data.evidence_lines:
        return []
    skill_terms = [s.lower() for s in matched_skills]
    scored = [
        (sum(1 for t in skill_terms if t in line.lower()), line)
        for line in cv_data.evidence_lines
    ]
    scored = [pair for pair in scored if pair[0] > 0]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    quotes = [line for _, line in scored[:limit]]
    return quotes or cv_data.evidence_lines[: min(2, limit)]


def verify_evidence_quotes(quotes: list[str], anonymized_text: str) -> tuple[list[str], list[str]]:
    """Hậu kiểm trích dẫn AI (OPT-02 / US-16): phân tách câu trích dẫn khớp nguyên văn vs câu tóm lược/ảo giác."""
    if not quotes:
        return [], []
    norm_text = re.sub(r"\s+", " ", (anonymized_text or "").strip()).lower()
    verified: list[str] = []
    unverified: list[str] = []
    for raw_q in quotes:
        q = (raw_q or "").strip()
        if not q:
            continue
        norm_q = re.sub(r"\s+", " ", q).lower()
        if len(norm_q) >= 4 and norm_q in norm_text:
            verified.append(q)
        else:
            unverified.append(q)
    return verified, unverified


# -----------------------------------------------------------------------------
# Stage 1: Deterministic Hard Knockout Gates (100% Pure Python)
# -----------------------------------------------------------------------------


def run_hard_knockout_gates(
    cv_data: ParsedCV,
    target: JobDescription,
    *,
    mode: ScoringMode,
    experience_is_hard_filter: bool,
    mandatory_skills: list[str],
    matched_mandatory: list[str],
) -> tuple[bool, list[str], bool]:
    """Chạy toàn bộ luật loại cứng bằng code Python xác định.

    Trả về: (knockout_passed, knockout_reasons, salary_exceeded)
    """
    reasons: list[str] = []
    salary_exceeded = False

    # Gate 1: Kinh nghiệm tối thiểu (chỉ áp dụng khi mode Experienced bật hard filter)
    min_exp = float(target.experience_years_min or 0.0)
    if experience_is_hard_filter and min_exp > 0 and cv_data.total_experience_years < min_exp:
        reasons.append(
            f"Thiếu số năm kinh nghiệm tối thiểu (CV: {cv_data.total_experience_years:.2f} năm < JD: {min_exp:.1f} năm)"
        )

    # Gate 2: Trần ngân sách lương (cùng đơn vị tiền tệ)
    if (
        cv_data.expected_salary is not None
        and target.max_salary is not None
        and cv_data.salary_currency.upper() == (target.currency or "VND").upper()
        and cv_data.expected_salary > float(target.max_salary)
    ):
        salary_exceeded = True
        reasons.append(
            f"Lương kỳ vọng ({cv_data.expected_salary:,.0f} {cv_data.salary_currency}) "
            f"vượt trần ngân sách JD ({float(target.max_salary):,.0f} {target.currency})"
        )

    # Gate 3: Thiếu sạch toàn bộ kỹ năng bắt buộc cốt lõi
    if mandatory_skills and len(matched_mandatory) == 0:
        reasons.append(f"Thiếu toàn bộ kỹ năng bắt buộc của JD ({', '.join(mandatory_skills[:6])})")

    # Lưu ý: `date_overlap_detected` KHÔNG còn là Hard Knockout ở Stage 1 vì rất dễ gây oan
    # (sinh viên làm nhiều dự án song song, đi làm part-time/freelance, hoặc CV 2 cột gộp ngày học & làm).
    # Thay vào đó, cờ chồng lấn được giữ nguyên trong `flags` và chuyển cho Stage 2 AI đánh giá ngữ cảnh.

    return len(reasons) == 0, reasons, salary_exceeded


# -----------------------------------------------------------------------------
# Stage 2: AsyncOpenAI Semantic Scoring & Evidence Grounding
# -----------------------------------------------------------------------------

_SYSTEM_PROMPT = """Bạn là AI Recruitment Screening Evaluator chuyên nghiệp, khách quan và công bằng (unbiased).
Nhiệm vụ của bạn là đánh giá CV ĐÃ ẨN DANH của ứng viên dựa trên tiêu chí JD (Job Description) được cung cấp.

QUY TẮC BẮT BUỘC:
1. Chỉ đánh giá dựa trên bằng chứng thực tế có trong CV ẩn danh; tuyệt đối KHÔNG suy diễn hay bịa đặt kỹ năng.
2. Nhận diện cả kỹ năng tường minh lẫn kỹ năng ngữ nghĩa tương đương (ví dụ: FastAPI/Django thể hiện năng lực Python Web, Postgres = PostgreSQL).
3. `evidence_quotes`: Trích dẫn NGUYÊN VĂN (verbatim) 3-5 câu/gạch đầu dòng đầy đủ từ CV (chính xác từng chữ để hệ thống đối chiếu & highlight trực tiếp trên CV), phân bổ phủ các trụ cột: Kỹ năng chuyên môn, Kinh nghiệm/Dự án, Học vấn/Chứng chỉ và Lĩnh vực.
4. `ai_rationale`: Viết rõ ràng, có cấu trúc bằng tiếng Việt theo đúng 4 mục dưới đây (mỗi mục xuống dòng riêng):
   Tổng quan: <1-2 câu nhận định tổng thể mức độ phù hợp với JD và chế độ chấm điểm>
   Điểm mạnh:
   - <Kỹ năng chuyên môn khớp JD và ngữ cảnh ứng dụng thực tế trong CV>
   - <Kinh nghiệm / dự án / học vấn nổi bật chứng minh năng lực>
   Điểm cần lưu ý:
   - <Kỹ năng bắt buộc hoặc ưu tiên còn thiếu, hoặc rủi ro timeline/ngân sách nếu có; nếu không có ghi rõ không phát hiện lỗ hổng lớn>
   Khuyến nghị: <1 câu khuyến nghị cụ thể cho bước thẩm định tiếp theo hoặc trọng tâm cần kiểm chứng khi phỏng vấn>
5. Không tính điểm tổng (hệ thống Python sẽ tính điểm tổng theo trọng số cố định). Chỉ chấm 4 điểm thành phần (0-100): skill_score, experience_score, education_score, domain_score.
6. Nếu chế độ là OJT/Fresher: tập trung vào nền tảng kỹ năng, học vấn, dự án cá nhân; không chấm thấp experience_score chỉ vì chưa đi làm chính thức.
7. Nếu hệ thống gắn cờ `date_overlap_detected` hoặc `employment_gap_detected`: hãy đánh giá THEO NGỮ CẢNH CV (ví dụ: vừa học đại học vừa làm dự án/thực tập, làm part-time/freelance song song là hoàn toàn bình thường — KHÔNG tự động đánh rớt). Chỉ ghi chú nhẹ trong mục `Điểm cần lưu ý` để HR xác minh khi phỏng vấn nếu thực sự có dấu hiệu mâu thuẫn hai công việc toàn thời gian."""


def _build_llm_user_prompt(
    cv_data: ParsedCV,
    target: JobDescription,
    mode: ScoringMode,
    mandatory_skills: list[str],
    preferred_skills: list[str],
) -> str:
    criteria = target.parsed_criteria or {}
    responsibilities = criteria_list(criteria, "responsibilities")[:10]
    requirements = criteria_list(criteria, "requirements")[:10]

    jd_block = {
        "title": target.title,
        "department": target.department,
        "scoring_mode": mode.value,
        "experience_years_min": float(target.experience_years_min or 0.0),
        "education_level": target.education_level,
        "mandatory_skills": mandatory_skills,
        "preferred_skills": preferred_skills,
        "responsibilities": responsibilities,
        "requirements": requirements,
    }
    deterministic_facts = {
        "masked_code": cv_data.masked_code,
        "verified_total_experience_years": cv_data.total_experience_years,
        "verified_highest_education": cv_data.highest_education,
        "date_overlap_detected": cv_data.date_overlap_detected,
        "date_overlap_months": cv_data.date_overlap_months,
        "employment_gap_detected": cv_data.employment_gap_detected,
        "max_employment_gap_years": cv_data.max_employment_gap_years,
    }
    # Giới hạn độ dài CV gửi LLM để kiểm soát token cost
    cv_excerpt = cv_data.anonymized_text[:12_000]

    return (
        "=== TIÊU CHÍ JD ===\n"
        f"{json.dumps(jd_block, ensure_ascii=False, indent=2)}\n\n"
        "=== DỮ KIỆN ĐÃ XÁC MINH BẰNG CODE PYTHON ===\n"
        f"{json.dumps(deterministic_facts, ensure_ascii=False, indent=2)}\n\n"
        "=== NỘI DUNG CV ĐÃ ẨN DANH ===\n"
        f"{cv_excerpt}"
    )


async def _evaluate_with_openai(
    cv_data: ParsedCV,
    target: JobDescription,
    mode: ScoringMode,
    mandatory_skills: list[str],
    preferred_skills: list[str],
) -> tuple[CandidateEvaluationLLM, dict[str, Any]]:
    """Gọi AsyncOpenAI với Pydantic Structured Outputs (beta.parse -> fallback json_object)."""
    settings = get_settings()
    if not settings.openai_api_key or settings.openai_api_key.startswith("your-"):
        raise RuntimeError("OPENAI_API_KEY chưa được cấu hình.")

    client_kwargs: dict[str, Any] = {"api_key": settings.openai_api_key}
    if settings.openai_base_url:
        client_kwargs["base_url"] = settings.openai_base_url

    model = settings.model_classify or "gpt-4o-mini"
    user_prompt = _build_llm_user_prompt(cv_data, target, mode, mandatory_skills, preferred_skills)
    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]

    async with AsyncOpenAI(**client_kwargs) as client:
        try:
            completion = await client.beta.chat.completions.parse(
                model=model,
                messages=messages,  # type: ignore[arg-type]
                temperature=0.0,
                response_format=CandidateEvaluationLLM,
            )
            parsed_obj = completion.choices[0].message.parsed
            if parsed_obj is None:
                raise ValueError("LLM không trả về structured output hợp lệ.")
            usage = completion.usage
        except Exception as parse_exc:
            # Fallback sang strict JSON mode cho các endpoint tương thích OpenAI (vd: OpenRouter)
            logger.debug("beta.parse không khả dụng (%s), chuyển sang json_object mode.", parse_exc)
            schema_hint = json.dumps(CandidateEvaluationLLM.model_json_schema(), ensure_ascii=False)
            json_messages = [
                {"role": "system", "content": f"{_SYSTEM_PROMPT}\n\nTrả về JSON đúng schema:\n{schema_hint}"},
                {"role": "user", "content": user_prompt},
            ]
            completion = await client.chat.completions.create(
                model=model,
                messages=json_messages,  # type: ignore[arg-type]
                temperature=0.0,
                response_format={"type": "json_object"},
            )
            raw_content = completion.choices[0].message.content or "{}"
            parsed_obj = CandidateEvaluationLLM.model_validate_json(raw_content)
            usage = completion.usage

    prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
    total_tokens = int(getattr(usage, "total_tokens", prompt_tokens + completion_tokens) or 0)
    token_usage = {
        "model": model,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "estimated_cost_usd": _estimate_cost(model, prompt_tokens, completion_tokens),
    }
    return parsed_obj, token_usage


def _deterministic_stage2_fallback(
    cv_data: ParsedCV,
    target: JobDescription,
    mode: ScoringMode,
    mandatory_skills: list[str],
    preferred_skills: list[str],
) -> CandidateEvaluationLLM:
    """Fallback an toàn khi không có OPENAI_API_KEY hoặc lỗi mạng — vẫn trả đúng schema CandidateEvaluationLLM."""
    skill_score, matched_m, missing_m, matched_p = _match_skills_deterministic(
        cv_data.skills, mandatory_skills, preferred_skills
    )
    exp_score = _score_experience_deterministic(cv_data.total_experience_years, target, mode)
    edu_score = _score_education_deterministic(cv_data.highest_education, target.education_level)
    dom_score = _score_domain_deterministic(cv_data, target)
    quotes = _select_evidence_quotes_deterministic(cv_data, [*matched_m, *matched_p])

    strengths_lines = [
        f"- Kỹ năng chuyên môn: khớp {len(matched_m)}/{len(mandatory_skills)} kỹ năng bắt buộc"
        + (f" ({', '.join(matched_m)})" if matched_m else "")
        + (f"; kỹ năng ưu tiên: {', '.join(matched_p)}" if matched_p else "")
        + ".",
        f"- Kinh nghiệm & Học vấn: {cv_data.total_experience_years:.2f} năm kinh nghiệm xác minh; "
        f"trình độ học vấn: {cv_data.highest_education or 'Chưa xác định'}.",
    ]
    concern_lines: list[str] = []
    if missing_m:
        concern_lines.append(f"- Thiếu kỹ năng bắt buộc của JD: {', '.join(missing_m)}.")
    if cv_data.anomalies:
        concern_lines.append(f"- Cảnh báo bất thường cần xác minh: {' | '.join(cv_data.anomalies)}.")
    if not concern_lines:
        concern_lines.append("- Chưa phát hiện lỗ hổng kỹ năng bắt buộc hay bất thường timeline nghiêm trọng.")

    recommendation = (
        "Đủ cơ sở đề xuất vào danh sách thẩm định tiếp theo và kiểm chứng chiều sâu dự án thực tế."
        if skill_score >= 65.0
        else "Cần cân nhắc kỹ khoảng trống kỹ năng trước khi đề xuất vào Shortlist."
    )
    rationale_text = "\n".join(
        [
            f"Tổng quan: [{cv_data.masked_code}] Hồ sơ được đánh giá theo chế độ {mode.value.upper()} với điểm kỹ năng {skill_score:.1f} và kinh nghiệm {exp_score:.1f}.",
            "Điểm mạnh:",
            *strengths_lines,
            "Điểm cần lưu ý:",
            *concern_lines,
            f"Khuyến nghị: {recommendation}",
        ]
    )

    return CandidateEvaluationLLM(
        skill_score=skill_score,
        experience_score=exp_score,
        education_score=edu_score,
        domain_score=dom_score,
        matched_mandatory_skills=matched_m,
        missing_mandatory_skills=missing_m,
        evidence_quotes=quotes,
        ai_rationale=rationale_text,
    )


# -----------------------------------------------------------------------------
# Public Async Entrypoint — Dual-Engine Hybrid Pipeline
# -----------------------------------------------------------------------------


async def evaluate_candidate(
    cv_data: ParsedCV,
    target: JobDescription,
    *,
    llm_evaluator: LLMEvaluatorFn | None = None,
) -> EvaluationResult:
    """Đánh giá ứng viên qua kiến trúc Dual-Engine Hybrid:
    - Stage 1 (100% Python Code): Hard Knockout Gates -> Fail thì short-circuit ngay, KHÔNG gọi LLM.
    - Stage 2 (AsyncOpenAI + Pydantic): Semantic scoring + verbatim evidence quotes.
    - Final Aggregation (100% Python Code): Tính `overall_score` từ `target.weights` & gán `verdict`.
    """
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

    # =========================================================================
    # STAGE 1: DETERMINISTIC HARD KNOCKOUT GATES (100% CODE — ZERO LLM)
    # =========================================================================
    knockout_passed, knockout_reasons, salary_exceeded = run_hard_knockout_gates(
        cv_data,
        target,
        mode=mode,
        experience_is_hard_filter=experience_is_hard_filter,
        mandatory_skills=mandatory_skills,
        matched_mandatory=det_matched_m,
    )

    zero_tokens = {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "estimated_cost_usd": 0.0,
    }

    if not knockout_passed:
        # Short-circuit ngay lập tức: KHÔNG gọi LLM -> tiết kiệm 100% token & loại bỏ ảo giác
        rationale = (
            f"[{cv_data.masked_code}] BỊ LOẠI TẠI VÒNG 1 (Hard Knockout Gate — không gọi LLM): "
            + "; ".join(knockout_reasons)
            + "."
        )
        return EvaluationResult(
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
            score_breakdown={
                "evaluation_engine": "stage1_short_circuit",
                "skill_score": 0.0,
                "experience_score": 0.0,
                "education_score": 0.0,
                "domain_score": 0.0,
                "overall_score": 0.0,
                "deterministic_score": 0.0,
                "semantic_score": 0.0,
                "scoring_mode": mode.value,
                "weights_used": weights,
                "matched_mandatory_skills": det_matched_m,
                "missing_mandatory_skills": det_missing_m,
                "matched_preferred_skills": det_matched_p,
                "evidence_quotes": [],
            },
            flags={
                "knockout_passed": False,
                "knockout_reasons": knockout_reasons,
                "date_overlap_detected": cv_data.date_overlap_detected,
                "date_overlap_months": cv_data.date_overlap_months,
                "employment_gap_detected": cv_data.employment_gap_detected,
                "max_employment_gap_years": cv_data.max_employment_gap_years,
                "salary_expectation_exceeded": salary_exceeded,
                "missing_mandatory_skills": det_missing_m,
                "anomalies": list(cv_data.anomalies),
            },
            token_usage=zero_tokens,
        )

    # =========================================================================
    # STAGE 2: SEMANTIC SCORING & EVIDENCE GROUNDING (ASYNC LLM + PYDANTIC)
    # =========================================================================
    evaluator = llm_evaluator or _evaluate_with_openai
    evaluation_engine = "hybrid_llm"
    token_usage = dict(zero_tokens)

    try:
        llm_out, token_usage = await evaluator(cv_data, target, mode, mandatory_skills, preferred_skills)
    except Exception as exc:  # noqa: BLE001 — fallback an toàn nếu chưa cấu hình key hoặc API timeout
        logger.warning(
            "Stage 2 LLM evaluation unavailable for %s (%s). Falling back to deterministic scorer.",
            cv_data.masked_code,
            exc,
        )
        llm_out = _deterministic_stage2_fallback(cv_data, target, mode, mandatory_skills, preferred_skills)
        evaluation_engine = "deterministic_fallback"
        token_usage = dict(zero_tokens)

    # =========================================================================
    # FINAL AGGREGATION: 100% PYTHON ARITHMETIC (NO LLM ARITHMETIC)
    # =========================================================================
    skill_score = round(float(llm_out.skill_score), 2)
    experience_score = round(float(llm_out.experience_score), 2)
    education_score = round(float(llm_out.education_score), 2)
    domain_score = round(float(llm_out.domain_score), 2)

    overall_score = round(
        weights["skill_weight"] * skill_score
        + weights["experience_weight"] * experience_score
        + weights["education_weight"] * education_score
        + weights["domain_weight"] * domain_score,
        2,
    )

    # Điểm tham chiếu thuần deterministic (phục vụ đối chiếu kiểm toán AI vs Code)
    det_exp = _score_experience_deterministic(cv_data.total_experience_years, target, mode)
    det_edu = _score_education_deterministic(cv_data.highest_education, target.education_level)
    det_w_sum = weights["skill_weight"] + weights["experience_weight"] + weights["education_weight"]
    deterministic_score = (
        round(
            (weights["skill_weight"] * det_skill + weights["experience_weight"] * det_exp + weights["education_weight"] * det_edu)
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
    confidence_score = round(max(0.3, min(1.0, confidence)), 2)

    # Đảm bảo ai_rationale luôn kèm dẫn chứng nếu có
    rationale = llm_out.ai_rationale.strip()
    if llm_out.evidence_quotes and "Dẫn chứng" not in rationale:
        quotes_str = " ; ".join(f'"{q}"' for q in llm_out.evidence_quotes[:3])
        rationale = f"{rationale}\nDẫn chứng từ CV: {quotes_str}"

    verified_quotes, unverified_quotes = verify_evidence_quotes(
        list(llm_out.evidence_quotes), cv_data.anonymized_text
    )

    score_breakdown: dict[str, Any] = {
        "evaluation_engine": evaluation_engine,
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
        "matched_preferred_skills": det_matched_p,
        "evidence_quotes": list(llm_out.evidence_quotes),
        "verified_evidence_quotes": verified_quotes,
        "unverified_evidence_quotes": unverified_quotes,
    }

    flags: dict[str, Any] = {
        "knockout_passed": True,
        "knockout_reasons": [],
        "date_overlap_detected": cv_data.date_overlap_detected,
        "date_overlap_months": cv_data.date_overlap_months,
        "employment_gap_detected": cv_data.employment_gap_detected,
        "max_employment_gap_years": cv_data.max_employment_gap_years,
        "salary_expectation_exceeded": False,
        "missing_mandatory_skills": list(llm_out.missing_mandatory_skills),
        "anomalies": list(cv_data.anomalies),
    }

    return EvaluationResult(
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
        token_usage=token_usage,
    )
