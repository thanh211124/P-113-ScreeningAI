"""Deterministic RFC 5545 .ics calendar invite generator (CRLF, UTF-8 octet folding, UTC)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from src.services.interview_time_validator import ensure_tz_aware, format_interview_time_range


def escape_ics_text(value: str) -> str:
    """Escape backslash, semicolon, comma, and newlines per RFC 5545 §3.3.11."""
    text = value.replace("\\", "\\\\")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
    return text


def fold_ics_line(line: str, max_octets: int = 75) -> str:
    """Fold a content line at <= 75 UTF-8 octets without splitting multi-byte Vietnamese chars."""
    encoded = line.encode("utf-8")
    if len(encoded) <= max_octets:
        return line

    chunks: list[str] = []
    current_chars: list[str] = []
    current_bytes = 0
    limit = max_octets

    for ch in line:
        ch_bytes = len(ch.encode("utf-8"))
        if current_bytes + ch_bytes > limit and current_chars:
            chunks.append("".join(current_chars))
            current_chars = [" ", ch]
            current_bytes = 1 + ch_bytes
            limit = max_octets
        else:
            current_chars.append(ch)
            current_bytes += ch_bytes

    if current_chars:
        chunks.append("".join(current_chars))
    return "\r\n".join(chunks)


def build_interview_ics(
    *,
    uid: str,
    sequence: int,
    method: Literal["REQUEST", "CANCEL"] = "REQUEST",
    summary: str,
    description: str,
    location: str,
    start: datetime,
    end: datetime,
    dtstamp: datetime,
    organizer_email: str,
    organizer_name: str = "HR Team",
    attendee_email: str | None = None,
    attendee_name: str | None = None,
    tz_name: str = "Asia/Ho_Chi_Minh",
) -> bytes:
    """Build RFC 5545 .ics bytes using the exact same time formatter as email subject/body."""
    ensure_tz_aware(start, "start")
    ensure_tz_aware(end, "end")
    ensure_tz_aware(dtstamp, "dtstamp")

    s_utc = start.astimezone(UTC)
    e_utc = end.astimezone(UTC)
    stamp_utc = dtstamp.astimezone(UTC)

    formatted_range = format_interview_time_range(start, end, tz_name)
    full_desc = f"Thời gian: {formatted_range}\n{description}".strip()

    raw_lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//ScreeningAI P-113//Interview Invite//VI",
        "CALSCALE:GREGORIAN",
        f"METHOD:{method}",
        "BEGIN:VEVENT",
        f"UID:{escape_ics_text(uid)}",
        f"SEQUENCE:{sequence}",
        f"DTSTAMP:{stamp_utc:%Y%m%dT%H%M%SZ}",
        f"DTSTART:{s_utc:%Y%m%dT%H%M%SZ}",
        f"DTEND:{e_utc:%Y%m%dT%H%M%SZ}",
        f"SUMMARY:{escape_ics_text(summary)}",
        f"DESCRIPTION:{escape_ics_text(full_desc)}",
        f"LOCATION:{escape_ics_text(location)}",
        f"ORGANIZER;CN={escape_ics_text(organizer_name)}:mailto:{organizer_email}",
        f"STATUS:{'CANCELLED' if method == 'CANCEL' else 'CONFIRMED'}",
    ]
    if attendee_email:
        cn = escape_ics_text(attendee_name or attendee_email)
        raw_lines.append(
            f"ATTENDEE;CN={cn};ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:{attendee_email}"
        )
    raw_lines.extend(["END:VEVENT", "END:VCALENDAR"])

    folded = [fold_ics_line(ln) for ln in raw_lines]
    return ("\r\n".join(folded) + "\r\n").encode("utf-8")
