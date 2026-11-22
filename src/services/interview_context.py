"""Construct a bounded, anonymous, evidence-backed interview input."""

import hashlib
import json
import re
import unicodedata
from typing import Any

from src.models.job import JobDescription
from src.models.screening import Screening
from src.schemas.interview import PlanContent
from src.services.interview_errors import InterviewError

PROMPT_VERSION = "bo01-interview-v1"
PII_PATTERN = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|(?:https?://|www\.)\S+|(?<!\d)(?:\+84|0)[\d .-]{8,12}(?!\d)")


def anonymous_text(text: str) -> str:
    lines = [line for line in text.splitlines() if not re.search(r"salary|gross|net salary|lương|luong|ngân sách", line, re.I)]
    return PII_PATTERN.sub("[REDACTED]", "\n".join(lines))[:24000]


def remove_candidate_name(text: str, full_name: str | None) -> str:
    if not full_name or len(full_name.strip()) < 3:
        return text
    variants = {full_name.strip()}
    folded = unicodedata.normalize("NFD", full_name).replace("đ", "d").replace("Đ", "D")
    folded = "".join(char for char in folded if unicodedata.category(char) != "Mn").strip()
    if len(folded) >= 3:
        variants.add(folded)
    for name in sorted(variants, key=len, reverse=True):
        text = re.sub(re.escape(name), "[REDACTED]", text, flags=re.I)
    return text


def build_interview_context(screening: Screening, job: JobDescription) -> dict[str, Any]:
    bd = screening.score_breakdown or {}
    cv = anonymous_text(remove_candidate_name(screening.resume.anonymized_text or "", screening.candidate.full_name))
    jd = anonymous_text(job.raw_text or "")
    context = {
        "promptVersion": PROMPT_VERSION, "screeningId": str(screening.id), "jobTitle": job.title,
        "mode": (job.parsed_criteria or {}).get("scoring_mode", "experienced"), "cv": cv, "jd": jd,
        "missingSkills": bd.get("missing_mandatory_skills", []), "matchedSkills": bd.get("matched_mandatory_skills", []),
        "warnings": [anonymous_text(str(s)) for s in (screening.flags or {}).get("anomalies", [])],
        "verifiedQuotes": [q for q in bd.get("verified_evidence_quotes", []) if normalize(q) in normalize(cv)],
    }
    return context


def normalize(text: str) -> str:
    return " ".join(text.casefold().split())


def context_hash(context: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(context, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def validate_grounding(content: PlanContent, context: dict[str, Any]) -> None:
    grounded = 0
    cv_grounded = 0
    categories = {q.category for q in content.questions}
    for q in content.questions:
        if q.context_citation:
            source = context.get(q.citation_source, "")
            if len(normalize(q.context_citation)) < 4 or normalize(q.context_citation) not in normalize(source):
                raise InterviewError(422, "INTERVIEW_PLAN_INVALID", "Trích dẫn không tồn tại trong nguồn CV/JD.")
            grounded += 1
            cv_grounded += int(q.citation_source == "cv")
        elif q.category != "compensation_expectation":
            raise InterviewError(422, "INTERVIEW_PLAN_INVALID", "Câu hỏi chuyên môn phải có căn cứ CV/JD.")
    if grounded < 3 or cv_grounded < 1 or "compensation_expectation" not in categories:
        raise InterviewError(422, "INTERVIEW_PLAN_INVALID", "Cần ít nhất 3 câu có căn cứ, có câu gắn CV riêng và một câu kỳ vọng đãi ngộ.")
    if context.get("missingSkills") and "missing_skill" not in categories:
        raise InterviewError(422, "INTERVIEW_PLAN_INVALID", "Cần hỏi kiểm chứng kỹ năng còn thiếu.")
    if context.get("warnings") and not categories.intersection({"timeline_verification", "document_clarification"}):
        raise InterviewError(422, "INTERVIEW_PLAN_INVALID", "Cần hỏi làm rõ cảnh báo hồ sơ.")
    if PII_PATTERN.search(content.model_dump_json()):
        raise InterviewError(422, "INTERVIEW_PLAN_INVALID", "Nội dung câu hỏi chứa thông tin định danh.")
