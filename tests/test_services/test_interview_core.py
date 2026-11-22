import base64
from datetime import date
from types import SimpleNamespace

import pytest
import httpx
from openai import APIStatusError

from src.interview_config import get_interview_settings
from src.schemas.interview import CompensationInput, PlanContent
from src.services.compensation_calculator import calculate_compensation, policy_for, progressive_tax
from src.services.interview_context import build_interview_context, validate_grounding
from src.services.interview_errors import InterviewError
from src.services.interview_jobs import generation_error_code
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
    with pytest.raises(InterviewError):
        validate_grounding(content, context)
    content = make_plan(context)
    content.notes = "Email: fixture@example.test"
    with pytest.raises(InterviewError):
        validate_grounding(content, context)


def test_interview_context_redacts_candidate_name_from_legacy_anonymized_cv():
    screening = SimpleNamespace(
        id="screening-fixture",
        candidate=SimpleNamespace(full_name="Nguyễn Văn A"),
        resume=SimpleNamespace(anonymized_text="Nguyễn Văn A làm Python. Nguyen Van A phụ trách SQL."),
        score_breakdown={}, flags={},
    )
    job = SimpleNamespace(title="Kỹ sư phần mềm", raw_text="Yêu cầu Python và SQL", parsed_criteria={})
    context = build_interview_context(screening, job)
    assert "Nguyễn Văn A" not in context["cv"]
    assert "Nguyen Van A" not in context["cv"]
    assert "Python" in context["cv"]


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
