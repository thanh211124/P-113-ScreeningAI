"""Unit tests cho PyMuPDF PDF PII Redaction & Conditional Pre-signed URL route."""

from __future__ import annotations

import pymupdf
import pytest

from src.main import app
from src.services.cv_parser import CandidatePII
from src.services.pdf_redactor import redact_pdf_pii


def _make_sample_cv_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)

    # Avatar image in top-right header area (60x70 px RGB pixmap)
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 70), 0)
    pix.clear_with(120)
    page.insert_image(pymupdf.Rect(460, 30, 540, 120), pixmap=pix)

    page.insert_text((40, 50), "NGUYEN VAN BINH", fontsize=16)
    page.insert_text((40, 75), "Email: binh.nguyen@example.com", fontsize=11)
    page.insert_text((40, 95), "Phone: 0912 345 678", fontsize=11)
    page.insert_text((40, 115), "LinkedIn: https://linkedin.com/in/nguyenvanbinh", fontsize=11)
    page.insert_text((40, 135), "DOB: 15/08/1998", fontsize=11)
    page.insert_text((40, 220), "WORK EXPERIENCE", fontsize=13)
    page.insert_text((40, 245), "Senior Backend Engineer - Python, FastAPI, PostgreSQL, Golang, Angular", fontsize=11)

    page.insert_link(
        {
            "kind": pymupdf.LINK_URI,
            "from": pymupdf.Rect(40, 65, 260, 82),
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

    redacted_doc = pymupdf.open(stream=redacted_bytes, filetype="pdf")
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


def test_redact_pdf_removes_certificate_and_personal_links():
    """Bản ẩn danh Vòng 1: không còn link ra ngoài nào bấm được; URL chứng chỉ/portfolio in ra chữ bị phủ đen."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((40, 50), "NGUYEN VAN BINH", fontsize=16)
    page.insert_text((40, 220), "CERTIFICATIONS", fontsize=13)
    page.insert_text((40, 245), "AWS Certified Developer - Xem chung chi", fontsize=11)
    page.insert_text((40, 265), "Badge: https://www.credly.com/users/nguyen-van-binh/badges", fontsize=11)
    page.insert_text((40, 285), "Portfolio: https://binhdev.io/projects", fontsize=11)
    page.insert_text((40, 305), "Hoc them tren coursera.org - Python, FastAPI", fontsize=11)
    page.insert_text((40, 325), "Profile: nguyen-van-binh", fontsize=11)  # phần đuôi URL bị xuống dòng
    # Chữ "Xem chung chi" gắn link ẩn tới Credly (URL chứa họ tên)
    page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(40, 233, 300, 249),
                      "uri": "https://www.credly.com/users/nguyen-van-binh/badges/abc"})
    page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(40, 293, 300, 309), "uri": "https://www.coursera.org"})
    raw_pdf = doc.tobytes()
    doc.close()

    redacted = pymupdf.open(stream=redact_pdf_pii(raw_pdf, CandidatePII(full_name="Nguyễn Văn Bình")), filetype="pdf")
    try:
        page = redacted[0]
        assert [lk for lk in page.get_links() if lk.get("uri")] == []
        text = page.get_text("text")
        assert "credly.com/users" not in text
        assert "nguyen-van-binh" not in text
        assert "binhdev.io" not in text
        # Chữ chuyên môn và chữ gắn link (không phải PII) vẫn giữ để recruiter đọc
        assert "AWS Certified Developer" in text
        assert "Xem chung chi" in text
        assert "coursera.org" in text and "FastAPI" in text
    finally:
        redacted.close()


def test_candidate_document_url_route_registered():
    paths = set(app.openapi()["paths"].keys())
    assert "/api/v1/candidates/{candidate_id}/document-url" in paths
    assert "/api/candidates/{candidate_id}/document-url" in paths


def test_redact_pdf_pii_rejects_oversized_or_too_many_pages():
    import pytest

    from src.services.pdf_redactor import MAX_REDACTION_PAGES, MAX_REDACTION_PDF_BYTES

    pii = CandidatePII(full_name="Nguyễn Văn Bình", email="binh@example.com")

    # 1. Oversized bytes guard
    with pytest.raises(ValueError, match="giới hạn dung lượng"):
        redact_pdf_pii(b"x" * (MAX_REDACTION_PDF_BYTES + 1), pii)

    # 2. Too many pages guard
    doc = pymupdf.open()
    for _ in range(MAX_REDACTION_PAGES + 1):
        doc.new_page()
    too_many_pages_bytes = doc.tobytes()
    doc.close()

    with pytest.raises(ValueError, match="quá nhiều trang"):
        redact_pdf_pii(too_many_pages_bytes, pii)


@pytest.mark.asyncio
async def test_ensure_redacted_pdf_key_single_flight_deduplicates_concurrent_requests():
    import asyncio
    import uuid
    from types import SimpleNamespace

    from src.api.screenings import _ensure_redacted_pdf_key

    raw_pdf = _make_sample_cv_pdf()
    resume_id = uuid.uuid4()
    job_id = uuid.uuid4()
    candidate_id = uuid.uuid4()
    shared_resume = SimpleNamespace(id=resume_id, parsed_data={})

    class FakeDB:
        def __init__(self):
            self.commits = 0

        async def get(self, _model, _pk, **_kwargs):
            return shared_resume

        async def scalar(self, *_args, **_kwargs):
            return None

        async def commit(self):
            self.commits += 1

    class FakeStorage:
        def __init__(self):
            self.downloads = 0
            self.uploads = 0

        async def download_file_bytes(self, _key: str) -> bytes:
            self.downloads += 1
            await asyncio.sleep(0.05)
            return raw_pdf

        async def upload_file_at_key(self, _data: bytes, _key: str, _ctype: str) -> dict:
            self.uploads += 1
            return {"s3_key": _key}

    storage = FakeStorage()
    db = FakeDB()

    def _make_record():
        return SimpleNamespace(
            job_id=job_id,
            candidate_id=candidate_id,
            masked_code="CAND-RACE",
            candidate=SimpleNamespace(
                full_name="Nguyễn Văn Bình",
                email="binh.nguyen@example.com",
                phone="0912345678",
                address=None,
                linkedin_url=None,
                github_url=None,
                gender=None,
            ),
            resume=SimpleNamespace(id=resume_id, parsed_data={}),
        )

    results = await asyncio.gather(
        *[
            _ensure_redacted_pdf_key(
                db,
                _make_record(),
                storage,
                source_s3_key="campaigns/1/orig.pdf",
            )
            for _ in range(4)
        ]
    )

    expected_key = f"resumes/{job_id}/{candidate_id}/redacted.pdf"
    assert results == [expected_key] * 4
    assert storage.downloads == 1
    assert storage.uploads == 1
    assert db.commits == 1

    from src.api.screenings import _REDACTION_LOCKS

    assert (resume_id, "redacted_s3_key") not in _REDACTION_LOCKS


@pytest.mark.asyncio
async def test_ensure_redacted_pdf_key_cleans_up_refcounted_lock_on_error():
    import uuid
    from types import SimpleNamespace

    from src.api.screenings import _REDACTION_LOCKS, _ensure_redacted_pdf_key

    resume_id = uuid.uuid4()
    job_id = uuid.uuid4()
    candidate_id = uuid.uuid4()

    class FailingDB:
        async def get(self, _model, _pk, **_kwargs):
            return None

        async def scalar(self, *_args, **_kwargs):
            return None

    class FailingStorage:
        async def download_file_bytes(self, _key: str) -> bytes:
            raise RuntimeError("R2 download failed")

    record = SimpleNamespace(
        job_id=job_id,
        candidate_id=candidate_id,
        masked_code="CAND-ERR",
        candidate=SimpleNamespace(full_name="Test", email="t@example.com"),
        resume=SimpleNamespace(id=resume_id, parsed_data={}, anonymized_text="Sample"),
    )

    with pytest.raises(RuntimeError, match="R2 download failed"):
        await _ensure_redacted_pdf_key(
            FailingDB(),
            record,
            FailingStorage(),
            source_s3_key="campaigns/1/orig.pdf",
        )

    assert (resume_id, "redacted_s3_key") not in _REDACTION_LOCKS


def test_render_anonymized_text_to_pdf_handles_empty_short_and_multipage_bounds():
    from src.services.pdf_redactor import MAX_REDACTION_PAGES, render_anonymized_text_to_pdf

    for text in ("", "Short single line", "\n".join(f"Line {i}" for i in range(1, 2000))):
        pdf_bytes = render_anonymized_text_to_pdf(text, masked_code="CAND-BOUND")
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        try:
            assert 1 <= doc.page_count <= MAX_REDACTION_PAGES
            assert "CAND-BOUND" in doc[0].get_text("text")
        finally:
            doc.close()
