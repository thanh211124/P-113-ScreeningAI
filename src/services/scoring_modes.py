"""Cấu hình chế độ chấm điểm (Experienced / OJT) cho đợt tuyển dụng — UC-02.

Vì sao tách file: trọng số là quyết định nghiệp vụ, không phải chi tiết của API.
Downstream (screening agent) đọc `JobDescription.weights` + `parsed_criteria.scoring_mode`
nên mọi đổi mode chỉ cần đi qua `apply_scoring_mode()`.

Giữ nguyên 4 key trọng số của schema gốc (skill/experience/education/domain) để
không phải đổi cột `weights` hay code chấm điểm phía sau.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.models.campaign import ScoringMode


@dataclass(frozen=True)
class ScoringModeProfile:
    mode: ScoringMode
    label: str
    description: str
    weights: dict[str, float]
    # OJT: kinh nghiệm không được dùng làm điều kiện loại cứng.
    experience_is_hard_filter: bool
    focus: list[str] = field(default_factory=list)


SCORING_MODES: dict[ScoringMode, ScoringModeProfile] = {
    ScoringMode.EXPERIENCED: ScoringModeProfile(
        mode=ScoringMode.EXPERIENCED,
        label="Experienced",
        description="Ứng viên đã đi làm: ưu tiên kỹ năng thực chiến và số năm kinh nghiệm liên quan.",
        weights={
            "skill_weight": 0.40,
            "experience_weight": 0.30,
            "education_weight": 0.15,
            "domain_weight": 0.15,
        },
        experience_is_hard_filter=True,
        focus=["Kỹ năng bắt buộc", "Số năm kinh nghiệm", "Kinh nghiệm domain"],
    ),
    ScoringMode.OJT: ScoringModeProfile(
        mode=ScoringMode.OJT,
        label="OJT / Fresher",
        description=(
            "Sinh viên thực tập / mới ra trường: bỏ qua yêu cầu số năm kinh nghiệm, "
            "ưu tiên nền tảng học vấn, kỹ năng nền và dự án cá nhân."
        ),
        weights={
            "skill_weight": 0.40,
            "experience_weight": 0.05,
            "education_weight": 0.30,
            "domain_weight": 0.25,
        },
        experience_is_hard_filter=False,
        focus=["Kỹ năng nền tảng", "Học vấn / GPA", "Dự án cá nhân, hoạt động"],
    ),
}


def get_profile(mode: ScoringMode | str) -> ScoringModeProfile:
    return SCORING_MODES[ScoringMode(mode)]


def apply_scoring_mode(criteria: dict[str, Any], mode: ScoringMode | str) -> tuple[dict[str, Any], dict[str, float]]:
    """Trả về (parsed_criteria mới, weights) đã gắn thông tin mode — không sửa dict đầu vào."""
    profile = get_profile(mode)
    updated = dict(criteria)
    updated["scoring_mode"] = profile.mode.value
    updated["experience_is_hard_filter"] = profile.experience_is_hard_filter
    return updated, dict(profile.weights)
