"""PyMuPDF (fitz) PDF PII Redaction Service.

Tạo bản sao PDF đã xóa vĩnh viễn PII (họ tên, email, SĐT, ngày sinh, địa chỉ,
liên kết cá nhân, metadata tác giả và ảnh chân dung ở trang 1) bằng `page.apply_redactions()`,
đảm bảo người xem không thể copy/paste hoặc trích xuất text ẩn bên dưới trong Blind Mode.
"""

from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
from pathlib import Path
from typing import Any

import pymupdf

from src.services.certificate_verifier import URL_RE, classify_url
from src.services.cv_parser import (
    _ADDRESS_INLINE_RE,
    _AGE_RE,
    _COMMON_SINGLE_TOKEN_STOPWORDS,
    _DOB_LINE_RE,
    _EMAIL_RE,
    _GENDER_RE,
    _GITHUB_RE,
    _INTL_PHONE_RE,
    _LINKEDIN_RE,
    _PHONE_RE,
    _PROFESSIONAL_SECTION_START_RE,
    CandidatePII,
    _compact_slug,
    _fold_vi,
)

logger = logging.getLogger(__name__)

# Link mà CHỮ gắn link cũng là PII (email, SĐT, hồ sơ mạng xã hội) → phủ đen cả vùng chữ, không chỉ xoá link
_PII_LINK_URI_RE = re.compile(
    r"^(?:mailto:|tel:)|(?:linkedin\.com|github\.com|facebook\.com|fb\.com|zalo\.me|t\.me/)",
    re.I,
)
_REDACT_FILL = (0.09, 0.11, 0.14)  # Opaque dark slate

# Guardrails chống OOM / Resource Exhaustion trong môi trường container
MAX_REDACTION_PDF_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_REDACTION_PAGES = 30
MAX_CONCURRENT_PDF_REDACTIONS = 2
_REDACTION_SEMAPHORE: asyncio.Semaphore | None = None


def get_redaction_semaphore() -> asyncio.Semaphore:
    """Giới hạn số tác vụ redact PDF chạy đồng thời để tránh đột biến RAM (OOM)."""
    global _REDACTION_SEMAPHORE
    if _REDACTION_SEMAPHORE is None:
        _REDACTION_SEMAPHORE = asyncio.Semaphore(MAX_CONCURRENT_PDF_REDACTIONS)
    return _REDACTION_SEMAPHORE


def _collect_name_search_terms(full_name: str | None) -> tuple[list[str], bool]:
    """Sinh danh sách biến thể họ tên cần che trên PDF.

    Trả về `(terms, is_ambiguous_single_token)`:
    - Nếu tên đơn 1 từ ngắn/phổ biến (vd: "An", "Long"): chỉ che ở vùng header trang 1
      để không che nhầm thuật ngữ kỹ thuật ("Angular", "Golang", "long polling").
    - Nếu tên >= 2 từ: che cả bản gốc, không dấu, đảo ngược phương Tây và slug viết liền.
    """
    if not full_name:
        return [], False
    norm = unicodedata.normalize("NFC", full_name).strip()
    if not norm or norm == "Ứng viên ẩn danh" or _PROFESSIONAL_SECTION_START_RE.match(norm):
        return [], False

    tokens = [t for t in re.split(r"[\s,._\-]+", norm) if t]
    if not tokens:
        return [], False

    if len(tokens) == 1:
        tok = tokens[0]
        folded = _fold_vi(tok)
        if len(folded) < 2:
            return [], False
        terms = [tok]
        if folded != tok.lower():
            terms.append(folded)
        is_ambiguous = len(folded) < 5 or folded in _COMMON_SINGLE_TOKEN_STOPWORDS
        return terms, is_ambiguous

    folded_tokens = [_fold_vi(t) for t in tokens]
    candidates: list[str] = [
        norm,
        " ".join(tokens),
        " ".join(folded_tokens),
        f"{tokens[0]}, {' '.join(tokens[1:])}",
        f"{folded_tokens[0]}, {' '.join(folded_tokens[1:])}",
        " ".join([tokens[-1], *tokens[:-1]]),
        " ".join([folded_tokens[-1], *folded_tokens[:-1]]),
    ]
    if len(tokens) >= 3:
        candidates.append(" ".join(reversed(tokens)))
        candidates.append(" ".join(reversed(folded_tokens)))
        given_family = f"{tokens[-1]} {tokens[0]}"
        given_family_folded = f"{folded_tokens[-1]} {folded_tokens[0]}"
        if len(given_family_folded.replace(" ", "")) >= 5:
            candidates.extend([given_family, given_family_folded])

    slug = _compact_slug(norm)
    if len(slug) >= 6:
        candidates.append(slug)
        # Dạng slug trong URL (credly.com/users/nguyen-van-an, portfolio nguyen_van_an) — che cả khi URL bị xuống dòng
        candidates.extend(["-".join(folded_tokens), "_".join(folded_tokens), ".".join(folded_tokens)])

    seen: set[str] = set()
    unique: list[str] = []
    for item in candidates:
        cleaned = item.strip()
        key = cleaned.lower()
        if len(cleaned) >= 3 and key not in seen:
            seen.add(key)
            unique.append(cleaned)
    return unique, False


def _collect_regex_matches(page_text: str) -> list[str]:
    """Trích các chuỗi PII khớp regex trên trang để định vị chính xác tọa độ PDF."""
    norm_text = unicodedata.normalize("NFC", page_text)
    found: list[str] = []
    for pattern in (
        _EMAIL_RE,
        _PHONE_RE,
        _INTL_PHONE_RE,
        _LINKEDIN_RE,
        _GITHUB_RE,
        _DOB_LINE_RE,
        _GENDER_RE,
        _AGE_RE,
        _ADDRESS_INLINE_RE,
    ):
        for match in pattern.finditer(norm_text):
            val = match.group(0).strip()
            if val:
                found.append(val)
    # URL chứng chỉ / portfolio / website cá nhân in thẳng ra chữ (đường dẫn thường chứa họ tên).
    # Giữ lại tên trang trơn không có đường dẫn ("học trên coursera.org") vì không định danh.
    for match in URL_RE.finditer(norm_text):
        url = match.group(0).rstrip(".,;:!?…")
        if classify_url(url)["kind"] in ("cert", "other"):
            found.append(url)
    return found


def _is_external_link(link: dict[str, Any]) -> bool:
    """Link trỏ ra ngoài file (http/https/mailto/tel/...). Link nhảy trang nội bộ (LINK_GOTO) được giữ."""
    return bool(str(link.get("uri") or "").strip()) or link.get("kind") == pymupdf.LINK_LAUNCH


def _is_whole_word_match(page: pymupdf.Page, rect: pymupdf.Rect) -> bool:
    """Kiểm tra vùng khớp có ranh giới từ độc lập hay chỉ là chuỗi con của từ kỹ thuật."""
    expanded = pymupdf.Rect(rect.x0 - 2.0, rect.y0, rect.x1 + 2.0, rect.y1)
    snippet = unicodedata.normalize("NFC", page.get_text("text", clip=expanded)).strip()
    exact = unicodedata.normalize("NFC", page.get_text("text", clip=rect)).strip()
    if not exact or not snippet:
        return True
    pattern = rf"(?<!\w){re.escape(exact)}(?!\w)"
    return bool(re.search(pattern, snippet, flags=re.I))


def _find_avatar_rects(page: pymupdf.Page) -> list[pymupdf.Rect]:
    """Tìm ảnh chân dung / avatar ở phần đầu trang 1 để che vĩnh viễn."""
    page_w = float(page.rect.width)
    page_h = float(page.rect.height)
    avatar_rects: list[pymupdf.Rect] = []
    seen_xrefs: set[int] = set()

    for img in page.get_images(full=True):
        xref = int(img[0])
        if xref in seen_xrefs:
            continue
        seen_xrefs.add(xref)
        for rect in page.get_image_rects(xref):
            w = float(rect.width)
            h = float(rect.height)
            if w < 28 or h < 28 or w > page_w * 0.48 or h > page_h * 0.35:
                continue
            aspect = w / h if h > 0 else 0.0
            in_header_zone = rect.y0 <= page_h * 0.42
            if in_header_zone and 0.45 <= aspect <= 1.85:
                avatar_rects.append(rect)
    return avatar_rects


def redact_pdf_pii(
    pdf_bytes: bytes,
    pii: CandidatePII,
    *,
    masked_code: str = "CAND",
) -> bytes:
    """Tạo bản sao PDF đã xóa vĩnh viễn toàn bộ PII & avatar trên RAM bằng PyMuPDF.

    - Kiểm soát dung lượng (`MAX_REDACTION_PDF_BYTES`) và số trang (`MAX_REDACTION_PAGES`) chống OOM.
    - Dùng `page.add_redact_annot(...)` + `page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS)`
      để phá hủy hẳn text stream & pixel ảnh bên dưới (không thể bôi đen copy/paste).
    - Dùng `garbage=2, deflate=True` (tránh đỉnh RAM cao của `garbage=4` full-stream dedup)
      và giải phóng bộ nhớ cache C của MuPDF (`store_shrink(100)`) ngay sau khi đóng file.
    - Xóa toàn bộ PDF metadata (`author`, `title`, `subject`, `keywords`) tránh rò rỉ tên tác giả.
    """
    if len(pdf_bytes) > MAX_REDACTION_PDF_BYTES:
        raise ValueError(
            f"PDF vượt quá giới hạn dung lượng che PII ({MAX_REDACTION_PDF_BYTES // (1024 * 1024)} MB)."
        )

    from src.services.ocr_service import PYMUPDF_LOCK

    with PYMUPDF_LOCK:
        return _redact_pdf_pii_locked(pdf_bytes, pii, masked_code=masked_code)


def _redact_pdf_pii_locked(
    pdf_bytes: bytes,
    pii: CandidatePII,
    *,
    masked_code: str = "CAND",
) -> bytes:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        if doc.page_count > MAX_REDACTION_PAGES:
            raise ValueError(
                f"PDF có quá nhiều trang ({doc.page_count} > {MAX_REDACTION_PAGES}) để che PII trực tiếp."
            )
        name_terms, is_ambiguous_single = _collect_name_search_terms(pii.full_name)
        explicit_terms: list[str] = []
        if pii.email and not pii.email.endswith("@anonymous.local"):
            explicit_terms.append(pii.email)
        if pii.phone:
            explicit_terms.append(pii.phone)
        if pii.linkedin_url:
            explicit_terms.append(pii.linkedin_url)
        if pii.github_url:
            explicit_terms.append(pii.github_url)
        if pii.date_of_birth_raw:
            explicit_terms.append(pii.date_of_birth_raw)
        if pii.address and len(pii.address.strip()) >= 4:
            explicit_terms.append(pii.address.strip())

        for page_index, page in enumerate(doc):
            page_text = page.get_text("text") or ""
            regex_terms = _collect_regex_matches(page_text)
            header_y_cutoff = float(page.rect.height) * 0.35

            # 1. Redact regex & explicit PII fields (email, phone, links, DOB, address, gender, age)
            for term in dict.fromkeys([*explicit_terms, *regex_terms]):
                if len(term) < 3:
                    continue
                for rect in page.search_for(term):
                    page.add_redact_annot(rect, fill=_REDACT_FILL)

            # 2. Redact candidate name variants (word-bounded; single ambiguous names restricted to header on page 1)
            for term in name_terms:
                for rect in page.search_for(term):
                    if is_ambiguous_single and (page_index > 0 or rect.y0 > header_y_cutoff):
                        continue
                    if not _is_whole_word_match(page, rect):
                        continue
                    page.add_redact_annot(rect, fill=_REDACT_FILL)

            # 3. Xoá MỌI link ra ngoài trong bản ẩn danh: link chứng chỉ (Credly...), portfolio, website cá nhân
            #    thường chứa họ tên trong URL dù chữ hiển thị chỉ là "Xem chứng chỉ". Sau Shortlist recruiter mở
            #    bản gốc hoặc nút "Mở link" (có audit). Link mạng xã hội/email/SĐT: phủ đen luôn vùng chữ.
            for link in list(page.get_links()):
                if not _is_external_link(link):
                    continue
                uri = str(link.get("uri") or "")
                link_rect = link.get("from")
                if link_rect is not None and _PII_LINK_URI_RE.search(uri):
                    page.add_redact_annot(pymupdf.Rect(link_rect), fill=_REDACT_FILL)
                try:
                    page.delete_link(link)
                except Exception:  # noqa: BLE001
                    pass

            # 4. Redact avatar / profile photo on Page 1
            if page_index == 0:
                for avatar_rect in _find_avatar_rects(page):
                    page.add_redact_annot(avatar_rect, fill=_REDACT_FILL)

            # Permanently erase underlying text streams and redacted image pixels
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS)

        # Strip PDF metadata (prevents author/title name leakage)
        doc.set_metadata(
            {
                "title": f"Anonymized CV ({masked_code})",
                "author": "",
                "subject": "Blind Review Redacted Document",
                "keywords": "",
                "creator": "ScreeningAI Redactor",
                "producer": "",
            }
        )
        # garbage=2 xóa các object PII không còn tham chiếu mà không chạy full-stream dedup (garbage=4) tốn RAM
        return doc.tobytes(garbage=2, deflate=True, clean=False)
    finally:
        doc.close()
        try:
            pymupdf.TOOLS.store_shrink(100)
        except Exception:  # noqa: BLE001
            pass


_FONT_PATH = Path(__file__).resolve().parents[1] / "assets" / "fonts" / "NotoSans-Regular.ttf"


def render_anonymized_text_to_pdf(
    anonymized_text: str,
    *,
    masked_code: str = "CAND",
) -> bytes:
    """Sinh file PDF ẩn danh sạch từ `anonymized_text` cho các CV không phải PDF (DOCX/TXT/Ảnh)
    hoặc làm fallback an toàn khi file PDF gốc quá lớn/lỗi cấu trúc.
    """
    from src.services.ocr_service import PYMUPDF_LOCK

    with PYMUPDF_LOCK:
        doc = pymupdf.open()
        try:
            font_file = str(_FONT_PATH) if _FONT_PATH.is_file() else None
            font_name = "notosans" if font_file else "helv"
            margin = 44.0
            page_w, page_h = 595.0, 842.0
            line_h = 15.0
            max_chars = 88

            text_body = (anonymized_text or "").strip() or "Không có nội dung văn bản ẩn danh."
            wrapped_lines: list[str] = []
            for raw_line in text_body.splitlines():
                line = raw_line.rstrip()
                if not line:
                    wrapped_lines.append("")
                    continue
                while len(line) > max_chars:
                    split_at = line.rfind(" ", 0, max_chars)
                    if split_at <= 20:
                        split_at = max_chars
                    wrapped_lines.append(line[:split_at].rstrip())
                    line = line[split_at:].lstrip()
                wrapped_lines.append(line)

            while wrapped_lines and not wrapped_lines[-1]:
                wrapped_lines.pop()

            header_title = f"BLIND REVIEW — ANONYMIZED CV ({masked_code})"
            y = margin
            page = doc.new_page(width=page_w, height=page_h)
            if font_file:
                page.insert_font(fontname=font_name, fontfile=font_file)
            page.insert_text((margin, y + 12), header_title, fontname=font_name, fontsize=12, color=(0.06, 0.45, 0.32))
            y += 28.0

            max_lines = max(1, MAX_REDACTION_PAGES * 48)
            for line in wrapped_lines[:max_lines]:
                if y + line_h > page_h - margin:
                    if not line:
                        continue
                    if doc.page_count >= MAX_REDACTION_PAGES:
                        break
                    page = doc.new_page(width=page_w, height=page_h)
                    if font_file:
                        page.insert_font(fontname=font_name, fontfile=font_file)
                    y = margin
                if line:
                    page.insert_text((margin, y + 10), line, fontname=font_name, fontsize=9.5, color=(0.12, 0.14, 0.18))
                y += line_h

            doc.set_metadata(
                {
                    "title": f"Anonymized CV ({masked_code})",
                    "author": "",
                    "subject": "Blind Review Redacted Document",
                    "keywords": "",
                    "creator": "ScreeningAI Redactor",
                    "producer": "",
                }
            )
            return doc.tobytes(garbage=2, deflate=True, clean=False)
        finally:
            doc.close()
            try:
                pymupdf.TOOLS.store_shrink(100)
            except Exception:  # noqa: BLE001
                pass


def extract_redacted_s3_key(parsed_data: dict[str, Any] | None) -> str | None:
    if not isinstance(parsed_data, dict):
        return None
    val = parsed_data.get("redacted_s3_key")
    return str(val) if isinstance(val, str) and val.strip() else None
