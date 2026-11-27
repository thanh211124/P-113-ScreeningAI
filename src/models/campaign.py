"""UC-02 — Enum dùng cho đợt tuyển dụng.

Không có bảng riêng: mỗi đợt tuyển dụng chính là 1 dòng trong bảng `job_descriptions`
(xem src/api/campaigns.py). Các trường không có cột riêng (chế độ chấm điểm, mô tả,
thời gian, nguồn JD) được lưu trong JSONB `job_descriptions.parsed_criteria`.
"""

from __future__ import annotations

import enum


class ScoringMode(enum.StrEnum):
    """Chế độ chấm điểm của đợt tuyển dụng — lưu ở parsed_criteria['scoring_mode']."""

    EXPERIENCED = "experienced"
    OJT = "ojt"


class JDSourceType(enum.StrEnum):
    """Nguồn JD / CV — lưu ở parsed_criteria['campaign']['jd_source_type'] hoặc ParsedCV."""

    PDF = "pdf"
    DOCX = "docx"
    TEXT = "text"
    IMAGE = "image"
