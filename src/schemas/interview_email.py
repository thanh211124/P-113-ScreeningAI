"""Pydantic schemas for Interview Slots, Email Drafts (Outbox) & Email Templates."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class ValidationIssueOut(CamelModel):
    code: str
    level: Literal["ERROR", "WARNING", "INFO"]
    message: str
    field: str
    requires_ack: bool = False


class InterviewSlotCreate(CamelModel):
    round_name: Literal["round1", "round2", "final"] = "round1"
    start_utc: datetime
    end_utc: datetime
    tz: str = "Asia/Ho_Chi_Minh"
    mode: Literal["online", "offline"] = "online"
    location_or_link: str = Field(min_length=1, max_length=500)
    room_name: str | None = Field(default=None, max_length=120)
    interviewer_ids: list[str] = Field(default_factory=list)
    interviewer_names: list[str] = Field(min_length=1)

    @field_validator("start_utc", "end_utc")
    @classmethod
    def _require_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Thời gian phỏng vấn phải kèm múi giờ (ISO-8601).")
        return value

    @field_validator("tz")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        cleaned = value.strip()
        try:
            ZoneInfo(cleaned)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Múi giờ không hợp lệ: {value}") from exc
        return cleaned

    @field_validator("location_or_link")
    @classmethod
    def _validate_location_or_link(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Vui lòng nhập link họp hoặc địa chỉ phòng họp.")
        return cleaned

    @field_validator("interviewer_names")
    @classmethod
    def _validate_interviewer_names(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if item and item.strip()]
        if not cleaned:
            raise ValueError("Vui lòng nhập ít nhất một người phỏng vấn.")
        return cleaned

    @model_validator(mode="after")
    def _validate_time_order(self) -> InterviewSlotCreate:
        if self.end_utc <= self.start_utc:
            raise ValueError("Giờ kết thúc phải sau giờ bắt đầu.")
        return self


class InterviewSlotOut(CamelModel):
    id: str
    screening_id: str
    round_name: str
    start_utc: datetime
    end_utc: datetime
    tz: str
    mode: Literal["online", "offline"]
    location_or_link: str
    room_name: str | None = None
    interviewer_ids: list[str]
    interviewer_names: list[str]
    ics_uid: str
    ics_sequence: int
    status: str


class EmailTemplateOut(CamelModel):
    id: str
    code: str
    name: str
    round: str
    mode: str
    locale: str
    subject_tpl: str
    body_tpl: str
    scope: str
    owner_id: str | None = None
    owner_name: str | None = None
    version: int
    parent_template_id: str | None = None
    status: str
    recommended: bool = False
    is_system: bool = False


class EmailTemplatePreviewOut(CamelModel):
    template_id: str
    subject: str
    body_text: str
    body_html: str
    issues: list[ValidationIssueOut]


class EmailDraftCreate(CamelModel):
    template_id: str | None = None
    cc_emails: list[str] = Field(default_factory=list)


class EmailDraftPatch(CamelModel):
    version: int = Field(ge=1)
    subject_tpl: str | None = Field(default=None, max_length=500)
    body_tpl: str | None = None
    override_reason: str | None = Field(default=None, max_length=1000)
    cc_emails: list[str] | None = None
    selected_candidate_email: str | None = None


class ApplyTemplateRequest(CamelModel):
    template_id: str
    mode: Literal["replace_all", "subject_only"] = "replace_all"
    version: int = Field(ge=1)


class UndoTemplateRequest(CamelModel):
    version: int = Field(ge=1)


class SaveAsTemplateRequest(CamelModel):
    name: str = Field(min_length=2, max_length=200)
    round: str = "round1"
    mode: Literal["online", "offline"] = "online"
    locale: Literal["vi", "en"] = "vi"
    scope: Literal["personal", "team"] = "personal"


class InterviewerOptionOut(CamelModel):
    id: str
    full_name: str
    role: str
    department: str | None = None
    email: str


class EmailTemplateCreateRequest(CamelModel):
    name: str = Field(min_length=2, max_length=200)
    round: str = "round1"
    mode: Literal["online", "offline"] = "online"
    locale: Literal["vi", "en"] = "vi"
    scope: Literal["personal", "team"] = "personal"
    subject_tpl: str = Field(min_length=2, max_length=500)
    body_tpl: str = Field(min_length=5)


class EmailTemplateReviewRequest(CamelModel):
    decision: Literal["approve", "reject"]
    reason: str | None = Field(default=None, max_length=500)


class DetectedVarOut(CamelModel):
    original: str
    variable: str


class DetectedPiiOut(CamelModel):
    kind: Literal["email", "phone"]
    value: str
    suggested_var: str


class TemplateUploadParseOut(CamelModel):
    filename: str
    file_size: int
    subject_tpl: str
    body_tpl: str
    detected_vars: list[DetectedVarOut] = Field(default_factory=list)
    detected_pii: list[DetectedPiiOut] = Field(default_factory=list)


class SendDraftRequest(CamelModel):
    version: int = Field(ge=1)
    acknowledged_issue_codes: list[str] = Field(default_factory=list)
    override_reason: str | None = Field(default=None, max_length=1000)


class ResolveUnknownRequest(CamelModel):
    outcome: Literal["SENT", "RESET_TO_DRAFT"]
    note: str = Field(min_length=3, max_length=1000)


class EmailDraftOut(CamelModel):
    id: str
    candidate_id: str
    screening_id: str
    interview_id: str
    source_template_id: str | None = None
    source_template_version: int
    latest_template_version: int | None = None
    subject_tpl: str
    body_tpl: str
    rendered_subject: str
    rendered_body_text: str
    rendered_body_html: str
    version: int
    status: Literal["draft", "sending", "sent", "failed", "unknown"]
    issues: list[ValidationIssueOut]
    can_send: bool
    has_undo: bool
    masked_to_email: str
    candidate_name: str
    formatted_time_range: str
    formatted_deadline: str | None = None
    cc_emails: list[str]
    override_reason: str | None = None
    slot: InterviewSlotOut
    last_send_error: str | None = None
    sent_at: datetime | None = None


class EmailSendResultOut(CamelModel):
    draft_id: str
    status: Literal["sent", "failed", "unknown"]
    idempotency_key: str
    provider_message_id: str | None = None
    sent_at: datetime | None = None
    error: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class StatelessSendRequest(CamelModel):
    screening_id: str
    round_name: Literal["round1", "round2", "final"] = "round1"
    start_utc: datetime
    end_utc: datetime
    tz: str = "Asia/Ho_Chi_Minh"
    mode: Literal["online", "offline"] = "offline"
    location_or_link: str = Field(min_length=1, max_length=500)
    interviewer_names: list[str] = Field(default_factory=list)
    subject: str = Field(min_length=1, max_length=500)
    body_text: str = Field(min_length=1)
    cc_emails: list[str] = Field(default_factory=list)
    to_email: str | None = None
    position_title: str | None = None
    override_candidate_email: str | None = None
    test_to_self: bool = False
