"""Deterministic Interview Time Validator & Formatter (No LLM, No DB, No Network)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

_FIXED_OFFSET_TZ_FALLBACKS: dict[str, timezone] = {
    "UTC": UTC,
    "Etc/UTC": UTC,
    "Asia/Ho_Chi_Minh": timezone(timedelta(hours=7), "Asia/Ho_Chi_Minh"),
    "Asia/Saigon": timezone(timedelta(hours=7), "Asia/Saigon"),
    "Asia/Bangkok": timezone(timedelta(hours=7), "Asia/Bangkok"),
    "Asia/Singapore": timezone(timedelta(hours=8), "Asia/Singapore"),
    "Asia/Tokyo": timezone(timedelta(hours=9), "Asia/Tokyo"),
}


def resolve_tz(tz_name: str) -> tzinfo:
    """Giải mã múi giờ IANA, fallback an toàn cho các múi giờ cố định khi Windows thiếu gói tzdata."""
    if not tz_name or not isinstance(tz_name, str):
        raise ValueError(f"Múi giờ không hợp lệ: {tz_name!r}")
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        fallback = _FIXED_OFFSET_TZ_FALLBACKS.get(tz_name)
        if fallback is not None:
            return fallback
        raise

SeverityLevel = Literal["ERROR", "WARNING", "INFO"]

WEEKDAY_VI: dict[int, str] = {
    0: "Thứ Hai",
    1: "Thứ Ba",
    2: "Thứ Tư",
    3: "Thứ Năm",
    4: "Thứ Sáu",
    5: "Thứ Bảy",
    6: "Chủ Nhật",
}

WEEKDAY_TOKEN_TO_INT: dict[str, int] = {
    "mon": 0,
    "tue": 1,
    "wed": 2,
    "thu": 3,
    "fri": 4,
    "sat": 5,
    "sun": 6,
}

DEFAULT_ALLOWED_MEETING_DOMAINS: tuple[str, ...] = (
    "meet.google.com",
    "zoom.us",
    "teams.microsoft.com",
    "teams.live.com",
)


@dataclass(frozen=True)
class ScheduleConfig:
    timezone: str = "Asia/Ho_Chi_Minh"
    working_days: tuple[int, ...] = (0, 1, 2, 3, 4)
    work_start: time = time(8, 30)
    work_end: time = time(17, 30)
    lunch_start: time = time(12, 0)
    lunch_end: time = time(13, 30)
    min_notice_hours: float = 24.0
    hard_min_notice_hours: float = 4.0
    buffer_minutes: int = 15
    duration_minutes: dict[str, int] = field(
        default_factory=lambda: {"round1": 45, "round2": 60, "final": 45}
    )
    holidays: frozenset[date] = field(default_factory=frozenset)
    working_overrides: frozenset[date] = field(default_factory=frozenset)
    allowed_meeting_domains: tuple[str, ...] = DEFAULT_ALLOWED_MEETING_DOMAINS


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    level: SeverityLevel
    message: str
    field: str = "scheduledAt"
    requires_ack: bool = False


@dataclass(frozen=True)
class TimeValidationResult:
    issues: list[ValidationIssue]
    formatted_time_range: str
    formatted_date: str
    duration_minutes: int
    response_deadline: datetime | None
    formatted_deadline: str | None

    @property
    def has_errors(self) -> bool:
        return any(item.level == "ERROR" for item in self.issues)

    @property
    def warning_codes(self) -> list[str]:
        return [item.code for item in self.issues if item.level == "WARNING" and item.requires_ack]


def ensure_tz_aware(dt: datetime, name: str = "datetime") -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware (got naive datetime)")
    return dt


def _parse_hhmm(raw: str) -> time:
    parts = raw.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid HH:MM time string: {raw!r}")
    return time(int(parts[0]), int(parts[1]))


def _load_holidays_file(path: Path) -> frozenset[date]:
    if not path.is_file():
        return frozenset()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: set[date] = set()
    for item in data.get("holidays") or []:
        raw_date = item.get("date") if isinstance(item, dict) else item
        if isinstance(raw_date, date) and not isinstance(raw_date, datetime):
            out.add(raw_date)
        elif isinstance(raw_date, str) and raw_date.strip():
            out.add(date.fromisoformat(raw_date.strip()))
    return frozenset(out)


def load_schedule_config(
    config_path: str | Path = "config/interview_schedule.yaml",
) -> ScheduleConfig:
    path = Path(config_path)
    if not path.is_file():
        return ScheduleConfig()
    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    working_days = tuple(
        WEEKDAY_TOKEN_TO_INT[str(d).strip().lower()[:3]]
        for d in (raw.get("working_days") or ["Mon", "Tue", "Wed", "Thu", "Fri"])
        if str(d).strip().lower()[:3] in WEEKDAY_TOKEN_TO_INT
    )
    wh = raw.get("work_hours") or {}
    lunch = raw.get("lunch") or {}
    dur = {str(k): int(v) for k, v in (raw.get("duration_minutes") or {"round1": 45, "round2": 60, "final": 45}).items()}
    holidays_rel = raw.get("holidays_file")
    holidays_set = frozenset()
    if holidays_rel:
        h_path = Path(holidays_rel)
        if not h_path.is_file():
            h_path = path.parent.parent / holidays_rel
        holidays_set = _load_holidays_file(h_path)

    overrides = frozenset(
        d if isinstance(d, date) and not isinstance(d, datetime) else date.fromisoformat(str(d).strip())
        for d in (raw.get("working_overrides") or [])
    )
    domains = tuple(str(d).strip().lower() for d in (raw.get("allowed_meeting_domains") or DEFAULT_ALLOWED_MEETING_DOMAINS))
    return ScheduleConfig(
        timezone=str(raw.get("timezone") or "Asia/Ho_Chi_Minh"),
        working_days=working_days or (0, 1, 2, 3, 4),
        work_start=_parse_hhmm(str(wh.get("start") or "08:30")),
        work_end=_parse_hhmm(str(wh.get("end") or "17:30")),
        lunch_start=_parse_hhmm(str(lunch.get("start") or "12:00")),
        lunch_end=_parse_hhmm(str(lunch.get("end") or "13:30")),
        min_notice_hours=float(raw.get("min_notice_hours", 24)),
        hard_min_notice_hours=float(raw.get("hard_min_notice_hours", 4)),
        buffer_minutes=int(raw.get("buffer_minutes", 15)),
        duration_minutes=dur,
        holidays=holidays_set,
        working_overrides=overrides,
        allowed_meeting_domains=domains,
    )


def _gmt_label(dt_local: datetime) -> str:
    offset = dt_local.utcoffset()
    if offset is None:
        return "UTC"
    total_mins = int(offset.total_seconds() // 60)
    sign = "+" if total_mins >= 0 else "-"
    abs_mins = abs(total_mins)
    hours, mins = divmod(abs_mins, 60)
    return f"GMT{sign}{hours}" if mins == 0 else f"GMT{sign}{hours}:{mins:02d}"


def format_interview_date(dt: datetime, tz_name: str = "Asia/Ho_Chi_Minh") -> str:
    ensure_tz_aware(dt, "dt")
    local = dt.astimezone(resolve_tz(tz_name))
    weekday = WEEKDAY_VI[local.weekday()]
    return f"{weekday}, {local:%d/%m/%Y}"


def format_interview_time_range(
    start: datetime,
    end: datetime,
    tz_name: str = "Asia/Ho_Chi_Minh",
) -> str:
    """Định dạng chuẩn: 'Thứ Tư, 02/12/2026, 14:00-15:00 (GMT+7)'."""
    ensure_tz_aware(start, "start")
    ensure_tz_aware(end, "end")
    tz = resolve_tz(tz_name)
    s_local = start.astimezone(tz)
    e_local = end.astimezone(tz)
    weekday = WEEKDAY_VI[s_local.weekday()]
    tz_label = _gmt_label(s_local)
    if s_local.date() == e_local.date():
        return f"{weekday}, {s_local:%d/%m/%Y}, {s_local:%H:%M}-{e_local:%H:%M} ({tz_label})"
    return f"{weekday}, {s_local:%d/%m/%Y} {s_local:%H:%M} - {e_local:%d/%m/%Y} {e_local:%H:%M} ({tz_label})"


def format_datetime_short(dt: datetime, tz_name: str = "Asia/Ho_Chi_Minh") -> str:
    ensure_tz_aware(dt, "dt")
    local = dt.astimezone(resolve_tz(tz_name))
    return f"{WEEKDAY_VI[local.weekday()]}, {local:%d/%m/%Y} {local:%H:%M} ({_gmt_label(local)})"


def is_working_day(day: date, cfg: ScheduleConfig) -> bool:
    if day in cfg.holidays:
        return False
    if day in cfg.working_overrides:
        return True
    return day.weekday() in cfg.working_days


def compute_response_deadline(
    send_time: datetime,
    interview_start: datetime,
    cfg: ScheduleConfig | None = None,
) -> datetime:
    """Tính hạn phản hồi theo mục 4.5:
    raw = min(send_time + 48h, start - 24h)
    Nếu raw nằm trong giờ làm việc của ngày làm việc -> giữ nguyên,
    ngược lại lùi về work_end (17:30) của ngày làm việc gần nhất trước raw.
    """
    cfg = cfg or ScheduleConfig()
    ensure_tz_aware(send_time, "send_time")
    ensure_tz_aware(interview_start, "interview_start")
    tz = resolve_tz(cfg.timezone)

    raw_utc = min(send_time + timedelta(hours=48), interview_start - timedelta(hours=24))
    raw_local = raw_utc.astimezone(tz)
    cur_date = raw_local.date()

    if is_working_day(cur_date, cfg):
        if cfg.work_start <= raw_local.time() <= cfg.work_end:
            return raw_local
        if raw_local.time() > cfg.work_end:
            return datetime.combine(cur_date, cfg.work_end, tzinfo=tz)

    # Lùi về 17:30 của ngày làm việc gần nhất trước raw
    probe = cur_date - timedelta(days=1)
    for _ in range(60):
        if is_working_day(probe, cfg):
            return datetime.combine(probe, cfg.work_end, tzinfo=tz)
        probe -= timedelta(days=1)
    return datetime.combine(cur_date, cfg.work_end, tzinfo=tz)


def _is_domain_allowed(url_str: str, allowed_domains: tuple[str, ...]) -> bool:
    try:
        parsed = urlparse(url_str.strip())
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    return any(host == dom or host.endswith(f".{dom}") for dom in allowed_domains)


def validate_interview_time(
    *,
    start: datetime,
    end: datetime,
    now: datetime,
    cfg: ScheduleConfig | None = None,
    round_key: str = "round1",
    mode: Literal["online", "offline"] = "online",
    location_or_link: str | None = None,
    interviewer_busy_slots: list[tuple[datetime, datetime]] | None = None,
    room_busy_slots: list[tuple[datetime, datetime]] | None = None,
    candidate_busy_slots: list[tuple[datetime, datetime]] | None = None,
    candidate_timezone: str | None = None,
    interviewer_timezone: str | None = None,
    check_location: bool = False,
) -> TimeValidationResult:
    """Thực hiện 12 kiểm tra thời gian phỏng vấn thuần Python (half-open [start, end))."""
    cfg = cfg or ScheduleConfig()
    ensure_tz_aware(start, "start")
    ensure_tz_aware(end, "end")
    ensure_tz_aware(now, "now")

    tz = resolve_tz(cfg.timezone)
    s_local = start.astimezone(tz)
    e_local = end.astimezone(tz)
    now_local = now.astimezone(tz)
    issues: list[ValidationIssue] = []

    formatted_range = format_interview_time_range(start, end, cfg.timezone)
    formatted_date = format_interview_date(start, cfg.timezone)
    duration_mins = max(0, int((end - start).total_seconds() // 60))

    # 20. end <= start -> ERROR BAD_RANGE
    if end <= start:
        issues.append(
            ValidationIssue(
                code="BAD_RANGE",
                level="ERROR",
                message="Thời gian kết thúc phải sau thời gian bắt đầu.",
                field="endAt",
            )
        )
        return TimeValidationResult(
            issues=issues,
            formatted_time_range=formatted_range,
            formatted_date=formatted_date,
            duration_minutes=duration_mins,
            response_deadline=None,
            formatted_deadline=None,
        )

    # 1. Quá khứ: start <= now -> ERROR PAST
    if start <= now:
        issues.append(
            ValidationIssue(
                code="PAST",
                level="ERROR",
                message="Thời gian phỏng vấn không được nằm ở quá khứ hoặc bằng thời điểm hiện tại.",
                field="scheduledAt",
            )
        )
    else:
        # 2. Báo trước (tính theo giây)
        notice_seconds = (start - now).total_seconds()
        if notice_seconds < cfg.hard_min_notice_hours * 3600:
            issues.append(
                ValidationIssue(
                    code="NOTICE_TOO_SHORT",
                    level="ERROR",
                    message=f"Thời gian báo trước tối thiểu là {int(cfg.hard_min_notice_hours)} giờ (hiện tại chỉ còn {notice_seconds / 3600:.1f} giờ).",
                    field="scheduledAt",
                )
            )
        elif notice_seconds < cfg.min_notice_hours * 3600:
            issues.append(
                ValidationIssue(
                    code="NOTICE_SHORT",
                    level="WARNING",
                    message=f"Thời gian báo trước dưới {int(cfg.min_notice_hours)} giờ ({notice_seconds / 3600:.1f} giờ). Ứng viên có thể không kịp sắp xếp.",
                    field="scheduledAt",
                    requires_ack=True,
                )
            )

    # 3. Ngày làm việc & ngày lễ
    s_date = s_local.date()
    if s_date in cfg.holidays:
        issues.append(
            ValidationIssue(
                code="HOLIDAY",
                level="WARNING",
                message=f"Ngày {s_date:%d/%m/%Y} trùng ngày nghỉ lễ theo cấu hình.",
                field="scheduledAt",
                requires_ack=True,
            )
        )
    elif s_date not in cfg.working_overrides and s_date.weekday() not in cfg.working_days:
        issues.append(
            ValidationIssue(
                code="NON_WORKING_DAY",
                level="WARNING",
                message=f"{WEEKDAY_VI[s_local.weekday()]}, {s_date:%d/%m/%Y} là ngày nghỉ cuối tuần.",
                field="scheduledAt",
                requires_ack=True,
            )
        )

    # 4. Giờ hành chính (kiểm tra cả giờ bắt đầu & kết thúc)
    outside_hours = (
        s_local.date() != e_local.date()
        or s_local.time() < cfg.work_start
        or e_local.time() > cfg.work_end
    )
    if outside_hours:
        issues.append(
            ValidationIssue(
                code="OUTSIDE_HOURS",
                level="WARNING",
                message=f"Khung giờ {s_local:%H:%M}-{e_local:%H:%M} nằm ngoài giờ hành chính ({cfg.work_start:%H:%M}-{cfg.work_end:%H:%M}).",
                field="scheduledAt",
                requires_ack=True,
            )
        )

    # 5. Nghỉ trưa (khoảng nửa mở [start, end) giao [lunch_start, lunch_end))
    lunch_s_dt = datetime.combine(s_date, cfg.lunch_start, tzinfo=tz)
    lunch_e_dt = datetime.combine(s_date, cfg.lunch_end, tzinfo=tz)
    if s_local < lunch_e_dt and lunch_s_dt < e_local:
        issues.append(
            ValidationIssue(
                code="LUNCH_OVERLAP",
                level="WARNING",
                message=f"Khung giờ chạm giờ nghỉ trưa ({cfg.lunch_start:%H:%M}-{cfg.lunch_end:%H:%M}).",
                field="scheduledAt",
                requires_ack=True,
            )
        )

    # 6. Thời lượng bất thường
    expected_dur = cfg.duration_minutes.get(round_key, 45)
    if duration_mins < 20 or duration_mins > 180 or abs(duration_mins - expected_dur) >= 30:
        issues.append(
            ValidationIssue(
                code="DURATION_ODD",
                level="WARNING",
                message=f"Thời lượng {duration_mins} phút lệch bất thường so với mặc định {expected_dur} phút.",
                field="durationMinutes",
                requires_ack=True,
            )
        )

    # 7. Interviewer bận / thiếu buffer 15 phút
    buffer_secs = cfg.buffer_minutes * 60
    has_interviewer_conflict = False
    has_buffer_warn = False
    for b_start_raw, b_end_raw in interviewer_busy_slots or []:
        b_start = ensure_tz_aware(b_start_raw, "busy_start")
        b_end = ensure_tz_aware(b_end_raw, "busy_end")
        if start < b_end and b_start < end:
            has_interviewer_conflict = True
        else:
            gap_after = (start - b_end).total_seconds()
            gap_before = (b_start - end).total_seconds()
            if (0 <= gap_after < buffer_secs) or (0 <= gap_before < buffer_secs):
                has_buffer_warn = True
    if has_interviewer_conflict:
        issues.append(
            ValidationIssue(
                code="INTERVIEWER_CONFLICT",
                level="WARNING",
                message="Người phỏng vấn đã có lịch trùng vào khung giờ này.",
                field="interviewerIds",
                requires_ack=True,
            )
        )
    if has_buffer_warn:
        issues.append(
            ValidationIssue(
                code="BUFFER",
                level="WARNING",
                message=f"Khoảng đệm giữa hai buổi phỏng vấn nhỏ hơn {cfg.buffer_minutes} phút.",
                field="scheduledAt",
                requires_ack=True,
            )
        )

    # 8. Phòng họp (offline)
    if mode == "offline":
        for r_start_raw, r_end_raw in room_busy_slots or []:
            r_start = ensure_tz_aware(r_start_raw, "room_start")
            r_end = ensure_tz_aware(r_end_raw, "room_end")
            if start < r_end and r_start < end:
                issues.append(
                    ValidationIssue(
                        code="MEETING_ROOM_CONFLICT",
                        level="WARNING",
                        message="Phòng họp đã có lịch đặt trùng vào khung giờ này.",
                        field="locationOrLink",
                        requires_ack=True,
                    )
                )
                break

    # 9. Ứng viên trùng giờ
    for c_start_raw, c_end_raw in candidate_busy_slots or []:
        c_start = ensure_tz_aware(c_start_raw, "cand_start")
        c_end = ensure_tz_aware(c_end_raw, "cand_end")
        if start < c_end and c_start < end:
            issues.append(
                ValidationIssue(
                    code="CANDIDATE_CONFLICT",
                    level="WARNING",
                    message="Ứng viên đang có buổi phỏng vấn khác chồng giờ ở vị trí khác.",
                    field="scheduledAt",
                    requires_ack=True,
                )
            )
            break

    # 10. Múi giờ khác GMT+7
    for label, other_tz_name in (("Ứng viên", candidate_timezone), ("Người phỏng vấn", interviewer_timezone)):
        if other_tz_name and other_tz_name != cfg.timezone:
            try:
                other_tz = resolve_tz(other_tz_name)
                s_other = start.astimezone(other_tz)
                e_other = end.astimezone(other_tz)
                issues.append(
                    ValidationIssue(
                        code="TIMEZONE_DIFF",
                        level="INFO",
                        message=f"{label} ở múi giờ {other_tz_name}: tương ứng {s_other:%H:%M}-{e_other:%H:%M} ({_gmt_label(s_other)}).",
                        field="scheduledAt",
                        requires_ack=False,
                    )
                )
            except Exception:
                pass

    # 11. Hạn phản hồi (chỉ áp dụng công thức start - 24h khi thời gian báo trước > 24h;
    # nếu <= 24h thì mục 2 đã kiểm tra NOTICE_SHORT / NOTICE_TOO_SHORT)
    deadline: datetime | None = None
    formatted_deadline: str | None = None
    if start > now and (start - now).total_seconds() > cfg.min_notice_hours * 3600:
        deadline = compute_response_deadline(now, start, cfg)
        formatted_deadline = format_datetime_short(deadline, cfg.timezone)
        if deadline <= now_local:
            issues.append(
                ValidationIssue(
                    code="DEADLINE_INVALID",
                    level="ERROR",
                    message="Hạn phản hồi tính được nhỏ hơn hoặc bằng thời điểm gửi hiện tại.",
                    field="scheduledAt",
                )
            )
        elif deadline <= now_local + timedelta(hours=2):
            issues.append(
                ValidationIssue(
                    code="DEADLINE_TOO_SHORT",
                    level="WARNING",
                    message=f"Hạn phản hồi ({formatted_deadline}) quá sát thời điểm gửi. Nên gửi sớm hơn.",
                    field="scheduledAt",
                    requires_ack=True,
                )
            )

    # 12. Link họp / Địa điểm
    if check_location:
        cleaned_loc = (location_or_link or "").strip()
        if not cleaned_loc:
            issues.append(
                ValidationIssue(
                    code="MISSING_LOCATION_OR_LINK",
                    level="ERROR",
                    message="Thiếu link họp (Online) hoặc địa điểm phỏng vấn (Offline).",
                    field="locationOrLink",
                )
            )
        elif mode == "online" and not _is_domain_allowed(cleaned_loc, cfg.allowed_meeting_domains):
            issues.append(
                ValidationIssue(
                    code="MEETING_LINK_UNTRUSTED",
                    level="WARNING",
                    message="Link họp nằm ngoài danh sách domain tin cậy (Google Meet, Zoom, MS Teams).",
                    field="locationOrLink",
                    requires_ack=True,
                )
            )

    return TimeValidationResult(
        issues=issues,
        formatted_time_range=formatted_range,
        formatted_date=formatted_date,
        duration_minutes=duration_mins,
        response_deadline=deadline,
        formatted_deadline=formatted_deadline,
    )
