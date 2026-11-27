"""Unit test (không cần DB) cho luật tự đóng đợt hết hạn và bỏ trạng thái "Lưu trữ"."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

from sqlalchemy.dialects import postgresql

from src.api import campaigns as c
from src.models.job import JobDescription, JobStatus


def _job(status: JobStatus, end: date | str | None):
    meta = {} if end is None else {"end_date": end.isoformat() if isinstance(end, date) else end}
    return SimpleNamespace(status=status, parsed_criteria={c.CAMPAIGN_META_KEY: meta})


def test_archive_status_removed_from_transitions():
    assert all(JobStatus.ARCHIVED not in targets for targets in c._ALLOWED_TRANSITIONS.values())
    assert c._ALLOWED_TRANSITIONS[JobStatus.CLOSED] == {JobStatus.PUBLISHED}
    assert c._ALLOWED_TRANSITIONS[JobStatus.DRAFT] == {JobStatus.PUBLISHED}


def test_needs_auto_close_rules():
    today = c._today()
    yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
    assert c._needs_auto_close(_job(JobStatus.PUBLISHED, yesterday))
    assert not c._needs_auto_close(_job(JobStatus.PUBLISHED, today))  # hết hạn từ ngày SAU end_date
    assert not c._needs_auto_close(_job(JobStatus.PUBLISHED, tomorrow))
    assert not c._needs_auto_close(_job(JobStatus.PUBLISHED, None))
    assert not c._needs_auto_close(_job(JobStatus.PUBLISHED, "not-a-date"))
    assert not c._needs_auto_close(_job(JobStatus.DRAFT, yesterday))  # nháp không tự đổi
    assert c._needs_auto_close(_job(JobStatus.ARCHIVED, None))  # dòng archived cũ → closed


def test_close_expired_sql_targets_only_published_expired_or_archived():
    captured = {}

    class FakeDB:
        async def execute(self, stmt):
            captured["sql"] = str(stmt.compile(dialect=postgresql.dialect()))
            return SimpleNamespace(rowcount=0)

        async def commit(self):  # pragma: no cover — rowcount=0 nên không commit
            raise AssertionError("không được commit khi không có dòng thay đổi")

    import asyncio

    assert asyncio.run(c.close_expired_campaigns(FakeDB())) == 0  # type: ignore[arg-type]
    sql = captured["sql"]
    assert sql.startswith(f"UPDATE {JobDescription.__tablename__} SET status=")
    assert "job_descriptions.status = %(status_1)s" in sql
    assert "->>" in sql and "~" in sql  # so sánh end_date dạng chuỗi ISO, có kiểm định dạng
