"""Unit tests cho interview_time_validator & ics_builder (bảng 26 case mục 12.1 + deadline + .ics)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from src.services.ics_builder import build_interview_ics, fold_ics_line
from src.services.interview_time_validator import (
    ScheduleConfig,
    compute_response_deadline,
    format_interview_time_range,
    load_schedule_config,
    validate_interview_time,
)

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
NOW = datetime(2026, 11, 30, 10, 0, tzinfo=VN_TZ)  # Thứ Hai 30/11/2026 10:00 GMT+7

BASE_CFG = ScheduleConfig(
    timezone="Asia/Ho_Chi_Minh",
    holidays=frozenset({date(2026, 12, 25)}),
    working_overrides=frozenset({date(2026, 12, 12)}),  # Thứ Bảy làm bù
)


def _dt(y: int, m: int, d: int, hh: int, mm: int, tz=VN_TZ) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=tz)


def test_tzdata_asia_ho_chi_minh_available():
    """Kiểm tra khởi động image luôn tải được múi giờ Asia/Ho_Chi_Minh (mục 17)."""
    tz = ZoneInfo("Asia/Ho_Chi_Minh")
    sample = datetime(2026, 12, 2, 14, 0, tzinfo=tz)
    assert sample.utcoffset() == timedelta(hours=7)


@pytest.mark.parametrize(
    ("case_id", "start", "end", "expected_code", "expected_level", "extra"),
    [
        (1, _dt(2026, 11, 30, 9, 0), _dt(2026, 11, 30, 9, 45), "PAST", "ERROR", {}),
        (2, _dt(2026, 11, 30, 10, 0), _dt(2026, 11, 30, 10, 45), "PAST", "ERROR", {}),
        (3, _dt(2026, 11, 30, 13, 0), _dt(2026, 11, 30, 13, 45), "NOTICE_TOO_SHORT", "ERROR", {}),
        (4, _dt(2026, 11, 30, 14, 0), _dt(2026, 11, 30, 14, 45), "NOTICE_SHORT", "WARNING", {}),
        (5, _dt(2026, 12, 1, 10, 0), _dt(2026, 12, 1, 10, 45), None, None, {}),
        (6, _dt(2026, 12, 1, 9, 59), _dt(2026, 12, 1, 10, 44), "NOTICE_SHORT", "WARNING", {}),
        (7, _dt(2026, 12, 2, 11, 0), _dt(2026, 12, 2, 11, 45), None, None, {}),
        (8, _dt(2026, 12, 2, 11, 30), _dt(2026, 12, 2, 12, 15), "LUNCH_OVERLAP", "WARNING", {}),
        (9, _dt(2026, 12, 2, 12, 0), _dt(2026, 12, 2, 12, 45), "LUNCH_OVERLAP", "WARNING", {}),
        (10, _dt(2026, 12, 2, 13, 30), _dt(2026, 12, 2, 14, 15), None, None, {}),
        (11, _dt(2026, 12, 2, 11, 15), _dt(2026, 12, 2, 12, 0), None, None, {}),
        (12, _dt(2026, 12, 2, 16, 45), _dt(2026, 12, 2, 17, 45), "OUTSIDE_HOURS", "WARNING", {}),
        (13, _dt(2026, 12, 2, 8, 0), _dt(2026, 12, 2, 8, 45), "OUTSIDE_HOURS", "WARNING", {}),
        (14, _dt(2026, 12, 2, 23, 30), _dt(2026, 12, 3, 0, 15), "OUTSIDE_HOURS", "WARNING", {}),
        (15, _dt(2026, 12, 5, 10, 0), _dt(2026, 12, 5, 10, 45), "NON_WORKING_DAY", "WARNING", {}),
        (16, _dt(2026, 12, 12, 10, 0), _dt(2026, 12, 12, 10, 45), None, None, {}),
        (17, _dt(2026, 12, 25, 10, 0), _dt(2026, 12, 25, 10, 45), "HOLIDAY", "WARNING", {}),
        (18, _dt(2026, 12, 2, 7, 0, tz=UTC), _dt(2026, 12, 2, 8, 0, tz=UTC), None, None, {"round_key": "round2"}),
        (20, _dt(2026, 12, 2, 14, 0), _dt(2026, 12, 2, 14, 0), "BAD_RANGE", "ERROR", {}),
        (21, _dt(2026, 12, 2, 14, 0), _dt(2026, 12, 2, 14, 15), "DURATION_ODD", "WARNING", {}),
        (
            22,
            _dt(2026, 12, 2, 15, 0),
            _dt(2026, 12, 2, 15, 45),
            "BUFFER",
            "WARNING",
            {"interviewer_busy_slots": [(_dt(2026, 12, 2, 14, 5), _dt(2026, 12, 2, 14, 50))]},
        ),
        (
            23,
            _dt(2026, 12, 2, 15, 0),
            _dt(2026, 12, 2, 15, 45),
            None,
            None,
            {"interviewer_busy_slots": [(_dt(2026, 12, 2, 14, 0), _dt(2026, 12, 2, 14, 45))]},
        ),
        (
            24,
            _dt(2026, 12, 2, 15, 0),
            _dt(2026, 12, 2, 15, 45),
            "INTERVIEWER_CONFLICT",
            "WARNING",
            {"interviewer_busy_slots": [(_dt(2026, 12, 2, 14, 30), _dt(2026, 12, 2, 15, 30))]},
        ),
        (
            25,
            _dt(2026, 12, 2, 15, 0),
            _dt(2026, 12, 2, 15, 45),
            "CANDIDATE_CONFLICT",
            "WARNING",
            {"candidate_busy_slots": [(_dt(2026, 12, 2, 14, 30), _dt(2026, 12, 2, 15, 30))]},
        ),
        (
            26,
            _dt(2026, 12, 2, 14, 0),
            _dt(2026, 12, 2, 14, 45),
            "TIMEZONE_DIFF",
            "INFO",
            {"candidate_timezone": "Asia/Tokyo"},
        ),
    ],
)
def test_validator_26_cases(case_id, start, end, expected_code, expected_level, extra):
    res = validate_interview_time(
        start=start,
        end=end,
        now=NOW,
        cfg=BASE_CFG,
        **extra,
    )
    codes = {i.code: i.level for i in res.issues}
    if expected_code is None:
        assert not any(i.level in ("ERROR", "WARNING") for i in res.issues), f"Case {case_id} unexpected issues: {res.issues}"
    else:
        assert expected_code in codes, f"Case {case_id} missing {expected_code}, got {res.issues}"
        assert codes[expected_code] == expected_level
    if case_id == 4:
        assert not res.has_errors
    if case_id == 18:
        assert "14:00-15:00 (GMT+7)" in res.formatted_time_range
    if case_id == 26:
        assert any("16:00-16:45" in i.message for i in res.issues)


def test_case_19_naive_datetime_raises_value_error():
    with pytest.raises(ValueError):
        validate_interview_time(
            start=datetime(2026, 12, 2, 14, 0),
            end=_dt(2026, 12, 2, 14, 45),
            now=NOW,
            cfg=BASE_CFG,
        )


def test_response_deadline_friday_evening_snaps_and_warns():
    """Ví dụ mục 4.5: gửi Thứ Sáu 27/11 16:00, PV Thứ Hai 30/11 09:00 -> lùi về Thứ Sáu 17:30 -> WARNING."""
    send_time = _dt(2026, 11, 27, 16, 0)
    interview_start = _dt(2026, 11, 30, 9, 0)
    interview_end = _dt(2026, 11, 30, 9, 45)
    deadline = compute_response_deadline(send_time, interview_start, BASE_CFG)
    assert deadline == _dt(2026, 11, 27, 17, 30)

    res = validate_interview_time(start=interview_start, end=interview_end, now=send_time, cfg=BASE_CFG)
    assert any(i.code == "DEADLINE_TOO_SHORT" and i.level == "WARNING" for i in res.issues)


def test_fixed_weekday_formatting_and_ics_consistency():
    """02/12/2026 là Thứ Tư; subject/body và .ics dùng cùng hàm định dạng & gập dòng UTF-8 an toàn."""
    start = _dt(2026, 12, 2, 14, 0)
    end = _dt(2026, 12, 2, 15, 0)
    formatted = format_interview_time_range(start, end)
    assert formatted == "Thứ Tư, 02/12/2026, 14:00-15:00 (GMT+7)"

    ics = build_interview_ics(
        uid="p113-test-uid@screeningai.local",
        sequence=2,
        method="REQUEST",
        summary="Phỏng vấn Kỹ sư Phần mềm, Vòng 1; Hà Nội",
        description="Ghi chú đặc biệt\nDòng 2",
        location="https://meet.google.com/abc-defg-hij",
        start=start,
        end=end,
        dtstamp=NOW,
        organizer_email="hr@enterprise.com",
        organizer_name="Nguyễn Văn Quản",
        attendee_email="ungvien@example.com",
        attendee_name="Trần Thị Mai",
    )
    text = ics.decode("utf-8")
    assert "\r\n" in text
    assert "METHOD:REQUEST" in text
    assert "SEQUENCE:2" in text
    assert "DTSTART:20261202T070000Z" in text
    assert "DTEND:20261202T080000Z" in text
    unfolded = text.replace("\r\n ", "").replace("\\,", ",")
    assert formatted in unfolded

    folded = fold_ics_line("SUMMARY:" + "Nguyễn Văn A " * 15)
    for line in folded.split("\r\n"):
        assert len(line.encode("utf-8")) <= 75


def test_load_yaml_config_and_property_invariants():
    cfg = load_schedule_config("config/interview_schedule.yaml")
    assert cfg.timezone == "Asia/Ho_Chi_Minh"
    assert date(2026, 9, 2) in cfg.holidays

    # Property invariant: với mọi start < end tz-aware, không bao giờ vừa có PAST vừa sạch hoàn toàn
    for offset_hours in (-10, 0, 2, 10, 30, 100):
        s = NOW + timedelta(hours=offset_hours)
        e = s + timedelta(minutes=45)
        res = validate_interview_time(start=s, end=e, now=NOW, cfg=cfg)
        codes = {i.code for i in res.issues}
        if "PAST" in codes:
            assert res.has_errors
