"""Wire contracts and structured LLM output for the interview workspace."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel


class WireModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class AgendaBlock(WireModel):
    title: str = Field(min_length=1, max_length=200)
    duration_minutes: int = Field(ge=1, le=180)


class EvaluationRubric(WireModel):
    poor: str = Field(min_length=3, max_length=2000)
    acceptable: str = Field(min_length=3, max_length=2000)
    excellent: str = Field(min_length=3, max_length=2000)


QuestionDifficulty = Literal["easy", "medium", "hard"]
PlanDifficultyMode = Literal["progressive", "easy", "medium", "hard"]


class InterviewQuestionIn(WireModel):
    id: UUID | None = None
    category: Literal[
        "technical_depth",
        "missing_skill",
        "timeline_verification",
        "document_clarification",
        "project_probe",
        "compensation_expectation",
        "open_ended",
    ]
    difficulty: QuestionDifficulty | None = None
    question_text: str = Field(min_length=10, max_length=3000)
    rationale: str = Field(min_length=5, max_length=2000)
    target_skill_or_gap: str = Field(min_length=1, max_length=100)
    context_citation: str | None = Field(default=None, max_length=3000)
    citation_source: Literal["cv", "jd", "none"] = "none"
    evaluation_rubric: EvaluationRubric
    order_index: int = Field(ge=0, le=7)


class PlanContent(WireModel):
    duration_minutes: int = Field(default=45, ge=15, le=180)
    agenda: list[AgendaBlock] = Field(min_length=1, max_length=12)
    notes: str = Field(default="", max_length=5000)
    questions: list[InterviewQuestionIn] = Field(min_length=5, max_length=8)

    @model_validator(mode="after")
    def validate_plan(self):
        if sum(b.duration_minutes for b in self.agenda) != self.duration_minutes:
            raise ValueError("Tổng thời lượng agenda phải bằng thời lượng phỏng vấn.")
        if sorted(q.order_index for q in self.questions) != list(range(len(self.questions))):
            raise ValueError("Thứ tự câu hỏi phải liên tục từ 0.")
        texts = [" ".join(q.question_text.casefold().split()) for q in self.questions]
        if len(texts) != len(set(texts)):
            raise ValueError("Không được lặp câu hỏi.")
        return self


class PlanEdit(PlanContent):
    expected_version: int = Field(ge=0)


class ManagerPreferenceInput(WireModel):
    priority_topics: list[str] = Field(default_factory=list, max_length=8)
    interview_style: str = Field(default="", max_length=500)
    evaluation_focus: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def clean_topics(self):
        topics = [topic.strip() for topic in self.priority_topics]
        if any(not topic or len(topic) > 100 for topic in topics):
            raise ValueError("Mỗi chủ đề phải có 1–100 ký tự.")
        if len({topic.casefold() for topic in topics}) != len(topics):
            raise ValueError("Chủ đề ưu tiên không được trùng nhau.")
        self.priority_topics = topics
        self.interview_style = self.interview_style.strip()
        self.evaluation_focus = self.evaluation_focus.strip()
        return self


class GenerateRequest(WireModel):
    mode: Literal["initial", "retry", "regenerate"] = "initial"
    difficulty: PlanDifficultyMode = "progressive"
    expected_version: int = Field(default=0, ge=0)
    request_key: UUID


class ActivateRequest(WireModel):
    draft_revision_id: UUID
    expected_version: int = Field(ge=0)


class RevealRequest(WireModel):
    reason: Literal["interview_contact", "interview_preparation"] = "interview_contact"


class ExportRequest(WireModel):
    format: Literal["pdf", "md"]
    expected_version: int = Field(ge=1)
    include_pii: bool = False
    reason: Literal["interview_export"] | None = None
    calculation_id: UUID | None = None
    questions_only: bool = False

    @model_validator(mode="after")
    def check_reason(self):
        if self.include_pii and self.reason is None:
            raise ValueError("Cần mục đích mở PII khi xuất thông tin liên hệ.")
        if self.questions_only and (self.format != "pdf" or self.include_pii or self.calculation_id):
            raise ValueError("PDF câu hỏi không kèm thông tin liên hệ hoặc bản tính đãi ngộ.")
        return self


class CompensationInput(WireModel):
    direction: Literal["gross_to_net", "net_to_gross"] = "gross_to_net"
    amount: Decimal = Field(ge=0, le=Decimal("1000000000000"), decimal_places=2)
    insurance_salary: Decimal = Field(ge=0, le=Decimal("1000000000000"), decimal_places=2)
    region: int = Field(ge=1, le=4)
    dependents: int = Field(default=0, ge=0, le=50)
    calculation_date: date
    policy_id: str = "vn-resident-2026"
    currency: Literal["VND"] = "VND"
    period: Literal["monthly"] = "monthly"
    tax_residence: Literal["resident"] = "resident"
    employment_type: Literal["employment_contract"] = "employment_contract"
