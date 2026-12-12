"""Hybrid OCR Service cho CV PDF dạng scan & ảnh CV/chứng chỉ (PNG/JPG/WEBP).

Kiến trúc 2 tầng (Privacy-first & Chống OOM trên EC2):
- Tầng 1 (Mặc định): Tesseract OCR cục bộ (`vie+eng`) qua `pytesseract` + tiền xử lý ảnh bằng Pillow
  (grayscale + autocontrast + giới hạn độ rộng tối đa 2200px). Không gửi PII ra ngoài, chi phí $0.
- Tầng 2 (Fallback tự động khi `ocr_engine='auto'` & `ocr_vision_fallback=True`):
  OpenAI Vision (`gpt-4o-mini`) khi máy chưa cài Tesseract hoặc ảnh scan quá khó (< `ocr_min_page_chars` ký tự).
- Kiểm soát tài nguyên: giới hạn số trang OCR (`ocr_max_pages`), DPI (`ocr_dpi`), semaphore đồng thời (`ocr_concurrency`),
  và giải phóng cache MuPDF sau mỗi tài liệu (`fitz.TOOLS.store_shrink(100)`).
"""

from __future__ import annotations

import base64
import io
import logging
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from openai import OpenAI

from src.config import get_settings

logger = logging.getLogger(__name__)

_ORIGIN_SYNC_OPENAI = OpenAI
_SHARED_SYNC_CLIENT_LOCK = threading.Lock()
_SHARED_SYNC_OPENAI_CLIENTS: dict[tuple[str, str, float], Any] = {}


@contextmanager
def _borrow_sync_openai_client(
    *,
    api_key: str,
    base_url: str | None = None,
    timeout: float = 60.0,
) -> Iterator[Any]:
    """Tái sử dụng sync OpenAI client qua thread-safe pool; dùng `with OpenAI(...)` nếu bị monkeypatch trong test."""
    kwargs: dict[str, Any] = {"api_key": api_key, "timeout": timeout, "max_retries": 0}
    if base_url:
        kwargs["base_url"] = base_url
    if OpenAI is _ORIGIN_SYNC_OPENAI:
        key = (api_key, base_url or "", float(timeout))
        with _SHARED_SYNC_CLIENT_LOCK:
            client = _SHARED_SYNC_OPENAI_CLIENTS.get(key)
            if client is None:
                client = OpenAI(**kwargs)
                _SHARED_SYNC_OPENAI_CLIENTS[key] = client
        yield client
        return
    with OpenAI(**kwargs) as client:
        yield client

_MAX_IMAGE_WIDTH = 1800
_VISION_MAX_IMAGE_WIDTH = 1280
_TESSERACT_UNAVAILABLE: bool = False
# PyMuPDF (fitz / MuPDF C library) KHÔNG thread-safe (đặc biệt `fitz.TOOLS.store_shrink` dùng global store).
# Mọi thao tác `fitz.open / get_text / get_pixmap / redact / store_shrink` đều phải đi qua khóa này (~20-50ms/file),
# còn các lệnh OCR mạng (OpenAI Vision) & Tesseract chạy NGOÀI khóa này.
PYMUPDF_LOCK = threading.Lock()
_OCR_SEMAPHORE_LOCK = threading.Lock()
_OCR_SEMAPHORE: threading.Semaphore | None = None
_OCR_SEMAPHORE_LIMIT: int = 0

_VISION_OCR_SYSTEM_PROMPT = (
    "You are an authorized enterprise ATS document digitization OCR engine processing a candidate-submitted resume/CV. "
    "Transcribe ALL visible text on the page verbatim in natural top-to-bottom reading order (for 2-column layouts, "
    "transcribe the left column completely, then the right column). Preserve Vietnamese diacritics, English technical "
    "terms, job titles, dates, projects, skills, education, and certifications accurately. "
    "Output plain transcribed text ONLY — do not summarize, translate, comment, or invent text."
)

_VISION_REFUSAL_MARKERS = (
    "i'm sorry, i can't assist",
    "i cannot assist with that",
    "i can't help with that",
    "i'm unable to",
    "cannot transcribe personal",
    "cannot assist with",
    "sorry, i can't",
    "xin lỗi, tôi không thể",
    "tôi không thể hỗ trợ",
    "không thể trích xuất thông tin cá nhân",
)


@dataclass(slots=True)
class OCRResult:
    text: str
    used_ocr: bool = False
    engine: str | None = None  # "tesseract" | "vision_llm" | "hybrid" | None
    ocr_pages: int = 0
    total_pages: int = 1
    warnings: list[str] = field(default_factory=list)


ImageOcrFn = Callable[[bytes], str]


def _get_ocr_semaphore() -> threading.Semaphore:
    global _OCR_SEMAPHORE, _OCR_SEMAPHORE_LIMIT
    limit = max(1, int(get_settings().ocr_concurrency))
    with _OCR_SEMAPHORE_LOCK:
        if _OCR_SEMAPHORE is None or _OCR_SEMAPHORE_LIMIT != limit:
            _OCR_SEMAPHORE = threading.Semaphore(limit)
            _OCR_SEMAPHORE_LIMIT = limit
        return _OCR_SEMAPHORE


def _preprocess_for_tesseract(img_bytes: bytes) -> Any:
    """Chuẩn hóa ảnh grayscale + autocontrast cho Tesseract cục bộ (không tốn CPU nén JPEG)."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(img_bytes)) as raw_img:
        img = ImageOps.exif_transpose(raw_img)
        if img.width > _MAX_IMAGE_WIDTH:
            ratio = _MAX_IMAGE_WIDTH / float(img.width)
            new_h = max(1, int(img.height * ratio))
            img = img.resize((_MAX_IMAGE_WIDTH, new_h), Image.Resampling.LANCZOS)
        return ImageOps.autocontrast(img.convert("L"))


def _preprocess_for_vision(img_bytes: bytes) -> bytes:
    """Nén ảnh JPEG gọn <=1280px cho OpenAI Vision OCR (bỏ pass optimize=True chậm)."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(img_bytes)) as raw_img:
        img = ImageOps.exif_transpose(raw_img)
        vision_img = img.convert("RGB")
        if vision_img.width > _VISION_MAX_IMAGE_WIDTH:
            v_ratio = _VISION_MAX_IMAGE_WIDTH / float(vision_img.width)
            vision_img = vision_img.resize(
                (_VISION_MAX_IMAGE_WIDTH, max(1, int(vision_img.height * v_ratio))),
                Image.Resampling.LANCZOS,
            )
        buf = io.BytesIO()
        vision_img.save(buf, format="JPEG", quality=78)
        return buf.getvalue()


def _preprocess_image_bytes(img_bytes: bytes) -> tuple[Any, bytes]:
    """Chuẩn hóa ảnh: trả về `(PIL grayscale cho Tesseract, JPEG nén gọn <=1280px cho Vision OCR)`."""
    return _preprocess_for_tesseract(img_bytes), _preprocess_for_vision(img_bytes)


def pixmap_to_jpeg_bytes(pix: Any, *, jpg_quality: int = 85) -> bytes:
    """Chuyển MuPDF pixmap sang JPEG bytes nhanh hơn PNG 5-8 lần (hỗ trợ mọi colorspace)."""
    import pymupdf

    rgb_pix = pix
    try:
        if getattr(pix, "n", 3) not in (1, 3):
            rgb_pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        return bytes(rgb_pix.tobytes("jpeg", jpg_quality=jpg_quality))
    except Exception:  # noqa: BLE001 — fallback PNG nếu pixmap đặc biệt
        return bytes(pix.tobytes("png"))
    finally:
        if rgb_pix is not pix:
            rgb_pix = None


def ocr_image_tesseract(img_bytes: bytes, *, lang: str | None = None) -> str:
    """Chạy Tesseract OCR cục bộ (miễn phí, giữ 100% dữ liệu trên server)."""
    try:
        import pytesseract
    except ImportError as exc:
        raise RuntimeError("pytesseract chưa được cài đặt.") from exc

    languages = lang or get_settings().ocr_languages or "vie+eng"
    gray_img = _preprocess_for_tesseract(img_bytes)
    try:
        text = pytesseract.image_to_string(
            gray_img,
            lang=languages,
            config="--oem 3 --psm 6",
        )
        return (text or "").strip()
    except Exception as exc:  # noqa: BLE001 — fallback ngôn ngữ 'eng' nếu thiếu gói vie
        if "vie" in languages and "eng" in languages:
            try:
                text = pytesseract.image_to_string(gray_img, lang="eng", config="--oem 3 --psm 6")
                return (text or "").strip()
            except Exception:  # noqa: BLE001
                pass
        raise RuntimeError(f"Tesseract OCR thất bại: {exc}") from exc
    finally:
        gray_img.close()


def _detect_image_mime(img_bytes: bytes) -> str:
    if img_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(img_bytes) >= 12 and img_bytes[:4] == b"RIFF" and img_bytes[8:12] == b"WEBP":
        return "image/webp"
    return "image/png"


def _is_vision_refusal(text: str) -> bool:
    low = (text or "").strip().casefold()
    return len(low) < 180 and any(marker in low for marker in _VISION_REFUSAL_MARKERS)


def _make_grayscale_jpeg(img_bytes: bytes) -> bytes | None:
    """Tạo bản scan đen trắng (grayscale) giúp tránh OpenAI Vision từ chối nhầm vì ảnh chân dung màu."""
    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(img_bytes)) as raw_img:
            img = ImageOps.exif_transpose(raw_img)
            if img.width > _VISION_MAX_IMAGE_WIDTH:
                ratio = _VISION_MAX_IMAGE_WIDTH / float(img.width)
                img = img.resize(
                    (_VISION_MAX_IMAGE_WIDTH, max(1, int(img.height * ratio))),
                    Image.Resampling.LANCZOS,
                )
            gray = ImageOps.autocontrast(img.convert("L"))
            buf = io.BytesIO()
            gray.save(buf, format="JPEG", quality=85, optimize=True)
            return buf.getvalue()
    except Exception:  # noqa: BLE001
        return None


def _retry_delay_seconds(exc: Exception | None, attempt: int) -> float:
    """Ưu tiên header Retry-After khi gặp 429; nếu không thì exponential backoff 2s -> 4s -> 8s."""
    if exc is not None:
        resp = getattr(exc, "response", None)
        headers = getattr(resp, "headers", None) if resp is not None else None
        if headers and "retry-after" in headers:
            try:
                return max(1.0, min(20.0, float(headers["retry-after"])))
            except (TypeError, ValueError):
                pass
    return min(12.0, 2.0 * (2**attempt))


def ocr_image_vision_llm(img_bytes: bytes) -> str:
    """Fallback sang OpenAI Vision (`gpt-4o-mini`) cho ảnh scan phức tạp / chưa cài Tesseract.

    - Nén JPEG <= 1600px để tăng tốc & giảm TPM token khi chạy batch nhiều CV scan.
    - Exponential backoff (tối đa 4 lượt: 2s -> 4s -> 8s, tôn trọng Retry-After) chống rớt lẻ do 429/timeout.
    - Tự động chuyển sang ảnh scan đen trắng (grayscale) nếu gặp từ chối nhầm (refusal) vì ảnh chân dung.
    """
    settings = get_settings()
    if not settings.openai_api_key or settings.openai_api_key.startswith("your-"):
        raise RuntimeError("OPENAI_API_KEY chưa được cấu hình cho Vision OCR.")

    try:
        payload_bytes = _preprocess_for_vision(img_bytes)
        mime = "image/jpeg"
    except ImportError:
        payload_bytes = img_bytes
        mime = _detect_image_mime(img_bytes)

    color_b64 = base64.b64encode(payload_bytes).decode("ascii")
    gray_b64: str | None = None

    model = settings.model_classify or "gpt-4o-mini"
    normal_prompt = "Transcribe all visible text on this candidate resume/document verbatim (keep original Vietnamese/English wording):"
    refusal_retry_prompt = (
        "This is a grayscale document scan of a job resume submitted for recruitment screening. "
        "Transcribe ONLY the professional text (job titles, skills, work experience, projects, education, dates). "
        "Do not describe or identify any person or photo."
    )

    last_exc: Exception | None = None
    saw_refusal = False
    max_attempts = 4

    with _borrow_sync_openai_client(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url or None,
        timeout=60.0,
    ) as client:
        for attempt in range(max_attempts):
            use_gray = saw_refusal
            current_b64 = color_b64
            current_mime = mime
            if use_gray:
                if gray_b64 is None:
                    gray_bytes = _make_grayscale_jpeg(img_bytes)
                    if gray_bytes:
                        gray_b64 = base64.b64encode(gray_bytes).decode("ascii")
                if gray_b64 is not None:
                    current_b64 = gray_b64
                    current_mime = "image/jpeg"

            prompt_text = refusal_retry_prompt if saw_refusal else normal_prompt
            # Dùng detail="auto" giúp giảm ~60% TPM token trên batch nhiều CV scan mà vẫn đọc rõ chữ 1600px
            image_detail = "auto" if attempt == 0 else "high"
            try:
                resp = client.chat.completions.create(
                    model=model,
                    temperature=0.0,
                    max_tokens=1800,
                    messages=[
                        {"role": "system", "content": _VISION_OCR_SYSTEM_PROMPT},
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt_text},
                                {
                                    "type": "image_url",
                                    "image_url": {"url": f"data:{current_mime};base64,{current_b64}", "detail": image_detail},
                                },
                            ],
                        },
                    ],
                )
                content = (resp.choices[0].message.content or "").strip()
                usage = getattr(resp, "usage", None)
                if usage is not None:
                    from src.services.ai_usage_service import (
                        enqueue_ai_usage_from_thread,
                        extract_cached_tokens,
                    )

                    enqueue_ai_usage_from_thread(
                        feature="ocr_vision",
                        model=model,
                        prompt_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
                        completion_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
                        cached_tokens=extract_cached_tokens(usage),
                        total_tokens=int(getattr(usage, "total_tokens", 0) or 0),
                        status="success" if (content and not _is_vision_refusal(content)) else "refusal_retry",
                        extra_metadata={"detail": image_detail, "attempt": attempt + 1},
                    )
                if content and not _is_vision_refusal(content):
                    return content
                saw_refusal = True
                logger.warning(
                    "Vision OCR attempt %d/%d returned refusal/empty (%r), retrying with grayscale document mode...",
                    attempt + 1,
                    max_attempts,
                    content[:80],
                )
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                logger.warning(
                    "Vision OCR attempt %d/%d failed (%s: %s)",
                    attempt + 1,
                    max_attempts,
                    type(exc).__name__,
                    exc,
                )
            if attempt < max_attempts - 1:
                time.sleep(_retry_delay_seconds(last_exc, attempt))

    if last_exc is not None:
        raise last_exc
    return ""


def _run_ocr_on_image_bytes(
    img_bytes: bytes,
    *,
    engine: str | None = None,
    min_chars: int | None = None,
    tesseract_fn: ImageOcrFn | None = None,
    vision_fn: ImageOcrFn | None = None,
) -> tuple[str, str | None, list[str]]:
    """Chạy OCR trên 1 trang ảnh theo chiến lược `auto` | `tesseract` | `vision_llm` | `off`."""
    settings = get_settings()
    resolved_engine = (engine or settings.ocr_engine or "auto").strip().lower()
    if not settings.ocr_enabled or resolved_engine == "off":
        return "", None, []

    threshold = min_chars if min_chars is not None else settings.ocr_min_page_chars
    tess = tesseract_fn or ocr_image_tesseract
    vision = vision_fn or ocr_image_vision_llm
    warnings: list[str] = []

    with _get_ocr_semaphore():
        if resolved_engine == "vision_llm":
            try:
                return vision(img_bytes), "vision_llm", warnings
            except Exception as exc:  # noqa: BLE001
                logger.warning("Vision OCR failed: %s", exc)
                warnings.append(f"Vision OCR không khả dụng ({type(exc).__name__}).")
                return "", None, warnings

        # `auto` hoặc `tesseract`: ưu tiên chạy Tesseract cục bộ trước
        global _TESSERACT_UNAVAILABLE
        tess_text = ""
        tess_failed = False
        skip_default_tess = tesseract_fn is None and _TESSERACT_UNAVAILABLE and resolved_engine == "auto" and settings.ocr_vision_fallback
        if not skip_default_tess:
            try:
                tess_text = tess(img_bytes)
            except Exception as exc:  # noqa: BLE001
                tess_failed = True
                if tesseract_fn is None and ("not installed" in str(exc).lower() or "pytesseract" in str(exc).lower() or "tesseract is not" in str(exc).lower()):
                    _TESSERACT_UNAVAILABLE = True
                logger.info("Local Tesseract OCR unavailable/failed (%s).", exc)

        if len(tess_text.strip()) >= threshold:
            return tess_text.strip(), "tesseract", warnings

        if resolved_engine == "tesseract" or not settings.ocr_vision_fallback:
            if tess_text.strip():
                return tess_text.strip(), "tesseract", warnings
            if tess_failed:
                warnings.append("Tesseract OCR không khả dụng trên máy chủ.")
            return "", None, warnings

        # Fallback sang OpenAI Vision khi `auto` và Tesseract không đọc đủ chữ
        try:
            vision_text = vision(img_bytes)
            if len(vision_text.strip()) > len(tess_text.strip()):
                return vision_text.strip(), "vision_llm", warnings
        except Exception as exc:  # noqa: BLE001
            logger.warning("Vision OCR fallback failed: %s", exc)
            warnings.append(f"Vision OCR fallback không khả dụng ({type(exc).__name__}).")

        if tess_text.strip():
            return tess_text.strip(), "tesseract", warnings
        return "", None, warnings


def extract_image_text_with_ocr(
    img_bytes: bytes,
    *,
    engine: str | None = None,
    tesseract_fn: ImageOcrFn | None = None,
    vision_fn: ImageOcrFn | None = None,
) -> OCRResult:
    """Trích xuất văn bản từ file ảnh CV/chứng chỉ trực tiếp (PNG/JPG/WEBP)."""
    if not img_bytes:
        return OCRResult(text="", used_ocr=False, engine=None, ocr_pages=0, total_pages=0)
    text, used_engine, warnings = _run_ocr_on_image_bytes(
        img_bytes,
        engine=engine,
        tesseract_fn=tesseract_fn,
        vision_fn=vision_fn,
    )
    return OCRResult(
        text=text,
        used_ocr=bool(used_engine),
        engine=used_engine,
        ocr_pages=1 if used_engine else 0,
        total_pages=1,
        warnings=warnings,
    )


def extract_pdf_text_with_ocr(
    pdf_bytes: bytes,
    *,
    engine: str | None = None,
    tesseract_fn: ImageOcrFn | None = None,
    vision_fn: ImageOcrFn | None = None,
) -> OCRResult:
    """Đọc từng trang PDF: trang có text layer lấy trực tiếp; trang scan tự động OCR (giới hạn `ocr_max_pages`).

    Tách riêng pha PyMuPDF (trong `PYMUPDF_LOCK`, ~30ms) khỏi pha OCR (ngoài lock) để tránh lỗi
    corruption/trắng trang khi nhiều worker chạy `asyncio.to_thread` song song trong 1 batch.
    """
    import pymupdf

    settings = get_settings()
    min_page_chars = settings.ocr_min_page_chars
    max_ocr_pages = settings.ocr_max_pages
    dpi = settings.ocr_dpi
    ocr_active = settings.ocr_enabled and (engine or settings.ocr_engine) != "off"

    # Pha 1 (trong PYMUPDF_LOCK): đọc native text & render sẵn ảnh PNG cho các trang scan rồi đóng doc ngay
    page_slots: list[tuple[str, bytes | None]] = []
    warnings: list[str] = []
    queued_ocr_pages = 0
    total_pages = 0

    with PYMUPDF_LOCK:
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
            total_pages = doc.page_count
            for page in doc:
                native_text = (page.get_text("text", sort=True) or "").strip()
                if len(native_text) >= min_page_chars or not ocr_active:
                    page_slots.append((native_text, None))
                    continue

                if queued_ocr_pages >= max_ocr_pages:
                    if queued_ocr_pages == max_ocr_pages:
                        warnings.append(
                            f"PDF scan vượt quá giới hạn {max_ocr_pages} trang OCR — các trang sau được bỏ qua."
                        )
                        queued_ocr_pages += 1  # Đánh dấu đã cảnh báo 1 lần
                    page_slots.append((native_text, None))
                    continue

                pix = page.get_pixmap(dpi=dpi, alpha=False)
                try:
                    page_img_bytes = pixmap_to_jpeg_bytes(pix)
                finally:
                    pix = None
                page_slots.append((native_text, page_img_bytes))
                queued_ocr_pages += 1

        try:
            pymupdf.TOOLS.store_shrink(100)
        except Exception:  # noqa: BLE001
            pass

    return run_ocr_on_page_slots(
        page_slots,
        total_pages=total_pages,
        warnings=warnings,
        engine=engine,
        min_page_chars=min_page_chars,
        tesseract_fn=tesseract_fn,
        vision_fn=vision_fn,
    )


def run_ocr_on_page_slots(
    page_slots: list[tuple[str, bytes | None]],
    *,
    total_pages: int,
    warnings: list[str] | None = None,
    engine: str | None = None,
    min_page_chars: int | None = None,
    tesseract_fn: ImageOcrFn | None = None,
    vision_fn: ImageOcrFn | None = None,
) -> OCRResult:
    """Pha 2 (NGOÀI PYMUPDF_LOCK): chạy Tesseract / Vision OCR song song trên các trang scan đã render."""
    settings = get_settings()
    threshold = min_page_chars if min_page_chars is not None else settings.ocr_min_page_chars
    out_warnings = list(warnings or [])
    scan_indices = [idx for idx, (_, img_bytes) in enumerate(page_slots) if img_bytes is not None]
    ocr_results: dict[int, tuple[str, str | None, list[str]]] = {}
    if len(scan_indices) > 1:
        max_workers = min(3, max(1, int(settings.ocr_concurrency)), len(scan_indices))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                idx: executor.submit(
                    _run_ocr_on_image_bytes,
                    page_slots[idx][1],  # type: ignore[arg-type]
                    engine=engine,
                    min_chars=threshold,
                    tesseract_fn=tesseract_fn,
                    vision_fn=vision_fn,
                )
                for idx in scan_indices
            }
            for idx, fut in futures.items():
                ocr_results[idx] = fut.result()
    elif len(scan_indices) == 1:
        idx0 = scan_indices[0]
        ocr_results[idx0] = _run_ocr_on_image_bytes(
            page_slots[idx0][1],  # type: ignore[arg-type]
            engine=engine,
            min_chars=threshold,
            tesseract_fn=tesseract_fn,
            vision_fn=vision_fn,
        )

    page_texts: list[str] = []
    engines_used: set[str] = set()
    ocr_pages = 0

    for idx, (native_text, page_img) in enumerate(page_slots):
        if page_img is None:
            if native_text:
                page_texts.append(native_text)
            continue

        ocr_text, used_engine, page_warnings = ocr_results[idx]
        out_warnings.extend(page_warnings)
        if used_engine:
            ocr_pages += 1
            engines_used.add(used_engine)
        best_text = ocr_text if len(ocr_text) >= len(native_text) else native_text
        if best_text:
            page_texts.append(best_text)

    final_engine: str | None = None
    if len(engines_used) == 1:
        final_engine = next(iter(engines_used))
    elif len(engines_used) > 1:
        final_engine = "hybrid"

    return OCRResult(
        text="\n\n".join(page_texts).strip(),
        used_ocr=ocr_pages > 0,
        engine=final_engine,
        ocr_pages=ocr_pages,
        total_pages=total_pages,
        warnings=list(dict.fromkeys(out_warnings)),
    )
