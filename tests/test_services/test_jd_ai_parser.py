"""Test tầng AI của JD parser — LLM giả qua seam `extractor`, KHÔNG gọi API thật.

AI chỉ bóc 3 nhóm chấm điểm Vòng 1: Kỹ năng / Kinh nghiệm & Dự án / Học vấn & Chứng chỉ.
Lương & quyền lợi (Vòng 2) lấy từ bộ quy tắc.
"""

from __future__ import annotations

import pytest

from src.config import get_settings
from src.models.job import EmploymentType, JobLevel
from src.services.jd_ai_parser import (
    AI_PARSER,
    AICertificate,
    AIJDExtraction,
    AISkill,
    build_extraction_prompt,
    parse_jd,
)
from src.services.jd_parser import RULE_BASED_PARSER, JDParseError

JD = """Senior Backend Engineer
Phòng ban: Nền tảng thanh toán
Địa điểm: Hà Nội

Bạn sẽ làm gì
- Thiết kế và vận hành hệ thống xử lý giao dịch thời gian thực bằng Python và Kafka

Chúng tôi mong đợi
- Tối thiểu 4 năm kinh nghiệm phát triển backend, trong đó ưu tiên 2 năm làm fintech
- Đã tham gia ít nhất 1 dự án hệ thống thanh toán quy mô lớn
- Thành thạo Python, PostgreSQL
- Tốt nghiệp Đại học ngành CNTT hoặc Kỹ thuật phần mềm, GPA từ 3.0/4
- IELTS 6.5 trở lên

Điểm cộng
- Biết Kubernetes là một lợi thế
- Có chứng chỉ AWS Solutions Architect

Quyền lợi
- Mức lương: 40 - 60 triệu/tháng
- Được học Tiếng Anh miễn phí
"""


def _ai(**overrides) -> AIJDExtraction:
    data = dict(
        title="Senior Backend Engineer",
        department="Nền tảng thanh toán",
        location="Hà Nội",
        level=JobLevel.SENIOR,
        employment_type=EmploymentType.FULL_TIME,
        domain="Fintech - Thanh toán",
        summary="Kỹ sư backend xây hệ thống giao dịch thời gian thực.",
        skills=[
            AISkill(name="Python", is_mandatory=True, evidence="Thành thạo Python, PostgreSQL"),
            AISkill(name="Postgres", is_mandatory=True, evidence="Thành thạo Python, PostgreSQL"),
            AISkill(name="Kafka", is_mandatory=True, evidence="hệ thống xử lý giao dịch thời gian thực bằng Python và Kafka"),
            AISkill(name="K8s", is_mandatory=False, evidence="Biết Kubernetes là một lợi thế"),
        ],
        experience_quote="Tối thiểu 4 năm kinh nghiệm phát triển backend, trong đó ưu tiên 2 năm làm fintech",
        no_experience_required=False,
        experience_field="Backend",
        project_requirements=["- Đã tham gia ít nhất 1 dự án hệ thống thanh toán quy mô lớn"],
        education_level="Đại học",
        majors=["Công nghệ thông tin", "Kỹ thuật phần mềm"],
        gpa_quote="Tốt nghiệp Đại học ngành CNTT hoặc Kỹ thuật phần mềm, GPA từ 3.0/4",
        certificates=[
            AICertificate(name="IELTS", min_score="6.5", is_mandatory=True, evidence="IELTS 6.5 trở lên"),
            AICertificate(
                name="AWS Solutions Architect",
                min_score=None,
                is_mandatory=False,
                evidence="Có chứng chỉ AWS Solutions Architect",
            ),
        ],
        domain_knowledge=[],
        ambiguities=[],
    )
    data.update(overrides)
    return AIJDExtraction(**data)


def _fake(result: AIJDExtraction):
    calls: list[str] = []

    async def extractor(text, vocabulary):
        calls.append(text)
        return result

    extractor.calls = calls  # type: ignore[attr-defined]
    return extractor


VOCAB = [("Python", []), ("PostgreSQL", ["Postgres"]), ("Kubernetes", ["K8s"]), ("English", ["IELTS", "Tiếng Anh"])]


async def test_skills_must_have_and_nice_to_have():
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(_ai()))
    assert parsed.parser == AI_PARSER
    assert parsed.level == JobLevel.SENIOR
    assert parsed.domain == "Fintech - Thanh toán"
    # Alias được chuẩn hoá về tên trong từ điển; kỹ năng ngoài từ điển (Kafka) vẫn giữ.
    assert parsed.mandatory_skills == ["Python", "PostgreSQL", "Kafka"]
    assert parsed.preferred_skills == ["Kubernetes"]
    # Tiếng Anh nằm trong quyền lợi → không phải kỹ năng yêu cầu.
    assert "English" not in parsed.mandatory_skills + parsed.preferred_skills
    assert parsed.skill_evidence["Kafka"].endswith("Kafka")


async def test_experience_and_projects():
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(_ai()))
    assert parsed.experience_years_min == 4  # số do regex bóc từ câu AI trích
    assert parsed.experience_field == "Backend"
    assert parsed.project_requirements == ["Đã tham gia ít nhất 1 dự án hệ thống thanh toán quy mô lớn"]


async def test_experience_in_months():
    jd = JD.replace("Tối thiểu 4 năm kinh nghiệm phát triển backend", "Có ít nhất 6 tháng kinh nghiệm backend")
    ai = _ai(experience_quote="Có ít nhất 6 tháng kinh nghiệm backend")
    parsed = await parse_jd(jd, VOCAB, extractor=_fake(ai))
    assert parsed.experience_years_min == 0.5


async def test_experience_quote_without_keyword():
    jd = JD.replace("Tối thiểu 4 năm kinh nghiệm phát triển backend", "Đã có ít nhất 3 năm làm backend")
    ai = _ai(experience_quote="Đã có ít nhất 3 năm làm backend")
    parsed = await parse_jd(jd, VOCAB, extractor=_fake(ai))
    assert parsed.experience_years_min == 3


async def test_education_and_certificates():
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(_ai()))
    assert parsed.education_level == "Đại học"
    assert parsed.majors == ["Công nghệ thông tin", "Kỹ thuật phần mềm"]
    assert (parsed.min_gpa, parsed.gpa_scale) == (3.0, 4.0)
    certs = {c["name"]: c for c in parsed.certificates}
    assert certs["IELTS"]["min_score"] == 6.5 and certs["IELTS"]["is_mandatory"] is True
    assert certs["AWS Solutions Architect"]["is_mandatory"] is False


async def test_certificate_score_must_match_evidence():
    ai = _ai(certificates=[AICertificate(name="IELTS", min_score="7.0", is_mandatory=True, evidence="IELTS 6.5 trở lên")])
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(ai))
    assert parsed.certificates[0]["min_score"] is None
    assert any("IELTS" in w and "không khớp" in w for w in parsed.warnings)


async def test_certificate_not_duplicated_as_skill():
    ai = _ai(skills=[*_ai().skills, AISkill(name="IELTS", is_mandatory=True, evidence="IELTS 6.5 trở lên")])
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(ai))
    assert "IELTS" not in parsed.mandatory_skills


async def test_salary_and_benefits_come_from_rules_not_ai():
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(_ai()))
    assert parsed.min_salary == 40_000_000
    assert parsed.max_salary == 60_000_000
    assert any("Tiếng Anh" in b for b in parsed.benefits)
    assert "salary_quote" not in AIJDExtraction.model_fields
    assert "benefits" not in AIJDExtraction.model_fields


async def test_ungrounded_skill_and_quote_are_rejected():
    ai = _ai(
        skills=[
            AISkill(name="Python", is_mandatory=True, evidence="Thành thạo Python"),
            AISkill(name="Rust", is_mandatory=True, evidence="Thành thạo Rust và Go"),
        ],
        experience_quote="Yêu cầu 10 năm kinh nghiệm quản lý",  # không có trong JD
    )
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(ai))
    assert parsed.mandatory_skills == ["Python"]
    assert any("Rust" in w for w in parsed.warnings)
    assert parsed.experience_years_min != 10


async def test_ai_ambiguities_become_warnings():
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(_ai(ambiguities=["Phòng ban được suy luận từ ngữ cảnh."])))
    assert "AI lưu ý: Phòng ban được suy luận từ ngữ cảnh." in parsed.warnings


async def test_no_experience_required():
    ai = _ai(experience_quote=None, no_experience_required=True)
    parsed = await parse_jd(JD.replace("Tối thiểu 4 năm", "Không yêu cầu"), VOCAB, extractor=_fake(ai))
    assert parsed.experience_years_min == 0.0


async def test_llm_failure_falls_back_to_rule_based():
    async def broken(text, vocabulary):
        raise TimeoutError

    parsed = await parse_jd(JD, VOCAB, extractor=broken)
    assert parsed.parser == RULE_BASED_PARSER
    assert any("Không gọi được AI" in w for w in parsed.warnings)
    assert "Python" in parsed.mandatory_skills
    # Bộ quy tắc vẫn bóc được GPA và chứng chỉ phổ biến.
    assert parsed.min_gpa == 3.0
    assert any(c["name"] == "IELTS" and c["min_score"] == 6.5 for c in parsed.certificates)


async def test_too_short_jd_rejected_before_calling_llm():
    fake = _fake(_ai())
    with pytest.raises(JDParseError):
        await parse_jd("ngắn", VOCAB, extractor=fake)
    assert fake.calls == []


async def test_rule_based_mode_and_missing_key(monkeypatch):
    monkeypatch.setenv("JD_PARSER_MODE", "auto")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-your-key-here")
    get_settings.cache_clear()
    try:
        parsed = await parse_jd(JD, VOCAB)
        assert parsed.parser == RULE_BASED_PARSER
        assert any("OPENAI_API_KEY" in w for w in parsed.warnings)
    finally:
        get_settings.cache_clear()


def test_prompt_renders_placeholders():
    prompt = build_extraction_prompt(VOCAB)
    assert "{{" not in prompt
    assert "PostgreSQL (alias: Postgres)" in prompt
    assert "senior" in prompt


async def test_vague_major_removed_with_note():
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(_ai(majors=["Công nghệ thông tin", "ngành liên quan"])))
    assert parsed.majors == ["Công nghệ thông tin"]
    assert any("ngành liên quan" in w for w in parsed.warnings)


async def test_certificate_missed_by_ai_is_added_from_rules():
    ai = _ai(certificates=[AICertificate(name="IELTS", min_score="6.5", is_mandatory=True, evidence="IELTS 6.5 trở lên")])
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(ai))
    certs = {c["name"]: c for c in parsed.certificates}
    assert set(certs) == {"IELTS", "AWS Solutions Architect"}
    assert certs["AWS Solutions Architect"]["is_mandatory"] is False


async def test_certificate_mandatory_decided_by_jd_structure():
    # AI lật bắt buộc/ưu tiên → code chốt theo mục chứa câu căn cứ.
    ai = _ai(
        certificates=[
            AICertificate(name="IELTS", min_score="6.5", is_mandatory=False, evidence="IELTS 6.5 trở lên"),
            AICertificate(
                name="AWS Solutions Architect",
                min_score=None,
                is_mandatory=True,
                evidence="Có chứng chỉ AWS Solutions Architect",
            ),
        ]
    )
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(ai))
    certs = {c["name"]: c["is_mandatory"] for c in parsed.certificates}
    assert certs == {"IELTS": True, "AWS Solutions Architect": False}


async def test_domain_knowledge_grounded_and_classified():
    from src.services.jd_ai_parser import AIDomainItem

    ai = _ai(
        domain_knowledge=[
            AIDomainItem(
                name="Hệ thống thanh toán quy mô lớn",
                is_mandatory=True,
                evidence="Đã tham gia ít nhất 1 dự án hệ thống thanh toán quy mô lớn",
            ),
            AIDomainItem(name="Python", is_mandatory=True, evidence="Thành thạo Python"),  # là kỹ năng → bỏ
            AIDomainItem(name="Nghiệp vụ bảo hiểm", is_mandatory=True, evidence="Hiểu nghiệp vụ bảo hiểm nhân thọ"),
        ]
    )
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(ai))
    assert [d["name"] for d in parsed.domain_knowledge] == ["Hệ thống thanh toán quy mô lớn"]
    assert parsed.domain_knowledge[0]["is_mandatory"] is True
    assert any("Nghiệp vụ bảo hiểm" in w for w in parsed.warnings)


# -----------------------------------------------------------------------------
# RAG thư viện JD chuẩn — chỉ GỢI Ý (advisory), không điền hộ tiêu chí
# -----------------------------------------------------------------------------


def _standard_match(*, similarity: float = 0.82, mode: str = "pgvector"):
    from src.services.jd_rag_service import StandardJDMatch

    return StandardJDMatch(
        slug="backend-python-senior",
        title="Senior Backend Engineer (Python)",
        role_family="backend",
        level="senior",
        domain="general",
        summary="",
        similarity=similarity,
        retrieval_mode=mode,
        mandatory_skills=["Python", "PostgreSQL", "Docker", "Redis", "Kafka", "SQL Query Optimization"],
        domain_knowledge=["Thanh toán", "Database Indexing"],
    )


@pytest.fixture
def fake_retrieve(monkeypatch):
    calls: list[dict] = []
    result: dict = {"matches": [_standard_match()]}

    async def retrieve(query, **kwargs):
        calls.append(kwargs)
        return result["matches"]

    monkeypatch.setattr("src.services.jd_rag_service.retrieve_standard_jds", retrieve)
    return calls, result


async def test_rag_suggestions_are_advisory_only(fake_retrieve):
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(_ai()))
    suggestions = [w for w in parsed.warnings if w.startswith("Gợi ý từ JD chuẩn")]
    assert len(suggestions) == 1
    tip = suggestions[0].split("cân nhắc bổ sung", 1)[1]  # chỉ phần danh sách gợi ý (bỏ tên JD mẫu)
    # Mục JD chưa nêu → được gợi ý
    assert "Docker" in tip and "Redis" in tip and "SQL Query Optimization" in tip and "Database Indexing" in tip
    # Mục JD đã có (Python, PostgreSQL, Kafka; "thanh toán" xuất hiện trong JD) → không gợi ý lại
    assert "Python" not in tip and "PostgreSQL" not in tip and "Kafka" not in tip and "Thanh toán" not in tip
    # KHÔNG trộn tiêu chí mẫu vào tiêu chí chấm của đợt
    assert "Docker" not in parsed.mandatory_skills + parsed.preferred_skills
    assert "Redis" not in parsed.mandatory_skills + parsed.preferred_skills
    assert all(d["name"] != "Database Indexing" for d in parsed.domain_knowledge)


async def test_rag_uses_pgvector_when_db_given(fake_retrieve):
    calls, _ = fake_retrieve
    sentinel_db = object()
    await parse_jd(JD, VOCAB, extractor=_fake(_ai()), db=sentinel_db)  # type: ignore[arg-type]
    assert calls[-1]["db"] is sentinel_db and calls[-1]["use_embeddings"] is True

    await parse_jd(JD, VOCAB, extractor=_fake(_ai()))
    assert calls[-1]["db"] is None and calls[-1]["use_embeddings"] is False


async def test_rag_low_vector_similarity_is_ignored(fake_retrieve):
    _, result = fake_retrieve
    result["matches"] = [_standard_match(similarity=0.1)]
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(_ai()), db=object())  # type: ignore[arg-type]
    assert not any(w.startswith("Gợi ý từ JD chuẩn") for w in parsed.warnings)


async def test_rag_failure_never_breaks_parse(monkeypatch):
    async def boom(query, **kwargs):
        raise RuntimeError("pgvector missing")

    monkeypatch.setattr("src.services.jd_rag_service.retrieve_standard_jds", boom)
    parsed = await parse_jd(JD, VOCAB, extractor=_fake(_ai()))
    assert parsed.parser == AI_PARSER
    assert not any(w.startswith("Gợi ý từ JD chuẩn") for w in parsed.warnings)
