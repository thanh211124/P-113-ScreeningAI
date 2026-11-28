"""Explicit, owner-scoped interview preferences."""

from __future__ import annotations

import re
import unicodedata
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.guardrails import BANNED_INPUT_PATTERNS
from src.models.interview import ManagerPreference
from src.models.user import User
from src.schemas.interview import ManagerPreferenceInput
from src.services.interview_context import PII_PATTERN
from src.services.interview_errors import InterviewError

PREFERENCE_KEY = "interview_priorities"
BLOCKED_TERMS = (
    "age", "tuoi", "gender", "gioi tinh", "sex", "male", "female", "nam gioi", "nu gioi",
    "marital", "hon nhan", "ket hon", "race", "ethnicity", "dan toc", "religion", "ton giao",
    "hometown", "que quan", "region", "vung mien", "university tier", "truong top",
    "prestigious school", "ngoai hinh", "appearance", "disability", "khuyet tat",
)


def validate_fair_preference(payload: ManagerPreferenceInput) -> None:
    content = " ".join([*payload.priority_topics, payload.interview_style, payload.evaluation_focus])
    if PII_PATTERN.search(content) or any(pattern.search(content) for _, pattern in BANNED_INPUT_PATTERNS):
        raise InterviewError(422, "PREFERENCE_INVALID", "Tiêu chí không được chứa thông tin liên hệ hoặc chỉ dẫn cho AI.")
    folded = unicodedata.normalize("NFKD", content.casefold().replace("đ", "d"))
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    if any(re.search(rf"(?<!\w){re.escape(term)}(?!\w)", folded) for term in BLOCKED_TERMS):
        raise InterviewError(422, "PREFERENCE_BIAS_REJECTED", "Tiêu chí chỉ được dựa trên năng lực, kinh nghiệm và phương pháp làm việc.")


async def get_preference(db: AsyncSession, manager_id: uuid.UUID | None, department: str) -> ManagerPreference | None:
    if manager_id is None:
        return None
    return (await db.scalars(select(ManagerPreference).where(
        ManagerPreference.manager_id == manager_id,
        ManagerPreference.department == department,
        ManagerPreference.preference_key == PREFERENCE_KEY,
    ).order_by(ManagerPreference.updated_at.desc(), ManagerPreference.id.desc()).limit(1))).first()


async def save_preference(db: AsyncSession, manager: User, department: str, payload: ManagerPreferenceInput) -> ManagerPreference:
    validate_fair_preference(payload)
    # Serialize concurrent writes for the same owner, including the first insert.
    await db.execute(select(User.id).where(User.id == manager.id).with_for_update())
    row = await get_preference(db, manager.id, department)
    if row is None:
        row = ManagerPreference(manager_id=manager.id, department=department, preference_key=PREFERENCE_KEY)
        db.add(row)
    row.preference_value = payload.model_dump(mode="json", by_alias=True)
    await db.flush()
    return row


def preference_out(row: ManagerPreference | None, department: str) -> dict:
    value = row.preference_value if row else {}
    return {"department": department, "priorityTopics": value.get("priorityTopics", []),
            "interviewStyle": value.get("interviewStyle", ""), "evaluationFocus": value.get("evaluationFocus", "")}


async def build_context(db: AsyncSession, screening, campaign) -> dict:
    from src.services.interview_context import build_interview_context

    context = build_interview_context(screening, campaign)
    row = await get_preference(db, screening.reviewed_by_id, campaign.department)
    if row:
        preference = preference_out(row, campaign.department)
        if preference["priorityTopics"] or preference["interviewStyle"] or preference["evaluationFocus"]:
            context["managerPreferences"] = preference
    return context
