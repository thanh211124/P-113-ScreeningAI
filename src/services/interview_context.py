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


def _build_jd_fallback_text(job: JobDescription) -> str:
    """Tổng hợp văn bản JD xác định từ các trường có cấu trúc khi job.raw_text bị rỗng."""
    criteria = job.parsed_criteria if isinstance(job.parsed_criteria, dict) else {}
    lines: list[str] = [f"Job Title: {job.title}"]
    if job.department:
        lines.append(f"Department: {job.department}")
    if job.education_level:
        lines.append(f"Education: {job.education_level}")
    if job.experience_years_min:
        lines.append(f"Minimum Experience: {job.experience_years_min} years")

    for key, label in (
        ("mandatory_skills", "Mandatory Skills"),
        ("preferred_skills", "Preferred Skills"),
    ):
        vals = criteria.get(key)
        if isinstance(vals, list) and vals:
            lines.append(f"{label}: {', '.join(str(v) for v in vals if str(v).strip())}")

    for key, label in (
        ("requirements", "Requirements"),
        ("responsibilities", "Responsibilities"),
    ):
        vals = criteria.get(key)
        if isinstance(vals, list) and vals:
            lines.append(f"{label}:")
            for item in vals[:15]:
                text = str(item).strip()
                if text:
                    lines.append(f"- {text}")

    return "\n".join(lines)


def build_interview_context(screening: Screening, job: JobDescription) -> dict[str, Any]:
    bd = screening.score_breakdown or {}
    cv = anonymous_text(remove_candidate_name(screening.resume.anonymized_text or "", screening.candidate.full_name))
    jd = anonymous_text(job.raw_text or "")
    if len(jd.strip()) < 20:
        jd = anonymous_text(_build_jd_fallback_text(job))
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


def find_grounding_issues(content: PlanContent, context: dict[str, Any]) -> list[str]:
    """Trả về danh sách lỗi grounding chi tiết cho từng câu (rỗng nếu hợp lệ 100%)."""
    issues: list[str] = []
    grounded = 0
    cv_grounded = 0
    categories = {q.category for q in content.questions}
    norm_cv = normalize(context.get("cv", ""))
    norm_jd = normalize(context.get("jd", ""))

    for idx, q in enumerate(content.questions):
        if q.context_citation:
            norm_cit = normalize(q.context_citation)
            source = context.get(q.citation_source, "")
            if len(norm_cit) < 4 or norm_cit not in normalize(source):
                hint = ""
                if q.citation_source == "cv" and norm_cit in norm_jd:
                    hint = " (đoạn này nằm trong trường 'jd', không phải 'cv')"
                elif q.citation_source == "jd" and norm_cit in norm_cv:
                    hint = " (đoạn này nằm trong trường 'cv', không phải 'jd')"
                issues.append(
                    f"Question #{idx} ({q.category}): contextCitation={q.context_citation!r} "
                    f"không tồn tại nguyên văn trong trường '{q.citation_source}'{hint}. "
                    f"Hãy sao chép nguyên văn bằng đúng ngôn ngữ gốc từ trường 'cv' hoặc 'jd' (không dịch, không rút gọn)."
                )
            else:
                grounded += 1
                cv_grounded += int(q.citation_source == "cv")
        elif q.category != "compensation_expectation":
            issues.append(
                f"Question #{idx} ({q.category}): thiếu contextCitation (bắt buộc phải có trích dẫn nguyên văn từ 'cv' hoặc 'jd')."
            )

    if grounded < 3 or cv_grounded < 1 or "compensation_expectation" not in categories:
        issues.append(
            "Cần ít nhất 3 câu có contextCitation hợp lệ, trong đó ít nhất 1 câu từ 'cv' và đúng 1 câu 'compensation_expectation'."
        )
    if context.get("missingSkills") and "missing_skill" not in categories:
        issues.append("Có missingSkills nhưng thiếu câu hỏi category='missing_skill' trích từ 'jd'.")
    if context.get("warnings") and not categories.intersection({"timeline_verification", "document_clarification"}):
        issues.append("Có warnings nhưng thiếu câu hỏi category='timeline_verification' hoặc 'document_clarification'.")
    if PII_PATTERN.search(content.model_dump_json()):
        issues.append("Nội dung câu hỏi chứa thông tin định danh (email/SĐT/URL).")
    return issues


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
