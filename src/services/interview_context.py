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

PROMPT_VERSION = "bo01-interview-v2"
PII_PATTERN = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|(?:https?://|www\.)\S+|(?<!\d)(?:\+84|0)[\d .-]{8,12}(?!\d)")
DECISION_CATEGORIES = frozenset({"technical_depth", "missing_skill", "project_probe"})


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
        ("project_requirements", "Project Requirements"),
    ):
        vals = criteria.get(key)
        if isinstance(vals, list) and vals:
            lines.append(f"{label}:")
            for item in vals[:15]:
                text = str(item).strip()
                if text:
                    lines.append(f"- {text}")

    return "\n".join(lines)


def _skill_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [anonymous_text(skill).strip() for skill in value if isinstance(skill, str) and skill.strip()][:8]


def build_interview_context(screening: Screening, job: JobDescription) -> dict[str, Any]:
    bd = screening.score_breakdown or {}
    criteria = job.parsed_criteria if isinstance(job.parsed_criteria, dict) else {}
    cv = anonymous_text(remove_candidate_name(screening.resume.anonymized_text or "", screening.candidate.full_name))
    raw_jd = anonymous_text(job.raw_text or "")
    criteria_jd = anonymous_text(_build_jd_fallback_text(job))
    jd = f"{raw_jd}\n{criteria_jd}" if len(raw_jd.strip()) >= 20 else criteria_jd
    mandatory_skills = _skill_list(criteria.get("mandatory_skills"))
    missing_skills = _skill_list(bd.get("missing_mandatory_skills"))
    mandatory_lookup = {normalize(skill) for skill in mandatory_skills}
    priority_gaps = [skill for skill in missing_skills if not mandatory_lookup or normalize(skill) in mandatory_lookup][:3]
    context = {
        "promptVersion": PROMPT_VERSION, "screeningId": str(screening.id), "jobTitle": job.title,
        "mode": criteria.get("scoring_mode", "experienced"), "cv": cv, "jd": jd,
        "mandatorySkills": mandatory_skills, "priorityGaps": priority_gaps,
        "missingSkills": missing_skills, "matchedSkills": bd.get("matched_mandatory_skills", []),
        "warnings": [anonymous_text(str(s)) for s in (screening.flags or {}).get("anomalies", [])],
        "verifiedQuotes": [q for q in bd.get("verified_evidence_quotes", []) if normalize(q) in normalize(cv)],
    }
    return context


def normalize(text: str) -> str:
    return " ".join(text.casefold().split())


_NON_SOURCE_HASH_KEYS = frozenset({"difficulty", "managerPreferences"})


def context_hash(context: dict[str, Any]) -> str:
    core = {k: v for k, v in context.items() if k not in _NON_SOURCE_HASH_KEYS}
    return hashlib.sha256(json.dumps(core, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def matches_input_hash(stored_hash: str | None, context: dict[str, Any]) -> bool:
    """So khớp hash nguồn hồ sơ (CV/JD/lần chấm), tương thích ngược với bản ghi cũ đã băm kèm managerPreferences."""
    if not stored_hash:
        return False
    if stored_hash == context_hash(context):
        return True
    legacy_core = {k: v for k, v in context.items() if k != "difficulty"}
    legacy_hash = hashlib.sha256(json.dumps(legacy_core, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return stored_hash == legacy_hash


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
    decision_count = sum(q.category in DECISION_CATEGORIES for q in content.questions)
    min_decision = len(content.questions) - 2
    if decision_count < min_decision:
        non_decision_refs = [
            f"orderIndex={q.order_index} ({q.category})"
            for q in content.questions
            if q.category not in DECISION_CATEGORIES and q.category != "compensation_expectation"
        ]
        issues.append(
            f"Hiện chỉ có {decision_count}/{len(content.questions)} câu thuộc nhóm năng lực quyết định "
            f"(technical_depth/missing_skill/project_probe), cần tối thiểu {min_decision} câu. "
            f"Hãy đổi category của ít nhất {min_decision - decision_count} câu trong [{', '.join(non_decision_refs)}] "
            f"sang 'technical_depth' hoặc 'project_probe' với nội dung kiểm tra kỹ năng/dự án."
        )
    if context.get("missingSkills") and "missing_skill" not in categories:
        issues.append("Có missingSkills nhưng thiếu câu hỏi category='missing_skill' trích từ 'jd'.")
    if context.get("priorityGaps") and not any(
        q.category == "missing_skill" and q.citation_source == "jd"
        and normalize(q.target_skill_or_gap) in {normalize(skill) for skill in context["priorityGaps"]}
        for q in content.questions
    ):
        issues.append("Thiếu câu hỏi kiểm chứng một priorityGap, targetSkillOrGap phải khớp kỹ năng và citationSource='jd'.")
    if context.get("warnings") and not categories.intersection({"timeline_verification", "document_clarification"}):
        issues.append("Có warnings nhưng thiếu câu hỏi category='timeline_verification' hoặc 'document_clarification'.")
    if PII_PATTERN.search(content.model_dump_json()):
        issues.append("Nội dung câu hỏi chứa thông tin định danh (email/SĐT/URL).")
    return issues


def _extract_verbatim_snippets(source_text: str, priority_quotes: list[str] | None = None, limit: int = 25) -> list[str]:
    """Tách các đoạn trích nguyên văn từ CV/JD ẩn danh để HR chọn nhanh khi sửa câu hỏi."""
    if not source_text:
        return []
    norm_source = normalize(source_text)
    results: list[str] = []
    seen: set[str] = set()

    def _add(candidate: str) -> None:
        cleaned = candidate.strip()
        if len(cleaned) < 8:
            return
        if len(cleaned) > 220:
            cleaned = cleaned[:220].rsplit(" ", 1)[0].strip() or cleaned[:220].strip()
        norm_cand = normalize(cleaned)
        if len(norm_cand) < 4 or norm_cand in seen or norm_cand not in norm_source:
            return
        seen.add(norm_cand)
        results.append(cleaned)

    for quote in priority_quotes or []:
        if isinstance(quote, str):
            _add(quote)
            if len(results) >= limit:
                return results

    for raw_line in source_text.splitlines():
        line = raw_line.strip().lstrip("•·▪●-*–— ").strip()
        if len(line) < 12:
            continue
        _add(line)
        if len(results) >= limit:
            break
    return results


def build_grounding_sources(context: dict[str, Any]) -> dict[str, Any]:
    """Trả về nguồn CV/JD ẩn danh và danh sách đoạn trích nguyên văn gợi ý cho UI."""
    cv_text = str(context.get("cv", "") or "")
    jd_text = str(context.get("jd", "") or "")
    verified = context.get("verifiedQuotes") if isinstance(context.get("verifiedQuotes"), list) else []
    return {
        "cvText": cv_text,
        "jdText": jd_text,
        "cvQuotes": _extract_verbatim_snippets(cv_text, priority_quotes=verified),
        "jdQuotes": _extract_verbatim_snippets(jd_text),
    }


def build_screening_summary(screening: Screening, job: JobDescription, context: dict[str, Any]) -> dict[str, Any]:
    """Tóm tắt nhanh kết quả sàng lọc vòng 1 (đã ẩn danh PII) để HR nắm bối cảnh ngay trong màn phỏng vấn."""
    matched_raw = context.get("matchedSkills") if isinstance(context.get("matchedSkills"), list) else []
    matched = [anonymous_text(str(item)).strip() for item in matched_raw if str(item).strip()][:8]
    return {
        "jobTitle": job.title,
        "department": job.department,
        "scoringMode": str(context.get("mode") or "experienced"),
        "overallScore": round(float(screening.overall_score), 1) if screening.overall_score is not None else None,
        "rank": screening.rank_position,
        "matchedSkills": matched,
        "missingSkills": list(context.get("missingSkills") or [])[:6],
        "priorityGaps": list(context.get("priorityGaps") or [])[:3],
        "warnings": list(context.get("warnings") or [])[:5],
    }


def validate_grounding(
    content: PlanContent,
    context: dict[str, Any],
    *,
    allow_ungrounded_manual: bool = False,
) -> None:
    grounded = 0
    cv_grounded = 0
    categories = {q.category for q in content.questions}
    norm_cv = normalize(context.get("cv", ""))
    norm_jd = normalize(context.get("jd", ""))
    for idx, q in enumerate(content.questions, start=1):
        citation = (q.context_citation or "").strip()
        if citation:
            if q.citation_source == "none":
                raise InterviewError(
                    422,
                    "INTERVIEW_PLAN_INVALID",
                    f"Câu {idx}: Đã chọn 'Không cần trích dẫn' thì cần để trống ô trích dẫn, hoặc đổi nguồn sang CV/JD.",
                )
            norm_cit = normalize(citation)
            source = context.get(q.citation_source, "")
            if len(norm_cit) < 4 or norm_cit not in normalize(source):
                source_label = "CV" if q.citation_source == "cv" else "JD"
                other_hint = ""
                if q.citation_source == "cv" and len(norm_cit) >= 4 and norm_cit in norm_jd:
                    other_hint = " Đoạn trích này thuộc JD, hãy đổi nguồn sang JD."
                elif q.citation_source == "jd" and len(norm_cit) >= 4 and norm_cit in norm_cv:
                    other_hint = " Đoạn trích này thuộc CV, hãy đổi nguồn sang CV."
                raise InterviewError(
                    422,
                    "INTERVIEW_PLAN_INVALID",
                    f"Câu {idx}: Trích dẫn không tồn tại nguyên văn trong nguồn {source_label}.{other_hint}",
                )
            grounded += 1
            cv_grounded += int(q.citation_source == "cv")
        elif allow_ungrounded_manual:
            if q.citation_source != "none":
                source_label = "CV" if q.citation_source == "cv" else "JD"
                raise InterviewError(
                    422,
                    "INTERVIEW_PLAN_INVALID",
                    f"Câu {idx}: Đã chọn nguồn {source_label} thì cần chọn/nhập trích dẫn từ {source_label}, hoặc đổi sang 'Không cần trích dẫn'.",
                )
        elif q.category != "compensation_expectation":
            raise InterviewError(
                422,
                "INTERVIEW_PLAN_INVALID",
                f"Câu {idx}: Câu hỏi chuyên môn phải có căn cứ trích dẫn nguyên văn từ CV/JD.",
            )
    if grounded < 3 or cv_grounded < 1 or "compensation_expectation" not in categories:
        raise InterviewError(422, "INTERVIEW_PLAN_INVALID", "Cần ít nhất 3 câu có căn cứ, có câu gắn CV riêng và một câu kỳ vọng đãi ngộ.")
    decision_count = sum(q.category in DECISION_CATEGORIES for q in content.questions)
    if allow_ungrounded_manual:
        non_open_count = sum(q.category != "open_ended" for q in content.questions)
        if decision_count < max(2, non_open_count - 2):
            raise InterviewError(422, "INTERVIEW_PLAN_INVALID", "Phần lớn câu hỏi chuyên môn phải kiểm tra năng lực quyết định của vị trí.")
    elif decision_count < len(content.questions) - 2:
        raise InterviewError(422, "INTERVIEW_PLAN_INVALID", "Phần lớn câu hỏi phải kiểm tra năng lực quyết định của vị trí.")
    if context.get("missingSkills") and "missing_skill" not in categories:
        raise InterviewError(422, "INTERVIEW_PLAN_INVALID", "Cần hỏi kiểm chứng kỹ năng còn thiếu.")
    if context.get("priorityGaps") and not any(
        q.category == "missing_skill" and q.citation_source == "jd"
        and normalize(q.target_skill_or_gap) in {normalize(skill) for skill in context["priorityGaps"]}
        for q in content.questions
    ):
        raise InterviewError(422, "INTERVIEW_PLAN_INVALID", "Cần kiểm chứng kỹ năng bắt buộc còn thiếu với căn cứ từ JD.")
    if context.get("warnings") and not categories.intersection({"timeline_verification", "document_clarification"}):
        raise InterviewError(422, "INTERVIEW_PLAN_INVALID", "Cần hỏi làm rõ cảnh báo hồ sơ.")
    if PII_PATTERN.search(content.model_dump_json()):
        raise InterviewError(422, "INTERVIEW_PLAN_INVALID", "Nội dung câu hỏi chứa thông tin định danh.")
