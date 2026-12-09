"""Unit tests cho Hybrid OCR Service (`src/services/ocr_service.py`), PDF scan, ảnh CV & Blind Mode safety."""

from __future__ import annotations

import io
import uuid
from types import SimpleNamespace

import pymupdf
import pytest

from src.models.campaign import JDSourceType
from src.services.cv_parser import parse_cv_bytes
from src.services.jd_parser import detect_source_type
from src.services.ocr_service import (
    OCRResult,
    extract_image_text_with_ocr,
    extract_pdf_text_with_ocr,
)


def _make_text_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text(
        (40, 60),
        "Senior Python Backend Engineer with 5 years of experience in FastAPI, PostgreSQL and Docker.",
        fontsize=12,
    )
    data = doc.tobytes()
    doc.close()
    return data


def _make_scanned_pdf(num_pages: int = 1) -> bytes:
    """Tạo PDF dạng scan (chỉ chứa ảnh pixmap, 0 ký tự text layer)."""
    doc = pymupdf.open()
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 120), 0)
    pix.clear_with(245)
    for _ in range(num_pages):
        page = doc.new_page(width=595, height=842)
        page.insert_image(pymupdf.Rect(40, 40, 400, 260), pixmap=pix)
    data = doc.tobytes()
    doc.close()
    return data


def _make_sample_png() -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 120, 60), 0)
    pix.clear_with(255)
    return pix.tobytes("png")


def test_text_pdf_skips_ocr_completely():
    ocr_calls = 0

    def fake_tess(_img: bytes) -> str:
        nonlocal ocr_calls
        ocr_calls += 1
        return "should not run"

    res = extract_pdf_text_with_ocr(_make_text_pdf(), tesseract_fn=fake_tess, vision_fn=fake_tess)
    assert ocr_calls == 0
    assert res.used_ocr is False
    assert res.engine is None
    assert "FastAPI" in res.text


def test_scanned_pdf_uses_tesseract_first_in_auto_mode():
    vision_calls = 0

    def fake_tess(_img: bytes) -> str:
        return "NGUYEN VAN AN\nSenior Backend Engineer - Python, FastAPI, PostgreSQL, Docker, 4 years experience."

    def fake_vision(_img: bytes) -> str:
        nonlocal vision_calls
        vision_calls += 1
        return "vision fallback"

    res = extract_pdf_text_with_ocr(
        _make_scanned_pdf(1),
        engine="auto",
        tesseract_fn=fake_tess,
        vision_fn=fake_vision,
    )
    assert vision_calls == 0
    assert res.used_ocr is True
    assert res.engine == "tesseract"
    assert res.ocr_pages == 1
    assert "FastAPI" in res.text


def test_scanned_pdf_falls_back_to_vision_when_tesseract_unavailable():
    def broken_tess(_img: bytes) -> str:
        raise RuntimeError("Tesseract binary not installed")

    def fake_vision(_img: bytes) -> str:
        return "TRAN THI BINH\nFrontend Architect - React, TypeScript, Next.js, Micro-frontends, 5 years experience."

    res = extract_pdf_text_with_ocr(
        _make_scanned_pdf(1),
        engine="auto",
        tesseract_fn=broken_tess,
        vision_fn=fake_vision,
    )
    assert res.used_ocr is True
    assert res.engine == "vision_llm"
    assert "React" in res.text


def test_scanned_pdf_respects_ocr_max_pages_limit(monkeypatch):
    from src.config import get_settings

    monkeypatch.setattr(get_settings(), "ocr_max_pages", 2)
    tess_calls = 0

    def fake_tess(_img: bytes) -> str:
        nonlocal tess_calls
        tess_calls += 1
        return "Senior Engineer Python FastAPI PostgreSQL Docker Kubernetes AWS Terraform"

    res = extract_pdf_text_with_ocr(_make_scanned_pdf(4), engine="tesseract", tesseract_fn=fake_tess)
    assert tess_calls == 2
    assert res.ocr_pages == 2
    assert res.total_pages == 4
    assert any("giới hạn 2 trang OCR" in w for w in res.warnings)


def test_direct_image_cv_detection_and_parsing(monkeypatch):
    import src.services.ocr_service as ocr_mod

    png_bytes = _make_sample_png()
    assert detect_source_type("cv_candidate.png", png_bytes, allow_images=True) == JDSourceType.IMAGE

    def fake_extract_img(_img_bytes: bytes, **_kwargs) -> OCRResult:
        return OCRResult(
            text=(
                "LE VAN CUONG\n"
                "Email: cuong.le@example.com | Phone: 0912345678\n"
                "WORK EXPERIENCE\n"
                "01/2021 - 01/2025: Backend Developer using Python, FastAPI, PostgreSQL and Docker.\n"
                "EDUCATION\n"
                "Đại học Bách Khoa - Kỹ sư Công nghệ thông tin."
            ),
            used_ocr=True,
            engine="tesseract",
            ocr_pages=1,
            total_pages=1,
        )

    monkeypatch.setattr(ocr_mod, "extract_image_text_with_ocr", fake_extract_img)

    parsed = parse_cv_bytes("cv_candidate.png", png_bytes)
    assert parsed.source_type == JDSourceType.IMAGE
    assert parsed.ocr_used is True
    assert parsed.ocr_engine == "tesseract"
    assert parsed.to_parsed_data()["ocr_used"] is True
    assert "Python" in parsed.skills
    assert "cuong.le@example.com" not in parsed.anonymized_text


def test_extract_image_text_with_ocr_handles_empty_bytes():
    res = extract_image_text_with_ocr(b"")
    assert res.text == ""
    assert res.used_ocr is False


@pytest.mark.asyncio
async def test_ensure_redacted_pdf_key_uses_anonymized_text_renderer_for_scanned_ocr_pdf():
    from src.api.screenings import _ensure_redacted_pdf_key

    resume_id = uuid.uuid4()
    job_id = uuid.uuid4()
    candidate_id = uuid.uuid4()
    shared_resume = SimpleNamespace(
        id=resume_id,
        parsed_data={"ocr_used": True, "ocr_engine": "tesseract"},
        anonymized_text="[CAND-OCR1]\nSenior Backend Engineer - Python, FastAPI, PostgreSQL.",
    )

    class FakeDB:
        async def get(self, _model, _pk, **_kwargs):
            return shared_resume

        async def scalar(self, *_args, **_kwargs):
            return None

        async def commit(self):
            pass

    class FakeStorage:
        def __init__(self):
            self.downloads = 0
            self.uploaded_pdf: bytes | None = None

        async def download_file_bytes(self, _key: str) -> bytes:
            self.downloads += 1
            raise AssertionError("Raw scanned PDF must not be passed to text-only redact_pdf_pii")

        async def upload_file_at_key(self, data: bytes, key: str, _ctype: str) -> dict:
            self.uploaded_pdf = data
            return {"s3_key": key}

    storage = FakeStorage()
    record = SimpleNamespace(
        job_id=job_id,
        candidate_id=candidate_id,
        masked_code="CAND-OCR1",
        candidate=SimpleNamespace(full_name="Le Van Cuong", email="cuong@example.com"),
        resume=shared_resume,
    )

    key = await _ensure_redacted_pdf_key(
        FakeDB(),
        record,
        storage,
        source_s3_key="campaigns/1/scanned.pdf",
        is_source_pdf=True,
    )
    assert key == f"resumes/{job_id}/{candidate_id}/redacted.pdf"
    assert storage.downloads == 0
    assert storage.uploaded_pdf is not None
    with pymupdf.open(stream=io.BytesIO(storage.uploaded_pdf), filetype="pdf") as doc:
        text = doc[0].get_text("text")
        assert "CAND-OCR1" in text
        assert "Le Van Cuong" not in text


def test_concurrent_batch_scanned_pdfs_are_thread_safe():
    """Đảm bảo 7 CV PDF scan chạy đồng thời trong threadpool đều OCR thành công 7/7 (không xung đột PyMuPDF)."""
    from concurrent.futures import ThreadPoolExecutor

    scanned = _make_scanned_pdf(2)

    def _run_one(idx: int) -> OCRResult:
        return extract_pdf_text_with_ocr(
            scanned,
            engine="auto",
            tesseract_fn=lambda _img: f"Candidate #{idx} Senior Backend Engineer Python FastAPI PostgreSQL Docker 4 years",
        )

    with ThreadPoolExecutor(max_workers=7) as pool:
        results = list(pool.map(_run_one, range(7)))

    assert len(results) == 7
    assert all(r.used_ocr and r.ocr_pages == 2 and "FastAPI" in r.text for r in results)


def test_extract_pdf_bundle_data_single_pass_extracts_text_and_links():
    from src.services.jd_parser import extract_pdf_bundle_data

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    rect = pymupdf.Rect(40, 60, 260, 82)
    page.insert_text((40, 75), "View AWS Certificate", fontsize=12)
    page.insert_link({"kind": pymupdf.LINK_URI, "from": rect, "uri": "https://www.credly.com/badges/abc-123"})
    page.insert_text(
        (40, 110),
        "Senior Backend Engineer with 5 years of Python, FastAPI, PostgreSQL and Docker experience.",
        fontsize=11,
    )
    pdf_bytes = doc.tobytes()
    doc.close()

    text, used_ocr, engine, links = extract_pdf_bundle_data(pdf_bytes, enable_ocr=True, max_links=20)
    assert used_ocr is False
    assert engine is None
    assert "FastAPI" in text
    assert any(uri == "https://www.credly.com/badges/abc-123" and "AWS Certificate" in anchor for uri, anchor in links)


def test_extract_pdf_bundle_data_scanned_pdf_triggers_ocr(monkeypatch):
    from src.config import get_settings
    from src.services import ocr_service
    from src.services.jd_parser import extract_pdf_bundle_data

    monkeypatch.setattr(get_settings(), "ocr_enabled", True)
    monkeypatch.setattr(
        ocr_service,
        "run_ocr_on_page_slots",
        lambda slots, **kw: OCRResult(
            text="NGUYEN VAN B\nSenior Python Backend Engineer - FastAPI, PostgreSQL, Docker, 4 years experience.",
            used_ocr=True,
            engine="tesseract",
            ocr_pages=len(slots),
            total_pages=kw["total_pages"],
        ),
    )

    text, used_ocr, engine, links = extract_pdf_bundle_data(_make_scanned_pdf(1), enable_ocr=True, max_links=10)
    assert used_ocr is True
    assert engine == "tesseract"
    assert "FastAPI" in text
    assert links == []
