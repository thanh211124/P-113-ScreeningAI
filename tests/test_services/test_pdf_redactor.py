"""Unit tests cho PyMuPDF PDF PII Redaction & Conditional Pre-signed URL route."""

from __future__ import annotations

import fitz

from src.main import app
from src.services.cv_parser import CandidatePII
from src.services.pdf_redactor import redact_pdf_pii


def _make_sample_cv_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)

    # Avatar image in top-right header area (60x70 px RGB pixmap)
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 60, 70), 0)
    pix.clear_with(120)
    page.insert_image(fitz.Rect(460, 30, 540, 120), pixmap=pix)

    page.insert_text((40, 50), "NGUYEN VAN BINH", fontsize=16)
    page.insert_text((40, 75), "Email: binh.nguyen@example.com", fontsize=11)
    page.insert_text((40, 95), "Phone: 0912 345 678", fontsize=11)
    page.insert_text((40, 115), "LinkedIn: https://linkedin.com/in/nguyenvanbinh", fontsize=11)
    page.insert_text((40, 135), "DOB: 15/08/1998", fontsize=11)
    page.insert_text((40, 220), "WORK EXPERIENCE", fontsize=13)
    page.insert_text((40, 245), "Senior Backend Engineer - Python, FastAPI, PostgreSQL, Golang, Angular", fontsize=11)

    page.insert_link(
        {
            "kind": fitz.LINK_URI,
            "from": fitz.Rect(40, 65, 260, 82),
            "uri": "mailto:binh.nguyen@example.com",
        }
    )

    doc.set_metadata({"author": "Nguyen Van Binh", "title": "CV_Nguyen_Van_Binh.pdf"})
    data = doc.tobytes()
    doc.close()
    return data


def test_redact_pdf_pii_permanently_erases_pii_streams_links_and_metadata():
    raw_pdf = _make_sample_cv_pdf()
    pii = CandidatePII(
        full_name="Nguyễn Văn Bình",
        email="binh.nguyen@example.com",
        phone="0912345678",
        linkedin_url="https://linkedin.com/in/nguyenvanbinh",
        date_of_birth_raw="15/08/1998",
    )

    redacted_bytes = redact_pdf_pii(raw_pdf, pii, masked_code="CAND-TEST1")
    assert len(redacted_bytes) > 0

    redacted_doc = fitz.open(stream=redacted_bytes, filetype="pdf")
    try:
        text = redacted_doc[0].get_text("text")
        assert "NGUYEN VAN BINH" not in text
        assert "binh.nguyen@example.com" not in text
        assert "0912 345 678" not in text
        assert "linkedin.com/in/nguyenvanbinh" not in text
        assert "15/08/1998" not in text

        # Professional / technical content remains intact
        assert "WORK EXPERIENCE" in text
        assert "Python" in text
        assert "FastAPI" in text
        assert "Golang" in text
        assert "Angular" in text

        # Mailto hyperlink is removed
        uris = [str(link.get("uri") or "") for link in redacted_doc[0].get_links()]
        assert not any("mailto:" in u for u in uris)

        # Metadata is scrubbed
        meta = redacted_doc.metadata or {}
        assert meta.get("author", "") == ""
        assert "Binh" not in (meta.get("title") or "")
    finally:
        redacted_doc.close()


def test_candidate_document_url_route_registered():
    paths = set(app.openapi()["paths"].keys())
    assert "/api/v1/candidates/{candidate_id}/document-url" in paths
    assert "/api/candidates/{candidate_id}/document-url" in paths
