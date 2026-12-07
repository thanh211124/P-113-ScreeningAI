import base64
from datetime import date
from types import SimpleNamespace

import httpx
import pytest
from openai import APIStatusError

from src.interview_config import get_interview_settings
from src.schemas.interview import CompensationInput, ExportRequest, PlanContent
from src.services.compensation_calculator import calculate_compensation, policy_for, progressive_tax
from src.services.interview_context import build_grounding_sources, build_interview_context, validate_grounding
from src.services.interview_errors import InterviewError
from src.services.interview_export import export_markdown, question_pdf_disposition, render_pdf
from src.services.interview_jobs import encode_job_mode, generation_error_code, parse_job_difficulty
from src.services.pii_vault import decrypt_payload, encrypt_payload


@pytest.fixture
def keyring(monkeypatch):
    monkeypatch.setenv("INTERVIEW_KEYS_JSON", '{"v1":"' + base64.b64encode(b"x" * 32).decode() + '"}')
    get_interview_settings.cache_clear()
    yield
    get_interview_settings.cache_clear()


def test_authenticated_vault_entity_binding_tamper_and_random_nonce(keyring):
    payload = {"full_name": "Ứng viên kiểm thử", "email": "fixture@example.test"}
    first, second = encrypt_payload("candidate:A", payload), encrypt_payload("candidate:A", payload)
    assert first["nonce"] != second["nonce"]
    assert "Ứng viên" not in str(first)
    assert decrypt_payload("candidate:A", first) == payload
    with pytest.raises(InterviewError):
        decrypt_payload("candidate:B", first)
    tampered = {**first, "ciphertext": base64.b64encode(b"tampered").decode()}
    with pytest.raises(InterviewError):
        decrypt_payload("candidate:A", tampered)


def test_missing_key_fails_closed(monkeypatch):
    monkeypatch.setenv("INTERVIEW_KEYS_JSON", "{}")
    get_interview_settings.cache_clear()
    with pytest.raises(InterviewError, match="khóa"):
        encrypt_payload("candidate:A", {})
    get_interview_settings.cache_clear()


def data(**overrides):
    return CompensationInput(amount="30000000", insuranceSalary="10000000", region=1,
                              calculationDate="2026-11-22", **overrides)


def test_gross_net_golden_and_reverse_snapshot():
    result = calculate_compensation(data())
    assert result["employeeInsurance"]["total"] == "1050000"
    assert result["taxableIncome"] == "13450000"
    assert result["pit"] == "845000"
    assert result["net"] == "28105000"
    assert result["employerTotalCost"] == "32150000"
    reverse = CompensationInput(amount=result["net"], direction="net_to_gross", insuranceSalary="10000000",
                                 region=1, calculationDate="2026-11-22")
    inverted = calculate_compensation(reverse)
    assert abs(int(inverted["gross"]) - 30000000) <= 1
    assert abs(int(inverted["residual"])) <= 1
    assert result["budgetStatus"] == "unknown"
    assert result["budgetDelta"] is None


@pytest.mark.parametrize("taxable, expected", [("10000000", "500000"), ("30000000", "2500000"),
                                               ("60000000", "8500000"), ("100000000", "20500000"),
                                               ("100000020", "20500007")])
def test_progressive_boundaries(taxable, expected):
    from decimal import Decimal

    assert str(progressive_tax(Decimal(taxable))[0]) == expected


def test_insurance_caps_dependents_budget_and_policy_dates():
    high = CompensationInput(amount="200000000", insuranceSalary="200000000", region=1, dependents=2, calculationDate="2026-11-22")
    result = calculate_compensation(high, budget_max=150000000)
    assert result["employeeInsurance"]["social"] == "4048000"
    assert result["employeeInsurance"]["health"] == "759000"
    assert result["employeeInsurance"]["unemployment"] == "1062000"
    assert result["deductions"] == "27900000"
    assert result["budgetStatus"] == "over"
    assert policy_for(date(2026, 1, 1))["insuranceCap"] == "46800000"
    with pytest.raises(InterviewError):
        policy_for(date(2027, 1, 1))


def make_plan(context):
    questions = []
    for index, category in enumerate(["technical_depth", "missing_skill", "project_probe", "timeline_verification", "compensation_expectation"]):
        questions.append({"category": category, "questionText": f"Câu hỏi thực tế số {index}: bạn sẽ phân tích vấn đề như thế nào?",
                          "rationale": "Làm rõ bằng chứng của hồ sơ.", "targetSkillOrGap": "Python",
                          "contextCitation": None if index == 4 else context["jd" if index == 1 else "cv"],
                          "citationSource": "none" if index == 4 else "jd" if index == 1 else "cv",
                          "evaluationRubric": {"poor": "Chưa giải thích được", "acceptable": "Giải thích được cách làm", "excellent": "Phân tích được trade-off"},
                          "orderIndex": index})
    return PlanContent.model_validate({"durationMinutes": 45, "agenda": [{"title": "Trao đổi chuyên môn", "durationMinutes": 45}], "questions": questions})


def test_grounding_catches_fake_evidence_and_identifiers():
    context = {"jd": "Yêu cầu Python và SQL", "cv": "Dự án xử lý dữ liệu bằng Python", "missingSkills": ["SQL"], "warnings": []}
    content = make_plan(context)
    validate_grounding(content, context)
    content.questions[0].context_citation = "Năng lực không có trong CV"
    with pytest.raises(InterviewError, match="Câu 1:.*CV"):
        validate_grounding(content, context)
    content = make_plan(context)
    content.questions[0].citation_source = "none"
    content.questions[0].context_citation = "Trích dẫn bất kỳ"
    with pytest.raises(InterviewError, match="Câu 1:.*Không cần"):
        validate_grounding(content, context)
    content = make_plan(context)
    content.questions[0].context_citation = "Yêu cầu Python và SQL"
    content.questions[0].citation_source = "cv"
    with pytest.raises(InterviewError, match="đổi nguồn sang JD"):
        validate_grounding(content, context)
    content = make_plan(context)
    content.notes = "Email: fixture@example.test"
    with pytest.raises(InterviewError):
        validate_grounding(content, context)


def test_manual_edit_allows_open_ended_question_while_still_blocking_fake_citations():
    context = {"jd": "Yêu cầu Python và SQL", "cv": "Dự án xử lý dữ liệu bằng Python", "missingSkills": ["SQL"], "warnings": []}
    content = make_plan(context)
    extra = content.questions[0].model_copy(update={
        "category": "open_ended",
        "question_text": "Bạn mong đợi môi trường làm việc và cách phối hợp trong nhóm như thế nào?",
        "rationale": "Đánh giá mức độ phù hợp văn hóa đội ngũ.",
        "target_skill_or_gap": "Văn hóa làm việc",
        "context_citation": None,
        "citation_source": "none",
        "order_index": 5,
    })
    content.questions.append(extra)
    # Strict AI mode rejects ungrounded open-ended questions
    with pytest.raises(InterviewError, match="Câu 6:"):
        validate_grounding(content, context)
    # Manual HR mode allows open-ended question without citation
    validate_grounding(content, context, allow_ungrounded_manual=True)
    # Manual HR mode still blocks missing citation when CV/JD source is selected
    content.questions[5].citation_source = "cv"
    with pytest.raises(InterviewError, match="Câu 6:.*CV"):
        validate_grounding(content, context, allow_ungrounded_manual=True)
    # Manual HR mode still blocks fabricated citation
    content.questions[5].context_citation = "5 năm Kubernetes tại Google"
    with pytest.raises(InterviewError, match="Câu 6:.*CV"):
        validate_grounding(content, context, allow_ungrounded_manual=True)


def test_build_grounding_sources_returns_verbatim_quotes_that_pass_validation():
    context = {
        "cv": "- Phát triển hệ thống xử lý dữ liệu bằng Python và FastAPI\n- Tối ưu truy vấn PostgreSQL cho báo cáo",
        "jd": "Job Title: Backend Engineer\nMandatory Skills: Python, SQL\n- Thiết kế REST API hiệu năng cao",
        "verifiedQuotes": ["Phát triển hệ thống xử lý dữ liệu bằng Python và FastAPI"],
        "missingSkills": ["SQL"],
        "warnings": [],
    }
    sources = build_grounding_sources(context)
    assert sources["cvQuotes"][0] == "Phát triển hệ thống xử lý dữ liệu bằng Python và FastAPI"
    assert any("Thiết kế REST API hiệu năng cao" in q for q in sources["jdQuotes"])
    content = make_plan(context)
    content.questions[0].context_citation = sources["cvQuotes"][0]
    content.questions[0].citation_source = "cv"
    content.questions[1].context_citation = sources["jdQuotes"][0]
    content.questions[1].citation_source = "jd"
    validate_grounding(content, context, allow_ungrounded_manual=True)


def test_interview_context_redacts_candidate_name_from_legacy_anonymized_cv():
    screening = SimpleNamespace(
        id="screening-fixture",
        candidate=SimpleNamespace(full_name="Nguyễn Văn A"),
        resume=SimpleNamespace(anonymized_text="Nguyễn Văn A làm Python. Nguyen Van A phụ trách SQL."),
        score_breakdown={}, flags={},
    )
    job = SimpleNamespace(title="Kỹ sư phần mềm", raw_text="Yêu cầu Python và SQL", parsed_criteria={},
                          department=None, education_level=None, experience_years_min=None)
    context = build_interview_context(screening, job)
    assert "Nguyễn Văn A" not in context["cv"]
    assert "Nguyen Van A" not in context["cv"]
    assert "Python" in context["cv"]


def test_interview_context_prioritizes_mandatory_gaps_and_keeps_jd_evidence():
    screening = SimpleNamespace(
        id="screening-fixture",
        candidate=SimpleNamespace(full_name="Ứng viên A"),
        resume=SimpleNamespace(anonymized_text="Đã triển khai API Python cho dự án dữ liệu."),
        score_breakdown={"missing_mandatory_skills": ["SQL", "Docker"]}, flags={},
    )
    job = SimpleNamespace(
        title="Data Engineer", raw_text="Vị trí xử lý dữ liệu với Python.", department=None,
        education_level=None, experience_years_min=None,
        parsed_criteria={"mandatory_skills": ["SQL", "Python"], "project_requirements": ["Thiết kế pipeline dữ liệu"]},
    )
    context = build_interview_context(screening, job)
    assert context["priorityGaps"] == ["SQL"]
    assert context["mandatorySkills"] == ["SQL", "Python"]
    assert "Vị trí xử lý dữ liệu" in context["jd"]
    assert "Mandatory Skills: SQL, Python" in context["jd"]
    assert "Thiết kế pipeline dữ liệu" in context["jd"]


def test_priority_gap_question_must_name_gap_and_cite_jd():
    context = {"jd": "Yêu cầu Python và SQL", "cv": "Dự án xử lý dữ liệu bằng Python",
               "missingSkills": ["SQL"], "priorityGaps": ["SQL"], "warnings": []}
    content = make_plan(context)
    content.questions[1].target_skill_or_gap = "SQL"
    validate_grounding(content, context)
    content.questions[1].target_skill_or_gap = "Python"
    with pytest.raises(InterviewError, match="kỹ năng bắt buộc"):
        validate_grounding(content, context)
    content.questions[1].target_skill_or_gap = "SQL"
    content.questions[1].citation_source = "cv"
    with pytest.raises(InterviewError):
        validate_grounding(content, context)


def test_plan_rejects_question_set_without_enough_job_critical_probes():
    context = {"jd": "Yêu cầu Python và SQL", "cv": "Dự án xử lý dữ liệu bằng Python",
               "missingSkills": ["SQL"], "warnings": []}
    content = make_plan(context)
    content.questions[0].category = "document_clarification"
    with pytest.raises(InterviewError, match="Phần lớn câu hỏi"):
        validate_grounding(content, context)


def test_questions_pdf_uses_saved_questions_without_contact_or_compensation():
    context = {"jd": "Yêu cầu Python và SQL", "cv": "Dự án xử lý dữ liệu bằng Python",
               "missingSkills": ["SQL"], "warnings": []}
    payload = make_plan(context).model_dump(mode="json", by_alias=True)
    questions = export_markdown("CAND-TEST", "Data Engineer", payload, 2,
                                contact={"full_name": "Tên riêng tư"},
                                calculation={"policy": {"version": "private"}}, questions_only=True)
    full_sheet = export_markdown("CAND-TEST", "Data Engineer", payload, 2)
    assert "# Bộ câu hỏi phỏng vấn" in questions
    assert "Câu hỏi thực tế số 0" in questions
    assert "**Trọng tâm:** Python" in questions
    assert "- Chưa đạt:" in questions
    assert "## Kế hoạch" not in questions
    assert "Tên riêng tư" not in questions
    assert "Bản tính đãi ngộ" not in questions
    assert "## Kế hoạch" in full_sheet
    assert render_pdf(questions).startswith(b"%PDF")


def test_questions_pdf_rejects_pii_and_compensation_options():
    request = {"format": "pdf", "expectedVersion": 2, "questionsOnly": True}
    assert ExportRequest.model_validate(request).questions_only is True
    with pytest.raises(ValueError):
        ExportRequest.model_validate({**request, "includePii": True, "reason": "interview_export"})
    with pytest.raises(ValueError):
        ExportRequest.model_validate({**request, "calculationId": "11111111-1111-1111-1111-111111111111"})


def test_questions_pdf_uses_real_candidate_name_and_safe_utf8_filename():
    context = {"jd": "Yêu cầu Python và SQL", "cv": "Dự án xử lý dữ liệu bằng Python",
               "missingSkills": ["SQL"], "warnings": []}
    payload = make_plan(context).model_dump(mode="json", by_alias=True)
    document = export_markdown("Nguyễn Văn A", "Data Engineer", payload, 2, questions_only=True)
    assert "**Ứng viên:** Nguyễn Văn A" in document
    assert "CAND-" not in document
    assert "Thông tin liên hệ" not in document
    disposition = question_pdf_disposition("Nguyễn/Văn A")
    assert 'filename="Nguyen Van A.pdf"' in disposition
    assert "filename*=UTF-8''Nguy%E1%BB%85n%20V%C4%83n%20A.pdf" in disposition
    assert "\r" not in disposition and "\n" not in disposition


def test_payment_required_has_actionable_job_code():
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    response = httpx.Response(402, request=request)
    error = APIStatusError("Payment Required", response=response, body=None)
    assert generation_error_code(error) == "INTERVIEW_LLM_PAYMENT_REQUIRED"


def test_timeout_and_schema_errors_have_distinct_job_codes():
    assert generation_error_code(TimeoutError()) == "INTERVIEW_LLM_TIMEOUT"
    with pytest.raises(Exception) as error:
        PlanContent.model_validate({"questions": []})
    assert generation_error_code(error.value) == "INTERVIEW_PLAN_SCHEMA_INVALID"


@pytest.mark.asyncio
async def test_interview_planner_uses_dedicated_key_over_shared_environment(monkeypatch):
    from src.services import interview_planner

    monkeypatch.setenv("OPENAI_API_KEY", "shared-key")
    monkeypatch.setenv("INTERVIEW_LLM_API_KEY", "interview-key")
    monkeypatch.setenv("INTERVIEW_LLM_BASE_URL", "https://example.test/api/v1")
    monkeypatch.setenv("INTERVIEW_LLM_MODEL", "openrouter/free")
    get_interview_settings.cache_clear()
    context = {"jd": "Yêu cầu Python và SQL", "cv": "Dự án xử lý dữ liệu bằng Python",
               "missingSkills": ["SQL"], "warnings": []}
    captured = {}

    async def create(**kwargs):
        captured["model"] = kwargs["model"]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content=make_plan(context).model_dump_json(by_alias=True),
        ))])

    class FakeClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

    monkeypatch.setattr(interview_planner, "AsyncOpenAI", FakeClient)
    try:
        await interview_planner.generate_interview_plan(context)
    finally:
        get_interview_settings.cache_clear()
    assert captured["api_key"] == "interview-key"
    assert captured["base_url"] == "https://example.test/api/v1"
    assert captured["model"] == "openrouter/free"


@pytest.mark.asyncio
async def test_interview_planner_shortens_generated_question_before_returning(monkeypatch):
    from src.services import interview_planner

    monkeypatch.setenv("INTERVIEW_LLM_API_KEY", "interview-key")
    get_interview_settings.cache_clear()
    context = {"jd": "Yêu cầu Python và SQL", "cv": "Dự án xử lý dữ liệu bằng Python",
               "missingSkills": ["SQL"], "warnings": []}
    concise = make_plan(context)
    verbose = concise.model_copy(deep=True)
    verbose.questions[0].question_text = " ".join(["Hãy mô tả cách bạn xử lý dữ liệu trong dự án"] * 5)
    replies = [verbose.model_dump_json(by_alias=True), concise.model_dump_json(by_alias=True)]
    calls = []

    async def create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=replies.pop(0)))])

    class FakeClient:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

    monkeypatch.setattr(interview_planner, "AsyncOpenAI", FakeClient)
    try:
        result = await interview_planner.generate_interview_plan(context)
    finally:
        get_interview_settings.cache_clear()
    assert len(calls) == 2
    assert "vượt quá 35 từ" in calls[1]["messages"][-1]["content"]
    assert result.questions[0].question_text == concise.questions[0].question_text


@pytest.mark.asyncio
async def test_interview_planner_repairs_schema_before_grounding(monkeypatch):
    from src.services import interview_planner

    monkeypatch.setenv("INTERVIEW_LLM_API_KEY", "interview-key")
    get_interview_settings.cache_clear()
    context = {"jd": "Yêu cầu Python và SQL", "cv": "Dự án xử lý dữ liệu bằng Python",
               "missingSkills": ["SQL"], "warnings": []}
    replies = ['{"questions": []}', make_plan(context).model_dump_json(by_alias=True)]
    calls = []

    async def create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=replies.pop(0)))])

    class FakeClient:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

    monkeypatch.setattr(interview_planner, "AsyncOpenAI", FakeClient)
    try:
        plan = await interview_planner.generate_interview_plan(context)
    finally:
        get_interview_settings.cache_clear()

    assert len(calls) == 2
    assert "đúng schema" in calls[1]["messages"][-1]["content"]
    assert len(plan.questions) == 5


def test_difficulty_mode_parsing_and_plan_sanitizer():
    import json

    from src.schemas.interview import GenerateRequest
    from src.services.interview_planner import _llm_plan_json_schema, _sanitize_raw_plan_json

    assert encode_job_mode("regenerate", "progressive") == "regenerate"
    assert encode_job_mode("regenerate:easy", "hard") == "regenerate:hard"
    assert encode_job_mode("initial", "medium") == "initial:medium"
    assert parse_job_difficulty("regenerate") == "progressive"
    assert parse_job_difficulty("regenerate:easy") == "easy"
    assert parse_job_difficulty("initial:hard") == "hard"
    assert parse_job_difficulty("regenerate:unknown") == "progressive"
    req = GenerateRequest.model_validate({
        "mode": "regenerate",
        "difficulty": "hard",
        "expectedVersion": 2,
        "requestKey": "11111111-1111-1111-1111-111111111111",
    })
    assert req.difficulty == "hard"
    no_warn_enum = _llm_plan_json_schema(include_warning_categories=False)["$defs"]["InterviewQuestionIn"]["properties"]["category"]["enum"]
    assert "open_ended" not in no_warn_enum
    assert "timeline_verification" not in no_warn_enum
    assert "document_clarification" not in no_warn_enum
    with_warn_enum = _llm_plan_json_schema(include_warning_categories=True)["$defs"]["InterviewQuestionIn"]["properties"]["category"]["enum"]
    assert "timeline_verification" in with_warn_enum and "open_ended" not in with_warn_enum
    sanitized = json.loads(_sanitize_raw_plan_json(json.dumps({
        "notes": None,
        "questions": [
            {"category": "technical_depth", "difficulty": "HARD"},
            {"category": "project_probe", "difficulty": "invalid_value"},
            {"category": "compensation_expectation", "targetSkillOrGap": "", "difficulty": "easy"},
        ],
    })))
    assert sanitized["notes"] == ""
    assert sanitized["questions"][0]["difficulty"] == "hard"
    assert sanitized["questions"][1]["difficulty"] is None
    assert sanitized["questions"][2]["difficulty"] is None
    assert sanitized["questions"][2]["targetSkillOrGap"] == "Kỳ vọng đãi ngộ"


def test_context_hash_ignores_preferences_and_keeps_legacy_compatibility():
    import hashlib
    import json

    from src.services.interview_context import context_hash, matches_input_hash

    base_ctx = {"jd": "Yêu cầu Python và SQL", "cv": "Dự án xử lý dữ liệu bằng Python", "missingSkills": ["SQL"]}
    with_pref = {
        **base_ctx,
        "managerPreferences": {"department": "Engineering", "priorityTopics": ["SQL indexing"]},
        "difficulty": "hard",
    }
    assert context_hash(base_ctx) == context_hash(with_pref)
    assert matches_input_hash(context_hash(base_ctx), with_pref)
    # Bản ghi cũ lỡ băm cả managerPreferences vẫn được chấp nhận khi preference chưa đổi
    legacy_hash = hashlib.sha256(
        json.dumps(
            {k: v for k, v in with_pref.items() if k != "difficulty"},
            sort_keys=True,
            ensure_ascii=False,
        ).encode()
    ).hexdigest()
    assert matches_input_hash(legacy_hash, with_pref)
    assert not matches_input_hash("invalid-hash", with_pref)
