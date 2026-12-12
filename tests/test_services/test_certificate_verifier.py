"""Unit tests cho kiểm tra chứng chỉ đính kèm CV (ownership + hạn/điểm + đối chiếu yêu cầu JD)."""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, date, datetime

from src.models.campaign import JDSourceType
from src.services.certificate_verifier import (
    EMBEDDED_LINKS_HEADER,
    REQ_MENTIONED_ONLY,
    REQ_MET,
    REQ_MISSING,
    REQ_NEEDS_REVIEW,
    REQ_SCORE_BELOW,
    STATUS_NAME_MISMATCH,
    STATUS_UNCONFIRMED,
    STATUS_UNREADABLE,
    STATUS_VERIFIED,
    CertificateCheck,
    CertificateLink,
    CvCertificateMention,
    build_cv_certificate_anomalies,
    classify_url,
    collect_certificate_links,
    detect_certificate_type,
    evaluate_certificate_requirements,
    extract_cv_certificate_mentions,
    extract_holder_name,
    extract_score,
    has_certificate_issue,
    mask_credential_id,
    names_match,
    parse_date_loose,
    validity_years,
    verify_certificate,
)
from src.services.cv_parser import (
    CandidatePII,
    extract_embedded_links,
    group_flat_files_into_bundles,
    parse_cv_bundle,
    parse_cv_bytes,
    parse_cv_text,
    unpack_cv_zip_bundles,
)

REF = datetime(2026, 11, 28, tzinfo=UTC)
PII_AN = CandidatePII(
    full_name="Nguyễn Văn An",
    email="nguyenvanan@example.com",
    phone="0912345678",
    date_of_birth_raw="15/08/1998",
)
CV_AN = (
    "Họ và tên: Nguyễn Văn An\nEmail: nguyenvanan@example.com\nSĐT: 0912345678\n"
    "Kinh nghiệm làm việc:\n- 01/2021 - 12/2024: Backend Engineer dùng Python, FastAPI, PostgreSQL."
).encode()


def _verify(text: str, pii: CandidatePII = PII_AN, method: str = "folder"):
    return verify_certificate(text, pii=pii, file_hash="h", index=1, match_method=method, reference_date=REF)


# --- So khớp họ tên --------------------------------------------------------------------------------


def test_names_match_ignores_accents_order_and_missing_middle_name():
    assert names_match("NGUYEN VAN AN", "Nguyễn Văn An")
    assert names_match("An Nguyen Van", "Nguyễn Văn An")
    assert names_match("Nguyen An", "Nguyễn Văn An")
    assert not names_match("Nguyen Van", "Nguyễn Văn An")  # thiếu tên gọi → không đủ căn cứ
    assert not names_match("Nguyen Van Binh", "Nguyễn Văn An")
    assert not names_match("Tran Thi B", "Nguyễn Văn An")


def test_extract_holder_name_patterns():
    assert extract_holder_name("Certificate awarded to NGUYEN VAN AN for passing AWS") == "NGUYEN VAN AN"
    assert extract_holder_name("This is to certify that\nTrần Thị Bình\nhas completed") == "Trần Thị Bình"
    assert extract_holder_name("Họ và tên: Lê Văn Nam\nNgày sinh: 01/01/2000") == "Lê Văn Nam"
    assert extract_holder_name("Family Name: NGUYEN\nFirst Name(s): VAN AN\n") == "NGUYEN VAN AN"
    assert extract_holder_name("Chứng nhận ông Phạm Minh Khoa đã hoàn thành khóa học") == "Phạm Minh Khoa"
    # "Giấy chứng nhận hoàn thành khóa học" không phải tên người
    assert extract_holder_name("Giấy chứng nhận hoàn thành khóa học Python") is None
    assert extract_holder_name("presented to Emma Watson for excellence") == "Emma Watson"


# --- Ownership -------------------------------------------------------------------------------------


def test_certificate_with_matching_name_is_verified():
    check = _verify("Certificate of Achievement awarded to NGUYEN VAN AN for AWS Certified Solutions Architect.")
    assert check.status == STATUS_VERIFIED
    assert "name" in check.identifiers_matched
    assert check.cert_type and check.cert_type.startswith("AWS Certified")
    assert check.used_for_scoring


def test_certificate_of_another_person_is_name_mismatch():
    check = _verify("IELTS Test Report Form\nCandidate Name: TRAN THI BINH\nOverall Band Score: 8.0")
    assert check.status == STATUS_NAME_MISMATCH
    assert not check.used_for_scoring
    assert check.score == 8.0


def test_email_or_phone_match_verifies_certificate_without_name():
    assert _verify("Score Report TOEIC 850. Candidate Email: nguyenvanan@example.com.").status == STATUS_VERIFIED
    assert _verify("IELTS Band 7.5. Contact: 0912 345 678.").identifiers_matched == ["phone"]


def test_name_conflict_but_same_email_needs_review_not_rejected():
    check = _verify("Candidate Name: TRAN THI BINH\nEmail: nguyenvanan@example.com\nTOEIC 800")
    assert check.status == STATUS_UNCONFIRMED


def test_dob_conflict_downgrades_to_unconfirmed():
    check = _verify("Họ và tên: Nguyễn Văn An\nNgày sinh: 20/10/1999\nChứng chỉ TOEIC 800")
    assert check.status == STATUS_UNCONFIRMED
    assert any("Ngày sinh" in r for r in check.reasons)


def test_certificate_without_identity_is_unconfirmed():
    check = _verify("AWS Certified Developer - Associate. Validation Number: ABCD1234EFGH")
    assert check.status == STATUS_UNCONFIRMED
    assert check.credential_id_masked == "••••••••EFGH"


def test_scanned_certificate_is_unreadable():
    check = _verify("[Tệp đính kèm dạng bản scan/ảnh không đọc được chữ]", method="filename_name")
    assert check.status == STATUS_UNREADABLE
    assert "tên file" in check.reasons[0]


def test_anonymous_cv_cannot_confirm_holder():
    check = _verify("awarded to NGUYEN VAN AN", pii=CandidatePII())
    assert check.status == STATUS_UNCONFIRMED


# --- Hạn / điểm / mã ---------------------------------------------------------------------------------


def test_ielts_expiry_inferred_two_years_from_test_date():
    check = _verify("IELTS\nCandidate Name: NGUYEN VAN AN\nDate of Test: 10/01/2024\nOverall Band Score: 7.0")
    assert check.issue_date == "2024-01-10"
    assert check.expiry_date == "2026-01-10"
    assert check.expiry_inferred and check.is_expired


def test_explicit_expiry_date_not_expired():
    check = _verify("AWS Certified Solutions Architect awarded to Nguyen Van An\nExpiration Date: March 5, 2027")
    assert check.expiry_date == "2027-03-05"
    assert not check.is_expired and not check.expiry_inferred


def test_parse_date_formats():
    assert parse_date_loose("12/03/2024") == date(2024, 3, 12)
    assert parse_date_loose("2024-03-12") == date(2024, 3, 12)
    assert parse_date_loose("12 March 2024") == date(2024, 3, 12)
    assert parse_date_loose("ngày 5 tháng 6 năm 2023") == date(2023, 6, 5)
    assert parse_date_loose("Mar 2025") == date(2025, 3, 1)
    assert parse_date_loose("không có ngày") is None


def test_detect_type_and_score():
    assert detect_certificate_type("JLPT N2 Certificate") == "JLPT N2"
    assert detect_certificate_type("Bằng cử nhân Công nghệ thông tin") == "Bằng cử nhân"
    assert extract_score("Listening 450 Reading 400 Total Score: 850", "TOEIC") == 850
    assert extract_score("Overall Band Score 6.5", "IELTS") == 6.5
    assert extract_score("Band 12", "IELTS") is None  # ngoài thang điểm
    assert mask_credential_id("AB12") == "AB12"


# --- Đối chiếu yêu cầu JD -----------------------------------------------------------------------


def _check(cert_type: str, *, status: str = STATUS_VERIFIED, score: float | None = None, expired: bool = False, idx: int = 1):
    return CertificateCheck(
        file_hash=f"h{idx}", index=idx, status=status, cert_type=cert_type, score=score, is_expired=expired,
        searchable_text=cert_type.lower(),
    )


def test_requirements_score_and_ownership():
    jd = [
        {"name": "IELTS", "min_score": 6.5, "is_mandatory": True},
        {"name": "TOEIC", "min_score": 750, "is_mandatory": True},
        {"name": "AWS Solutions Architect", "min_score": None, "is_mandatory": False},
        {"name": "PMP", "min_score": None, "is_mandatory": True},
    ]
    checks = [
        _check("IELTS", score=7.0, idx=1),
        _check("TOEIC", score=600, idx=2),
        _check("AWS Certified Solutions Architect Associate", status=STATUS_UNCONFIRMED, idx=3),
    ]
    result = evaluate_certificate_requirements(jd, checks, cv_text="Có chứng chỉ PMP từ 2020")
    status = {it["name"]: it["status"] for it in result["items"]}
    assert status == {
        "IELTS": REQ_MET,
        "TOEIC": REQ_SCORE_BELOW,
        "AWS Solutions Architect": REQ_NEEDS_REVIEW,
        "PMP": REQ_MENTIONED_ONLY,
    }
    assert result["mandatoryUnmet"] == ["TOEIC", "PMP"]


def test_alternative_certificates_only_need_one():
    evidence = "IELTS 6.5 hoặc TOEIC 750 trở lên"
    jd = [
        {"name": "IELTS", "min_score": 6.5, "is_mandatory": True, "evidence": evidence},
        {"name": "TOEIC", "min_score": 750, "is_mandatory": True, "evidence": evidence},
    ]
    result = evaluate_certificate_requirements(jd, [_check("TOEIC", score=800)])
    assert {it["alternativeGroup"] for it in result["items"]} == {1}
    assert result["mandatoryUnmet"] == []


def test_foreign_or_expired_certificate_not_counted():
    jd = [{"name": "IELTS", "min_score": 6.0, "is_mandatory": True}]
    foreign = evaluate_certificate_requirements(jd, [_check("IELTS", status=STATUS_NAME_MISMATCH, score=8)])
    assert foreign["items"][0]["status"] == REQ_MISSING
    assert "người khác" in foreign["items"][0]["note"]
    expired = evaluate_certificate_requirements(jd, [_check("IELTS", score=7, expired=True)])
    assert expired["items"][0]["status"] == REQ_NEEDS_REVIEW
    assert has_certificate_issue([{"status": STATUS_VERIFIED, "isExpired": True}], None)
    assert not has_certificate_issue([{"status": STATUS_VERIFIED}], {"mandatoryUnmet": []})


# --- Tích hợp cv_parser --------------------------------------------------------------------------


def test_folder_zip_with_other_persons_certificate_is_excluded_and_masked():
    """Thư mục NguyenVanAn/ chứa chứng chỉ của người khác: không chấm, không lộ tên người khác cho LLM."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("NguyenVanAn/CV_NguyenVanAn.txt", CV_AN)
        zf.writestr("NguyenVanAn/IELTS.txt", "IELTS Test Report Form\nCandidate Name: TRAN THI BINH\nOverall Band Score: 8.0")
        zf.writestr("NguyenVanAn/AWS_Cert.txt", "AWS Certified Developer awarded to NGUYEN VAN AN. Skills: Docker")
        zf.writestr("Other/CV_X.txt", "Họ và tên: Lê Văn X\nKinh nghiệm làm việc:\n- 2020 - 2024: Java")
    bundles, _ = unpack_cv_zip_bundles(buf.getvalue())
    bundle = next(b for b in bundles if b.folder_name == "NguyenVanAn")

    parsed = parse_cv_bundle(*bundle.primary_file, bundle.attachments, reference_date=REF)
    by_type = {c.cert_type: c for c in parsed.certificate_checks}
    assert by_type["IELTS"].status == STATUS_NAME_MISMATCH
    assert by_type["AWS Certified Developer"].status == STATUS_VERIFIED

    assert "TRAN THI BINH" not in parsed.anonymized_text
    assert "Overall Band Score" not in parsed.anonymized_text  # nội dung chứng chỉ sai tên không gửi LLM
    assert "ĐÃ LOẠI" in parsed.anonymized_text
    assert "TRAN THI BINH" not in parsed.attachment_texts["IELTS.txt"]
    assert "IELTS.txt" not in parsed.anonymized_text  # tiêu đề khối dùng số thứ tự, không dùng tên file
    assert any("ghi tên người khác" in a for a in parsed.anomalies)

    stored = parsed.to_parsed_data()["certificate_checks"]
    assert {c["status"] for c in stored} == {STATUS_NAME_MISMATCH, STATUS_VERIFIED}
    assert all("TRAN" not in str(c) and "NGUYEN" not in str(c) for c in stored)


# =============================================================================
# Link chứng chỉ trong CV, link nhúng PDF/DOCX, chứng chỉ tự khai & hết hạn
# =============================================================================

CV_WITH_LINKS = """Họ và tên: Nguyễn Văn An
Email: nguyenvanan@example.com
LinkedIn: https://linkedin.com/in/nguyenvanan
Portfolio: https://nguyenvanan.dev
Kinh nghiệm làm việc:
- 01/2021 - 12/2024: Backend Engineer dùng Python, FastAPI, AWS.
Chứng chỉ:
- AWS Certified Solutions Architect: https://www.credly.com/users/nguyen-van-an/badges.
- Google Cloud badge: https://credly.com.verify-badge.xyz/abc123
- IELTS 7.0 (03/2022)
- Học thêm trên coursera.org
"""


def test_certificate_urls_are_masked_before_llm_and_numbered():
    parsed = parse_cv_text(CV_WITH_LINKS, reference_date=REF)
    anon = parsed.anonymized_text
    assert "nguyen-van-an" not in anon and "credly.com/users" not in anon
    assert "[CERT_LINK #1: credly.com]." in anon  # giữ dấu chấm cuối câu
    assert "[CERT_LINK #2: nền tảng chưa xác định]" in anon
    assert "nguyenvanan.dev" not in anon and "Portfolio: [LINK]" in anon
    assert "[LINKEDIN]" in anon  # bộ che LinkedIn cũ vẫn hoạt động
    assert "coursera.org" in anon  # chỉ nhắc tên trang, không phải link xác thực

    links = {lk.index: lk for lk in parsed.certificate_links}
    assert links[1].platform == "Credly" and not links[1].is_suspicious
    assert links[1].cert_type and links[1].cert_type.startswith("AWS Certified")
    assert links[2].is_suspicious and links[2].imitates == "Credly" and links[2].host is None
    stored = parsed.to_parsed_data()["certificate_links"]
    assert all("url" not in lk and "nguyen" not in str(lk) for lk in stored)

    # Endpoint sau Shortlist đọc lại URL đầy đủ từ văn bản gốc với cùng số thứ tự
    full = collect_certificate_links(parsed.raw_text)
    assert [(lk.index, lk.url) for lk in full] == [
        (1, "https://www.credly.com/users/nguyen-van-an/badges"),
        (2, "https://credly.com.verify-badge.xyz/abc123"),
    ]


def test_classify_url_exact_domain_and_hints():
    assert classify_url("https://www.credly.com/badges/abc")["platform"] == "Credly"
    assert classify_url("credly.com/badges/abc")["kind"] == "cert"
    assert classify_url("https://credly.com")["kind"] == "skip"
    assert classify_url("https://evilcredly.com/badges/x")["suspicious"] is True
    assert classify_url("https://myschool.edu.vn/verify/123")["kind"] == "cert"  # đường dẫn có 'verify'
    assert classify_url("https://myblog.dev/posts/1")["kind"] == "other"
    assert classify_url("https://github.com/an")["kind"] == "skip"


def test_pdf_embedded_link_is_extracted_and_stored_privately():
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((40, 60), "Ho va ten: Nguyen Van An", fontsize=11)
    page.insert_text((40, 80), "Kinh nghiem lam viec: 01/2021 - 12/2024 Backend Engineer Python", fontsize=11)
    page.insert_text((40, 100), "AWS Certified Developer - Xem chung chi", fontsize=11)
    rect = pymupdf.Rect(38, 88, 300, 104)
    page.insert_link({"kind": pymupdf.LINK_URI, "from": rect, "uri": "https://www.credly.com/badges/xyz-789"})
    pdf_bytes = doc.tobytes()
    doc.close()

    assert extract_embedded_links(pdf_bytes, JDSourceType.PDF)[0][0] == "https://www.credly.com/badges/xyz-789"
    parsed = parse_cv_bytes("cv.pdf", pdf_bytes, reference_date=REF)
    link = parsed.certificate_links[0]
    assert link.source == "embedded" and link.platform == "Credly"
    assert link.cert_type and link.cert_type.startswith("AWS Certified")
    assert "xyz-789" not in parsed.anonymized_text
    assert EMBEDDED_LINKS_HEADER in parsed.raw_text
    assert collect_certificate_links(parsed.raw_text)[0].url == "https://www.credly.com/badges/xyz-789"


def test_docx_hyperlink_is_extracted():
    rels = (
        '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId9" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
        'Target="https://www.credly.com/badges/abc&amp;x=1" TargetMode="External"/></Relationships>'
    )
    document = (
        '<w:document xmlns:w="w" xmlns:r="r"><w:body><w:p><w:hyperlink r:id="rId9"><w:r><w:t>Chứng chỉ AWS</w:t>'
        "</w:r></w:hyperlink></w:p></w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/_rels/document.xml.rels", rels)
        zf.writestr("word/document.xml", document)
    assert extract_embedded_links(buf.getvalue(), JDSourceType.DOCX) == [
        ("https://www.credly.com/badges/abc&x=1", "Chứng chỉ AWS")
    ]


def test_validity_table():
    assert validity_years("IELTS") == 2
    assert validity_years("AWS Certified Solutions Architect") == 3
    assert validity_years("PMP") == 3
    assert validity_years("JLPT N2") is None
    assert validity_years("Bằng cử nhân") is None


def test_cv_mentions_expiry_and_latest_version_wins():
    text = (
        "Chứng chỉ:\n- IELTS 7.0 (03/2022)\n- AWS Certified Solutions Architect 2020\n"
        "- AWS Certified Solutions Architect 2024\n- JLPT N2 2015\n- PMP (03/2023 - 03/2026)\n"
        "Học vấn: Cử nhân CNTT 2016 - 2020"
    )
    mentions = extract_cv_certificate_mentions(text, reference_date=REF)
    by_line = {m.line: m for m in mentions}
    ielts = by_line["- IELTS 7.0 (03/2022)"]
    assert ielts.score == 7.0 and ielts.issue_date == "2022-03-31" and ielts.date_precision == "month"
    assert ielts.expiry_date == "2024-03-31" and ielts.expiry_inferred and ielts.is_expired
    assert by_line["- AWS Certified Solutions Architect 2020"].superseded
    aws_new = by_line["- AWS Certified Solutions Architect 2024"]
    assert not aws_new.superseded and aws_new.expiry_date == "2027-12-31" and not aws_new.is_expired
    jlpt = by_line["- JLPT N2 2015"]
    assert jlpt.expiry_date is None and not jlpt.is_expired
    pmp = by_line["- PMP (03/2023 - 03/2026)"]
    assert pmp.expiry_date == "2026-03-31" and not pmp.expiry_inferred and pmp.is_expired
    assert all(not m.cert_type.startswith("Bằng") for m in mentions)

    anomalies = build_cv_certificate_anomalies(mentions, [])
    assert any("IELTS" in a and "ước tính đã hết hạn" in a for a in anomalies)
    assert not any("Solutions Architect" in a for a in anomalies)  # bản 2020 bị thay bằng bản 2024


def test_expired_cv_mention_is_fine_when_valid_attachment_exists():
    mention = CvCertificateMention(index=1, cert_type="IELTS", line="IELTS 7.0 2021", score=7.0, is_expired=True)
    fresh = _check("IELTS", score=6.5)
    anomalies = build_cv_certificate_anomalies([mention], [], [fresh])
    assert not any("hết hạn" in a for a in anomalies)
    assert any("CV ghi điểm 7 nhưng tệp đính kèm #1 ghi 6.5" in a for a in anomalies)  # tự khai cao hơn giấy tờ


def test_requirements_accept_expired_links_and_self_declared():
    expired_att = _check("IELTS", score=7.0, expired=True)
    strict = [{"name": "IELTS", "min_score": 6.5, "is_mandatory": True}]
    lenient = [{**strict[0], "accept_expired": True}]
    assert evaluate_certificate_requirements(strict, [expired_att])["items"][0]["status"] == REQ_NEEDS_REVIEW
    ok = evaluate_certificate_requirements(lenient, [expired_att])["items"][0]
    assert ok["status"] == REQ_MET and "JD chấp nhận" in ok["note"] and ok["acceptExpired"]

    link = CertificateLink(
        index=1,
        url="u",
        host="credly.com",
        platform="Credly",
        context="AWS Certified Developer [CERT_LINK #1: credly.com]",
        cert_type="AWS Certified Developer",
    )
    aws_req = [{"name": "AWS Developer", "min_score": None, "is_mandatory": True}]
    item = evaluate_certificate_requirements(aws_req, [], links=[link])["items"][0]
    assert item["status"] == REQ_NEEDS_REVIEW and item["evidence"] == "link" and "Credly" in item["note"]

    old = CvCertificateMention(
        index=1, cert_type="IELTS", line="IELTS 7.0 (03/2022)", score=7.0,
        expiry_date="2024-03-01", expiry_inferred=True, is_expired=True,
    )
    assert evaluate_certificate_requirements(strict, [], mentions=[old])["items"][0]["status"] == REQ_NEEDS_REVIEW
    assert evaluate_certificate_requirements(lenient, [], mentions=[old])["items"][0]["status"] == REQ_MENTIONED_ONLY
    low = CvCertificateMention(index=1, cert_type="IELTS", line="IELTS 6.0", score=6.0)
    assert evaluate_certificate_requirements(strict, [], mentions=[low])["items"][0]["status"] == REQ_SCORE_BELOW


def test_certificate_links_endpoint_is_registered():
    from src.main import app

    paths = set(app.openapi()["paths"].keys())
    assert "/api/campaigns/{target_id}/screenings/{screening_id}/certificate-links" in paths


def test_bundle_without_attachments_still_reports_cv_certificate_anomalies():
    parsed = parse_cv_bundle("CV_An.txt", CV_WITH_LINKS.encode(), [], reference_date=REF)
    assert any("link xác thực #2 giả dạng Credly" in a for a in parsed.anomalies)
    assert any(a.startswith("Chứng chỉ trong CV (IELTS)") for a in parsed.anomalies)
    assert has_certificate_issue([], None, parsed.to_parsed_data()["certificate_links"])


def test_flat_batch_same_name_candidates_is_ambiguous():
    cv_template = "Họ và tên: Nguyễn Văn An\nEmail: {email}\nKinh nghiệm làm việc:\n- 2021 - 2024: Python"
    files = [
        ("CV_1.txt", cv_template.format(email="an1@example.com").encode()),
        ("CV_2.txt", cv_template.format(email="an2@example.com").encode()),
        ("AWS_Certificate.txt", b"AWS Certified Developer awarded to NGUYEN VAN AN."),
    ]
    ambiguous: list[str] = []
    bundles, unmatched = group_flat_files_into_bundles(files, ambiguous=ambiguous)
    assert ambiguous == ["AWS_Certificate.txt"]
    assert [n for n, _ in unmatched] == ["AWS_Certificate.txt"]
    assert all(not b.attachments for b in bundles)
