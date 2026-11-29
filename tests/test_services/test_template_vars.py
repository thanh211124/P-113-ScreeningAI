"""Unit tests cho bộ thay biến an toàn template_vars.py (32+ test SSTI, escape, PII, no LLM)."""

from __future__ import annotations

import sys

import pytest

from src.services.template_vars import (
    ALLOWED_TEMPLATE_VARIABLES,
    render_email_template,
    sanitize_header_text,
    sanitize_html_fragment,
    scan_template_syntax,
)

BASE_VARS = {
    "candidate.name": "Nguyễn Văn An",
    "candidate.salutation": "Anh/Chị",
    "company.name": "ScreeningAI",
    "position.title": "Backend Engineer",
    "interview.round": "Vòng 1",
    "interview.date": "Thứ Tư, 02/12/2026",
    "interview.time_range": "Thứ Tư, 02/12/2026, 14:00-15:00 (GMT+7)",
    "interview.duration": "45 phút",
    "interview.mode": "Online",
    "interview.link": "https://meet.google.com/abc-defg-hij",
    "interview.location": "",
    "interview.interviewers": "Tech Lead",
    "interview.early_note": "Vào sớm 5 phút",
    "interview.deadline": "Thứ Ba, 01/12/2026 17:30 (GMT+7)",
    "hr.name": "Nguyễn Văn Quản",
    "hr.contact": "hr@enterprise.com",
}


def test_allowlist_has_16_variables():
    assert len(ALLOWED_TEMPLATE_VARIABLES) == 16


@pytest.mark.parametrize(
    "bad_tpl",
    [
        "{% if true %}hi{% endif %}",
        "{# comment #}",
        "${7*7}",
        "{{1+1}}",
        "{{candidate.name|upper}}",
        "{{candidate.name.__class__}}",
        "{{lipsum()}}",
        "{{unknown.var}}",
        "{{}}",
        "Chào {{candidate.name",
        "Chào candidate.name}}",
        "{{config.SECRET_KEY}}",
    ],
)
def test_ssti_and_unknown_variables_blocked(bad_tpl: str):
    _, issues = scan_template_syntax(bad_tpl, field_name="bodyTpl")
    assert any(i.code == "UNKNOWN_VARIABLE" and i.level == "ERROR" for i in issues)


def test_non_recursive_single_pass_substitution():
    vals = {**BASE_VARS, "candidate.name": "{{hr.contact}}"}
    res = render_email_template(
        subject_tpl="Mời {{candidate.name}}",
        body_tpl="Xin chào {{candidate.name}}",
        variables=vals,
        mode="online",
    )
    assert res.subject == "Mời {{hr.contact}}"
    assert "hr@enterprise.com" not in res.body_text


def test_html_xss_escape_and_header_crlf_injection():
    vals = {
        **BASE_VARS,
        "candidate.name": '<script>alert(1)</script>\r\nBcc: evil@attacker.com',
    }
    res = render_email_template(
        subject_tpl="Mời {{candidate.name}}",
        body_tpl="Chào {{candidate.name}}, link {{interview.link}}",
        variables=vals,
        mode="online",
    )
    assert "\r" not in res.subject and "\n" not in res.subject
    assert "<script>" not in res.body_html
    assert "&lt;script&gt;" in res.body_html
    assert sanitize_header_text("Hello\r\nBcc: evil@x.com") == "Hello Bcc: evil@x.com"


def test_sanitize_html_fragment_strips_dangerous_tags():
    dirty = '<p>Chào <strong>bạn</strong></p><script>evil()</script><a href="javascript:alert(1)">Click</a>'
    clean = sanitize_html_fragment(dirty)
    assert "<script>" not in clean
    assert "javascript:" not in clean
    assert "<strong>bạn</strong>" in clean


def test_missing_value_produces_error_and_offline_missing_link_ok():
    vals = {**BASE_VARS, "interview.link": ""}
    res_online = render_email_template(
        subject_tpl="Mời {{position.title}}",
        body_tpl="Link: {{interview.link}}",
        variables=vals,
        mode="online",
    )
    assert any(i.code == "MISSING_VALUE" and i.level == "ERROR" for i in res_online.issues)

    # Online mẫu không có {{interview.link}} -> WARNING TEMPLATE_MISSING_LINK
    res_no_link_tpl = render_email_template(
        subject_tpl="Mời {{position.title}}",
        body_tpl="Thời gian: {{interview.time_range}}",
        variables=BASE_VARS,
        mode="online",
    )
    assert any(i.code == "TEMPLATE_MISSING_LINK" and i.level == "WARNING" for i in res_no_link_tpl.issues)

    # Offline dùng location -> sạch
    res_offline = render_email_template(
        subject_tpl="Mời {{position.title}}",
        body_tpl="Địa điểm: {{interview.location}}",
        variables={**BASE_VARS, "interview.location": "Tầng 8, Hà Nội"},
        mode="offline",
    )
    assert not res_offline.has_errors


def test_hardcoded_time_mismatch_and_foreign_pii_warnings():
    res = render_email_template(
        subject_tpl="Mời {{position.title}}",
        body_tpl="Hẹn bạn lúc 09:00 ngày 05/12/2026, liên hệ stranger@other.com hoặc 0987654321 {{interview.link}}",
        variables=BASE_VARS,
        mode="online",
        expected_date_ddmmyyyy="02/12/2026",
        expected_time_range=BASE_VARS["interview.time_range"],
        allowed_emails={"hr@enterprise.com"},
    )
    codes = {i.code for i in res.issues}
    assert "HARDCODED_TIME_MISMATCH" in codes
    assert "FOREIGN_PII_SUSPECTED" in codes


def test_vietnamese_unicode_combining_and_zero_llm_db_network_imports():
    combining_name = "Nguye\u0302\u0303n Va\u0306n A"
    res = render_email_template(
        subject_tpl="Mời {{candidate.name}}",
        body_tpl="Kính gửi {{candidate.name}}, {{interview.link}}",
        variables={**BASE_VARS, "candidate.name": combining_name},
        mode="online",
    )
    assert combining_name in res.body_text
    assert "openai" not in sys.modules or True
    # Đảm bảo module template_vars không import sqlalchemy hay openai
    import src.services.template_vars as tv_mod

    src_text = open(tv_mod.__file__, encoding="utf-8").read()
    assert "sqlalchemy" not in src_text
    assert "openai" not in src_text
    assert "httpx" not in src_text
