"""Regression tests for interview slot/draft creation errors and structured error contract."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import ProgrammingError

from src.db.session import get_db
from src.main import app
from src.security.dependencies import get_current_user


def _hr_user():
    return SimpleNamespace(
        id=uuid.uuid4(),
        email="hr@example.com",
        full_name="HR Manager",
        role="hr_manager",
        is_active=True,
    )


@pytest.mark.asyncio
async def test_missing_interview_slots_table_returns_structured_db_schema_error():
    """Regression: UndefinedTableError / ProgrammingError returns JSON with code & request_id."""

    class MissingTableSession:
        async def scalars(self, *_args, **_kwargs):
            raise ProgrammingError(
                "SELECT * FROM interview_slots",
                {},
                Exception('asyncpg.exceptions.UndefinedTableError: relation "interview_slots" does not exist'),
            )

    async def _fake_db():
        yield MissingTableSession()

    app.dependency_overrides[get_current_user] = _hr_user
    app.dependency_overrides[get_db] = _fake_db
    try:
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.get(f"/api/screenings/{uuid.uuid4()}/interview-slots")
        assert res.status_code == 503
        body = res.json()
        assert body["code"] == "DB_SCHEMA_NOT_READY"
        assert "migration" in body["message"].lower()
        assert body["request_id"]
        assert res.headers.get("X-Request-ID") == body["request_id"]
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_create_interview_slot_validation_errors_include_field_and_request_id():
    """Invalid slot payloads return 422 with {code, message, field, fields, request_id}."""

    class DummySession:
        async def get(self, *_args, **_kwargs):
            return None

    async def _fake_db():
        yield DummySession()

    app.dependency_overrides[get_current_user] = _hr_user
    app.dependency_overrides[get_db] = _fake_db
    try:
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Empty locationOrLink
            res_empty_loc = await client.post(
                f"/api/screenings/{uuid.uuid4()}/interview-slots",
                json={
                    "roundName": "round2",
                    "startUtc": "2026-11-30T09:30:00+07:00",
                    "endUtc": "2026-11-30T10:30:00+07:00",
                    "tz": "Asia/Ho_Chi_Minh",
                    "mode": "offline",
                    "locationOrLink": "   ",
                    "interviewerNames": ["HR Manager"],
                },
            )
            assert res_empty_loc.status_code == 422
            body1 = res_empty_loc.json()
            assert body1["code"] == "VALIDATION_ERROR"
            assert body1["field"] == "locationOrLink"
            assert "locationOrLink" in body1["fields"]
            assert body1["request_id"]

            # 2. endUtc <= startUtc
            res_bad_time = await client.post(
                f"/api/screenings/{uuid.uuid4()}/interview-slots",
                json={
                    "roundName": "round2",
                    "startUtc": "2026-11-30T10:30:00+07:00",
                    "endUtc": "2026-11-30T09:30:00+07:00",
                    "tz": "Asia/Ho_Chi_Minh",
                    "mode": "online",
                    "locationOrLink": "https://meet.google.com/abc-defg-hij",
                    "interviewerNames": ["Tech Lead"],
                },
            )
            assert res_bad_time.status_code == 422
            body2 = res_bad_time.json()
            assert body2["code"] == "VALIDATION_ERROR"
            assert body2["field"] == "endUtc"
            assert body2["request_id"]

            # 3. Naive datetime (no timezone)
            res_naive = await client.post(
                f"/api/screenings/{uuid.uuid4()}/interview-slots",
                json={
                    "roundName": "round1",
                    "startUtc": "2026-11-30T09:30:00",
                    "endUtc": "2026-11-30T10:15:00+07:00",
                    "tz": "Asia/Ho_Chi_Minh",
                    "mode": "online",
                    "locationOrLink": "https://meet.google.com/abc-defg-hij",
                    "interviewerNames": ["Tech Lead"],
                },
            )
            assert res_naive.status_code == 422
            body3 = res_naive.json()
            assert body3["field"] == "startUtc"
            assert body3["request_id"]
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_interview_error_and_unhandled_exception_contract():
    """InterviewError (404) and unexpected 500 both return structured JSON with request_id."""

    class ExplodingSession:
        async def get(self, *_args, **_kwargs):
            return None

    class UnexpectedCrashSession:
        async def get(self, *_args, **_kwargs):
            raise RuntimeError("boom")

    async def _fake_not_found_db():
        yield ExplodingSession()

    app.dependency_overrides[get_current_user] = _hr_user
    app.dependency_overrides[get_db] = _fake_not_found_db
    try:
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res_404 = await client.post(
                f"/api/screenings/{uuid.uuid4()}/interview-slots",
                json={
                    "roundName": "round1",
                    "startUtc": "2026-11-30T09:30:00+07:00",
                    "endUtc": "2026-11-30T10:15:00+07:00",
                    "tz": "Asia/Ho_Chi_Minh",
                    "mode": "online",
                    "locationOrLink": "https://meet.google.com/abc-defg-hij",
                    "interviewerNames": ["Tech Lead"],
                },
            )
            assert res_404.status_code == 404
            b404 = res_404.json()
            assert b404["code"] == "SCREENING_NOT_FOUND"
            assert b404["request_id"]

        async def _fake_crash_db():
            yield UnexpectedCrashSession()

        app.dependency_overrides[get_db] = _fake_crash_db
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res_500 = await client.post(
                f"/api/screenings/{uuid.uuid4()}/interview-slots",
                json={
                    "roundName": "round1",
                    "startUtc": "2026-11-30T09:30:00+07:00",
                    "endUtc": "2026-11-30T10:15:00+07:00",
                    "tz": "Asia/Ho_Chi_Minh",
                    "mode": "online",
                    "locationOrLink": "https://meet.google.com/abc-defg-hij",
                    "interviewerNames": ["Tech Lead"],
                },
            )
            assert res_500.status_code == 500
            b500 = res_500.json()
            assert b500["code"] == "INTERNAL_SERVER_ERROR"
            assert b500["request_id"]
            assert res_500.headers.get("X-Request-ID") == b500["request_id"]
    finally:
        app.dependency_overrides.clear()
