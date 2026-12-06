"""Safe deterministic template variable substitution & SSTI/PII scanner (No Jinja, No LLM, No DB)."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Literal
from urllib.parse import urlparse

ALLOWED_TEMPLATE_VARIABLES: frozenset[str] = frozenset(
    {
        "candidate.name",
        "candidate.salutation",
        "company.name",
        "position.title",
        "interview.round",
        "interview.date",
        "interview.time_range",
        "interview.duration",
        "interview.mode",
        "interview.link",
        "interview.location",
        "interview.interviewers",
        "interview.early_note",
        "interview.deadline",
        "hr.name",
        "hr.contact",
    }
)

_SSTI_FORBIDDEN_RE = re.compile(r"\{%|\{#|\$\{")
_TOKEN_RE = re.compile(r"\{\{([^{}]*)\}\}")
_VALID_VAR_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HEADER_LINEBREAK_RE = re.compile(r"[\r\n]+")

_EMAIL_SCAN_RE = re.compile(r"\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}\b")
_PHONE_SCAN_RE = re.compile(r"(?<![\d.])(?:\(\+?84\)|\+?84|0)(?:[\s.\-]?\d){8,10}\b")
_DATE_SCAN_RE = re.compile(r"\b([0-3]?\d/[01]?\d/(?:19|20)\d{2})\b")
_TIME_SCAN_RE = re.compile(r"\b([01]?\d|2[0-3]):[0-5]\d\b")

ALLOWED_HTML_TAGS: frozenset[str] = frozenset(
    {"p", "br", "strong", "b", "em", "i", "u", "ul", "ol", "li", "a", "span", "div", "h3", "h4"}
)
VOID_HTML_TAGS: frozenset[str] = frozenset({"br"})


@dataclass(frozen=True)
class TemplateIssue:
    code: str
    level: Literal["ERROR", "WARNING", "INFO"]
    message: str
    field: str = "bodyTpl"
    requires_ack: bool = False


@dataclass(frozen=True)
class RenderedEmailResult:
    subject: str
    body_text: str
    body_html: str
    issues: list[TemplateIssue] = field(default_factory=list)
    used_variables: tuple[str, ...] = ()

    @property
    def has_errors(self) -> bool:
        return any(item.level == "ERROR" for item in self.issues)


class _SafeHTMLSanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style", "iframe", "object", "embed"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0 or t not in ALLOWED_HTML_TAGS:
            return
        if t == "a":
            href = ""
            for k, v in attrs:
                if k.lower() == "href" and v:
                    parsed = urlparse(v.strip())
                    if parsed.scheme in ("http", "https", "mailto"):
                        href = html.escape(v.strip(), quote=True)
                    break
            if href:
                self._chunks.append(f'<a href="{href}" rel="noopener noreferrer">')
            else:
                self._chunks.append("<a>")
        else:
            self._chunks.append(f"<{t}>")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "iframe", "object", "embed"):
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0 or t not in ALLOWED_HTML_TAGS or t in VOID_HTML_TAGS:
            return
        self._chunks.append(f"</{t}>")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._chunks.append(html.escape(data, quote=False))

    def handle_entityref(self, name: str) -> None:
        if self._skip_depth == 0:
            self._chunks.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self._skip_depth == 0:
            self._chunks.append(f"&#{name};")

    def get_html(self) -> str:
        return "".join(self._chunks)


def sanitize_html_fragment(raw_html: str) -> str:
    sanitizer = _SafeHTMLSanitizer()
    sanitizer.feed(raw_html)
    sanitizer.close()
    return sanitizer.get_html()


def strip_control_chars(text: str) -> str:
    return _CONTROL_CHARS_RE.sub("", text)


def sanitize_header_text(text: str) -> str:
    cleaned = strip_control_chars(text)
    return _HEADER_LINEBREAK_RE.sub(" ", cleaned).strip()


def scan_template_syntax(
    template: str,
    *,
    field_name: str,
) -> tuple[list[str], list[TemplateIssue]]:
    """Validate template syntax without executing expressions; return (used_vars, issues)."""
    issues: list[TemplateIssue] = []
    used_vars: list[str] = []

    if _SSTI_FORBIDDEN_RE.search(template):
        issues.append(
            TemplateIssue(
                code="UNKNOWN_VARIABLE",
                level="ERROR",
                message="Khuôn email chứa cú pháp điều khiển không được phép ({%, {#, ${).",
                field=field_name,
            )
        )

    # Strip valid/matched {{...}} first to detect dangling {{ or }}
    stripped = _TOKEN_RE.sub("", template)
    if "{{" in stripped or "}}" in stripped:
        issues.append(
            TemplateIssue(
                code="UNKNOWN_VARIABLE",
                level="ERROR",
                message="Khuôn email có dấu ngoặc biến {{ hoặc }} không đóng cặp hợp lệ.",
                field=field_name,
            )
        )

    seen_unknown: set[str] = set()
    for match in _TOKEN_RE.finditer(template):
        raw_expr = match.group(1).strip()
        if not raw_expr or not _VALID_VAR_NAME_RE.match(raw_expr) or raw_expr not in ALLOWED_TEMPLATE_VARIABLES:
            if raw_expr not in seen_unknown:
                seen_unknown.add(raw_expr)
                issues.append(
                    TemplateIssue(
                        code="UNKNOWN_VARIABLE",
                        level="ERROR",
                        message=f"Biến mẫu không hợp lệ hoặc không nằm trong allowlist: {{{{{raw_expr}}}}}.",
                        field=field_name,
                    )
                )
        else:
            if raw_expr not in used_vars:
                used_vars.append(raw_expr)

    return used_vars, issues


def scan_hardcoded_time_and_foreign_pii(
    template_text: str,
    *,
    expected_date_ddmmyyyy: str | None = None,
    expected_time_range: str | None = None,
    allowed_emails: set[str] | None = None,
    allowed_phones: set[str] | None = None,
) -> list[TemplateIssue]:
    """Detect hardcoded dates/times or stray email/phone numbers inside HR-edited templates."""
    issues: list[TemplateIssue] = []

    if expected_date_ddmmyyyy or expected_time_range:
        dates = _DATE_SCAN_RE.findall(template_text)
        times = _TIME_SCAN_RE.findall(template_text)
        mismatch = False
        for d in dates:
            if expected_date_ddmmyyyy and d != expected_date_ddmmyyyy:
                mismatch = True
                break
        if not mismatch and times and expected_time_range:
            for t in times:
                if t not in expected_time_range:
                    mismatch = True
                    break
        if mismatch:
            issues.append(
                TemplateIssue(
                    code="HARDCODED_TIME_MISMATCH",
                    level="WARNING",
                    message="Nội dung mẫu có chứa ngày/giờ gõ cứng không khớp với lịch phỏng vấn hiện tại.",
                    field="bodyTpl",
                    requires_ack=True,
                )
            )

    allowed_email_set = {e.strip().lower() for e in (allowed_emails or set()) if e}
    allowed_phone_digits = {re.sub(r"\D", "", p) for p in (allowed_phones or set()) if p}

    found_foreign_pii = False
    for em in _EMAIL_SCAN_RE.findall(template_text):
        if em.lower() not in allowed_email_set:
            found_foreign_pii = True
            break
    if not found_foreign_pii:
        for ph in _PHONE_SCAN_RE.findall(template_text):
            digits = re.sub(r"\D", "", ph)
            if digits and digits not in allowed_phone_digits:
                found_foreign_pii = True
                break

    if found_foreign_pii:
        issues.append(
            TemplateIssue(
                code="FOREIGN_PII_SUSPECTED",
                level="WARNING",
                message="Phát hiện email hoặc số điện thoại gõ trực tiếp trong nội dung — kiểm tra tránh lẫn thông tin ứng viên khác.",
                field="bodyTpl",
                requires_ack=True,
            )
        )

    return issues


def _render_single_pass(
    template: str,
    values: dict[str, str],
    *,
    escape_html_values: bool,
    field_name: str,
    issues: list[TemplateIssue],
    missing_reported: set[str],
) -> str:
    def _replace(match: re.Match[str]) -> str:
        key = match.group(1).strip()
        if key not in ALLOWED_TEMPLATE_VARIABLES:
            return match.group(0)
        val = values.get(key)
        if val is None or not str(val).strip():
            if key not in missing_reported:
                missing_reported.add(key)
                issues.append(
                    TemplateIssue(
                        code="MISSING_VALUE",
                        level="ERROR",
                        message=f"Thiếu dữ liệu cho biến bắt buộc {{{{{key}}}}}.",
                        field=field_name,
                    )
                )
            return ""
        clean_val = strip_control_chars(str(val))
        return html.escape(clean_val, quote=True) if escape_html_values else clean_val

    return _TOKEN_RE.sub(_replace, template)


def render_email_template(
    *,
    subject_tpl: str,
    body_tpl: str,
    variables: dict[str, str],
    mode: Literal["online", "offline"] = "online",
    expected_date_ddmmyyyy: str | None = None,
    expected_time_range: str | None = None,
    allowed_emails: set[str] | None = None,
    allowed_phones: set[str] | None = None,
) -> RenderedEmailResult:
    """Render subject + plain text + safe HTML body in one non-recursive pass."""
    issues: list[TemplateIssue] = []
    subj_vars, subj_syntax_issues = scan_template_syntax(subject_tpl, field_name="subjectTpl")
    body_vars, body_syntax_issues = scan_template_syntax(body_tpl, field_name="bodyTpl")
    issues.extend(subj_syntax_issues)
    issues.extend(body_syntax_issues)

    used_vars = tuple(dict.fromkeys([*subj_vars, *body_vars]))

    if mode == "online" and "interview.link" not in body_vars:
        issues.append(
            TemplateIssue(
                code="TEMPLATE_MISSING_LINK",
                level="WARNING",
                message="Buổi phỏng vấn Online nhưng nội dung mẫu chưa có biến {{interview.link}}.",
                field="bodyTpl",
                requires_ack=True,
            )
        )

    issues.extend(
        scan_hardcoded_time_and_foreign_pii(
            f"{subject_tpl}\n{body_tpl}",
            expected_date_ddmmyyyy=expected_date_ddmmyyyy,
            expected_time_range=expected_time_range,
            allowed_emails=allowed_emails,
            allowed_phones=allowed_phones,
        )
    )

    missing_reported: set[str] = set()
    rendered_subject = sanitize_header_text(
        _render_single_pass(
            subject_tpl,
            variables,
            escape_html_values=False,
            field_name="subjectTpl",
            issues=issues,
            missing_reported=missing_reported,
        )
    )
    rendered_plain = strip_control_chars(
        _render_single_pass(
            body_tpl,
            variables,
            escape_html_values=False,
            field_name="bodyTpl",
            issues=issues,
            missing_reported=missing_reported,
        )
    )
    escaped_body_tpl = html.escape(strip_control_chars(body_tpl), quote=False)
    rendered_html_inner = _render_single_pass(
        escaped_body_tpl,
        variables,
        escape_html_values=True,
        field_name="bodyTpl",
        issues=issues,
        missing_reported=missing_reported,
    ).replace("\n", "<br>\n")
    rendered_html = (
        '<!DOCTYPE html><html lang="vi"><meta charset="utf-8"><body>'
        f'<div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.6;color:#111827">{rendered_html_inner}</div>'
        "</body></html>"
    )

    return RenderedEmailResult(
        subject=rendered_subject,
        body_text=rendered_plain,
        body_html=rendered_html,
        issues=issues,
        used_variables=used_vars,
    )
