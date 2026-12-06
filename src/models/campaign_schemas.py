"""DTO cho API đợt tuyển dụng (UC-02) — camelCase giống src/api/auth.py để frontend dùng thẳng.

Mỗi đợt = 1 dòng job_descriptions; `status` dùng thẳng job_status_enum (draft/published/closed/archived).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from src.models.campaign import JDSourceType, ScoringMode
from src.models.job import EmploymentType, JobLevel, JobStatus


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class ScoringModeInfo(CamelModel):
    mode: ScoringMode
    label: str
    description: str
    weights: dict[str, float]
    experience_is_hard_filter: bool
    focus: list[str]


class CertificateOut(CamelModel):
    name: str
    min_score: float | None = None
    is_mandatory: bool = True
    evidence: str | None = None
    accept_expired: bool = False  # recruiter chấp nhận chứng chỉ đã quá hạn (vd IELTS > 2 năm)


class CertificateIn(CamelModel):
    name: str = Field(min_length=1, max_length=100)
    min_score: float | None = Field(default=None, ge=0, le=1000)
    is_mandatory: bool = True
    accept_expired: bool = False


class DomainKnowledgeOut(CamelModel):
    name: str
    is_mandatory: bool = True
    evidence: str | None = None


class DomainKnowledgeIn(CamelModel):
    name: str = Field(min_length=1, max_length=150)
    is_mandatory: bool = True


class ParsedJDOut(CamelModel):
    """Kết quả parser — dùng cho preview trước khi tạo đợt."""

    title: str | None = None
    department: str | None = None
    location: str | None = None
    level: JobLevel | None = None
    employment_type: EmploymentType = EmploymentType.FULL_TIME
    experience_years_min: float | None = None
    experience_years_max: float | None = None
    min_salary: float | None = None
    max_salary: float | None = None
    currency: str = "VND"
    education_level: str | None = None
    mandatory_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    requirements: list[str] = Field(default_factory=list)
    nice_to_have: list[str] = Field(default_factory=list)
    benefits: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    # Nhóm "Kinh nghiệm & Dự án" + "Học vấn & Chứng chỉ" (tiêu chí chấm Vòng 1)
    experience_field: str | None = None
    project_requirements: list[str] = Field(default_factory=list)
    majors: list[str] = Field(default_factory=list)
    min_gpa: float | None = None
    gpa_scale: float | None = None
    certificates: list[CertificateOut] = Field(default_factory=list)
    domain_knowledge: list[DomainKnowledgeOut] = Field(default_factory=list)
    # Do AI bóc tách (parser = "llm_hybrid_v*"); rule-based thì để trống.
    summary: str | None = None
    domain: str | None = None
    skill_evidence: dict[str, str] = Field(default_factory=dict)
    parser: str | None = None
    ai_model: str | None = None


class JDPreviewResponse(CamelModel):
    source_type: JDSourceType
    filename: str | None = None
    text_length: int
    raw_text: str
    parsed: ParsedJDOut


class JobDescriptionOut(CamelModel):
    id: str
    code: str
    title: str
    department: str
    level: JobLevel
    employment_type: EmploymentType
    location: str | None = None
    min_salary: float | None = None
    max_salary: float | None = None
    currency: str
    experience_years_min: float
    experience_years_max: float | None = None
    education_level: str | None = None
    raw_text: str
    weights: dict[str, float]
    experience_is_hard_filter: bool = True
    mandatory_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    requirements: list[str] = Field(default_factory=list)
    nice_to_have: list[str] = Field(default_factory=list)
    benefits: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    # Nhóm "Kinh nghiệm & Dự án" + "Học vấn & Chứng chỉ" (tiêu chí chấm Vòng 1)
    experience_field: str | None = None
    project_requirements: list[str] = Field(default_factory=list)
    majors: list[str] = Field(default_factory=list)
    min_gpa: float | None = None
    gpa_scale: float | None = None
    certificates: list[CertificateOut] = Field(default_factory=list)
    domain_knowledge: list[DomainKnowledgeOut] = Field(default_factory=list)
    # Do AI bóc tách (parser = "llm_hybrid_v*"); rule-based thì để trống.
    summary: str | None = None
    domain: str | None = None
    skill_evidence: dict[str, str] = Field(default_factory=dict)
    parser: str | None = None
    ai_model: str | None = None
    edited_by_recruiter: bool = False


class CampaignSummary(CamelModel):
    id: str
    code: str
    name: str
    department: str
    scoring_mode: ScoringMode
    status: JobStatus
    start_date: date | None = None
    end_date: date | None = None
    jd_source_type: JDSourceType
    jd_source_filename: str | None = None
    mandatory_skill_count: int = 0
    created_by_id: str | None = None
    created_by_name: str | None = None
    created_at: datetime
    updated_at: datetime


class CampaignDetail(CampaignSummary):
    description: str | None = None
    screening_count: int = 0
    is_locked: bool = False
    job: JobDescriptionOut


class CampaignListResponse(CamelModel):
    items: list[CampaignSummary]
    total: int
    page: int
    size: int


class JDCriteriaUpdate(CamelModel):
    """Recruiter chỉnh lại kết quả parser (HITL) trước khi mở đợt."""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    department: str | None = Field(default=None, min_length=1, max_length=100)
    location: str | None = Field(default=None, max_length=100)
    level: JobLevel | None = None
    employment_type: EmploymentType | None = None
    experience_years_min: float | None = Field(default=None, ge=0, le=40)
    experience_years_max: float | None = Field(default=None, ge=0, le=40)
    education_level: str | None = Field(default=None, max_length=100)
    summary: str | None = Field(default=None, max_length=1000)
    domain: str | None = Field(default=None, max_length=100)
    experience_field: str | None = Field(default=None, max_length=100)
    project_requirements: list[str] | None = Field(default=None, max_length=20)
    majors: list[str] | None = Field(default=None, max_length=20)
    min_gpa: float | None = Field(default=None, gt=0, le=100)
    gpa_scale: float | None = Field(default=None, gt=0, le=100)
    certificates: list[CertificateIn] | None = Field(default=None, max_length=20)
    domain_knowledge: list[DomainKnowledgeIn] | None = Field(default=None, max_length=20)
    min_salary: float | None = Field(default=None, ge=0)
    max_salary: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=10)
    mandatory_skills: list[str] | None = Field(default=None, max_length=100)
    preferred_skills: list[str] | None = Field(default=None, max_length=100)
    # Các mục văn bản đã bóc tách — mỗi phần tử là 1 dòng
    responsibilities: list[str] | None = Field(default=None, max_length=200)
    requirements: list[str] | None = Field(default=None, max_length=200)
    nice_to_have: list[str] | None = Field(default=None, max_length=200)
    benefits: list[str] | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _check_ranges(self) -> JDCriteriaUpdate:
        if (
            self.experience_years_min is not None
            and self.experience_years_max is not None
            and self.experience_years_max < self.experience_years_min
        ):
            raise ValueError("experienceYearsMax phải >= experienceYearsMin")
        if self.min_salary is not None and self.max_salary is not None and self.max_salary < self.min_salary:
            raise ValueError("maxSalary phải >= minSalary")
        if self.min_gpa is not None and self.gpa_scale is not None and self.min_gpa > self.gpa_scale:
            raise ValueError("minGpa phải <= gpaScale")
        return self


class CampaignUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=5000)
    scoring_mode: ScoringMode | None = None
    status: JobStatus | None = None
    department: str | None = Field(default=None, min_length=1, max_length=100)
    start_date: date | None = None
    end_date: date | None = None
    jd: JDCriteriaUpdate | None = None

    @model_validator(mode="after")
    def _check_dates(self) -> CampaignUpdate:
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("endDate phải sau hoặc bằng startDate")
        return self


def criteria_list(criteria: dict[str, Any], key: str) -> list[str]:
    value = criteria.get(key) or []
    return [str(v) for v in value] if isinstance(value, list) else []
