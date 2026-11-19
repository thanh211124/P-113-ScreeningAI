"""Shortlist Service — xếp hạng rank_position cho cả đợt và tự động lọc top ứng viên."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.screening import Screening, ScreeningStage


def _ranking_key(s: Screening) -> tuple[int, float, float, float]:
    """Khóa sắp xếp xác định: đạt Hard Gate lên trước -> điểm tổng -> điểm kỹ năng -> nộp sớm hơn."""
    passed = 1 if s.knockout_passed else 0
    created_ts = s.created_at.timestamp() if s.created_at else 0.0
    return (-passed, -float(s.overall_score), -float(s.skill_score), created_ts)


async def rerank_campaign_screenings(db: AsyncSession, job_id: uuid.UUID) -> list[Screening]:
    """Tính lại thứ hạng `rank_position` (1..N) cho toàn bộ hồ sơ sàng lọc trong đợt."""
    stmt = select(Screening).where(Screening.job_id == job_id)
    screenings = list((await db.execute(stmt)).scalars().all())
    if not screenings:
        return []

    screenings.sort(key=_ranking_key)
    for idx, record in enumerate(screenings, start=1):
        record.rank_position = idx

    await db.flush()
    return screenings


async def auto_shortlist_campaign(
    db: AsyncSession,
    job_id: uuid.UUID,
    *,
    top_n: int | None = None,
    min_score: float = 80.0,
    respect_manual_reviews: bool = True,
) -> int:
    """Xếp hạng lại và tự động đưa các ứng viên đạt chuẩn vào shortlist.

    - Chỉ xét ứng viên đạt Vòng 1 (`knockout_passed=True`), chưa bị loại (`is_rejected=False`),
      và có `overall_score >= min_score`.
    - Nếu `respect_manual_reviews=True`: không ghi đè các hồ sơ đã được HR duyệt thủ công (HITL).
    - Trả về số ứng viên được đánh dấu shortlisted sau thao tác.
    """
    ranked = await rerank_campaign_screenings(db, job_id)
    if not ranked:
        return 0

    selected = 0
    for record in ranked:
        if respect_manual_reviews and record.reviewed_by_id is not None:
            if record.is_shortlisted:
                selected += 1
            continue

        eligible = (
            record.knockout_passed
            and not record.is_rejected
            and float(record.overall_score) >= min_score
        )
        within_cap = top_n is None or selected < top_n

        if eligible and within_cap:
            record.is_shortlisted = True
            record.stage = ScreeningStage.SHORTLISTED
            selected += 1
        elif not respect_manual_reviews:
            # Nếu chạy lọc lại từ đầu theo top_n mới, hạ các hồ sơ không lọt top
            if record.is_shortlisted:
                record.is_shortlisted = False
                if record.stage == ScreeningStage.SHORTLISTED:
                    record.stage = ScreeningStage.SCREENED

    await db.flush()
    return selected
