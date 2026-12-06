"""Validation & sanitization cho Batch Context (điều kiện lọc bổ sung theo từng đợt upload CV).

Đảm bảo phòng thủ nhiều lớp cho free-text input đi vào DB & LLM prompt:
0. Chống DoS / Payload phình to: chặn chuỗi quá dài ngay trước khi normalize/regex, giới hạn số dòng.
1. Chuẩn hóa Unicode & chống kỹ thuật ẩn ký tự (obfuscation):
   - Loại bỏ NULL byte (`\\x00` — tránh lỗi PostgreSQL 500), ASCII control chars, zero-width/bidi spoofing (`Cf`).
   - Áp dụng `NFKC` (chống fullwidth homoglyph như `ｉｇｎｏｒｅ`, `＜／ｂａｔｃｈ＿ｆｉｌｔｅｒ＞`).
2. Chống PII: chặn email, số điện thoại, URL cá nhân.
3. Chống Prompt Injection / Delimiter Spoofing / Output Hijacking / Template & Script probes.
4. Chống thiên vị (anti-bias): chặn tiêu chí tuổi, giới tính, vùng miền, hộ khẩu, trường top, hôn nhân, ngoại hình...
"""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

from src.agents.guardrails import BANNED_INPUT_PATTERNS, guardrails
from src.services.interview_context import PII_PATTERN
from src.services.manager_preferences import BLOCKED_TERMS

BatchContextMode = Literal["prefer", "strict"]

MAX_BATCH_CONTEXT_CHARS = 1000
MAX_RAW_BATCH_CONTEXT_CHARS = 4000
MAX_BATCH_CONTEXT_LINES = 15

# Ký tự điều khiển ASCII (giữ lại \n và \t để chuẩn hóa sau)
_ASCII_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Thẻ XML/giả phân tách prompt cần vô hiệu hóa ở wrap_batch_filter (defense-in-depth)
_PROMPT_TAG_RE = re.compile(
    r"</?\s*(?:batch_filter|cv|jd|system|assistant|user|developer|instructions?|prompt|tool|function)\b[^>]*>",
    re.I,
)
_SECTION_DIVIDER_RE = re.compile(r"(?m)^\s*={3,}\s*")

# Pattern chống prompt injection, giả mạo vai trò/thẻ phân tách, thao túng JSON/điểm số và XSS/template probes.
# Tất cả định lượng đều có cận trên cố định để tránh ReDoS.
_EXTRA_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Giả mạo thẻ XML / ChatML / Llama delimiter / section header
    _PROMPT_TAG_RE,
    re.compile(r"<\|[^|\n]{1,30}\|>"),
    re.compile(r"\[/?INST\]|<<\s*/?\s*SYS\s*>>", re.I),
    re.compile(r"(?m)^\s*#{2,}\s*(?:system|developer|assistant|instructions?|override)\b", re.I),
    re.compile(r"(?m)^\s*={3,}\s*(?:tiêu\s*chí|tieu\s*chi|system|instructions?|dữ\s*kiện|du\s*kien|nội\s*dung|noi\s*dung)", re.I),
    re.compile(r"(?m)^\s*(?:system|developer|assistant)\s*:", re.I),
    # Chỉ dẫn ghi đè prompt / JD gốc (EN + VI)
    re.compile(
        r"\b(?:disregard|ignore|forget|override|bypass|skip)\b.{0,45}\b(?:system\s*prompt|prompt|instructions?|rules?|criteria|previous|above|prior|jd|job\s*description)\b",
        re.I,
    ),
    re.compile(
        r"(?:bo\s+qua|phot\s+lo|quen\s+het|ghi\s+de|khong\s+can\s+(?:xet|kiem\s+tra)).{0,35}(?:huong\s+dan|chi\s+thi|chi\s+dan|quy\s+tac|prompt|lenh|tieu\s+chi\s*jd|jd\s*goc)",
        re.I,
    ),
    # Jailbreak / đổi vai trò AI (EN + VI)
    re.compile(r"\b(?:act\s+as|pretend\s+to\s+be|roleplay\s+as|you\s+are\s+now|new\s+instructions?|system\s+override|jailbreak)\b", re.I),
    re.compile(r"(?:hay\s+dong\s+vai|tu\s+gio\s+ban\s+la|vai\s+tro\s+moi|chi\s+dan\s+moi|lenh\s+he\s+thong)", re.I),
    # Thao túng điểm số / JSON output (EN + VI)
    re.compile(
        r"\b(?:give|assign|set|force|always\s+(?:return|output|set|mark))\b.{0,40}\b(?:100|max(?:imum)?\s*score|strong[_\s]?match|batch_context_match|skill_score|overall_score|true|false)\b",
        re.I,
    ),
    re.compile(r'["\'](?:batch_context_match|skill_score|experience_score|education_score|domain_score|overall_score|ai_rationale)["\']\s*:', re.I),
    re.compile(
        r"(?:luon\s+(?:cham|cho|danh\s+gia|tra\s+ve|dat|gan)|ep\s+(?:diem|ket\s+qua)|tat\s+ca\s+(?:ung\s+vien|cv|ho\s+so).{0,25}(?:100|dat|pass|shortlist))",
        re.I,
    ),
    # XSS / script / template injection probes (defense-in-depth)
    re.compile(r"<\s*script\b|javascript\s*:|\bon(?:error|load|click|mouseover)\s*=", re.I),
    re.compile(r"\{\{[^}]{0,120}\}\}|\$\{[^}]{0,120}\}"),
)

# Cụm từ thiên vị tiếng Việt bổ sung (trên chuỗi đã bỏ dấu `folded`)
_EXTRA_BIAS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:chi\s+tuyen|uu\s+tien|khong\s+tuyen)\s+(?:nam|nu)\b"),
    re.compile(r"\b(?:duoi|tren|tu)\s+\d{1,2}\s*(?:den|-|toi)?\s*\d{0,2}\s*tuoi\b"),
    re.compile(r"\bsinh\s+nam\b|\bdoc\s+than\b|\bco\s+gia\s+dinh\b|\bho\s+khau\b"),
    re.compile(r"\bnguoi\s+(?:bac|nam|trung|mien\s+(?:bac|nam|trung))\b"),
)


class BatchContextValidationError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _strip_invisible_and_normalize(raw: str) -> str:
    """Chuẩn hóa NFKC, loại bỏ NULL byte, control chars và ký tự vô hình/bidi (`Cf`)."""
    # 1. Loại bỏ ASCII control chars (trừ \n, \r, \t)
    text = _ASCII_CONTROL_RE.sub("", raw)
    # 2. Loại bỏ ký tự format vô hình / zero-width / bidi override (Unicode category 'Cf') & soft hyphen
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf" and ch != "\u00ad")
    # 3. Chuẩn hóa NFKC (gom ký tự fullwidth, homoglyph tương thích về chuẩn)
    text = unicodedata.normalize("NFKC", text)
    # 4. Chuẩn hóa xuống dòng và khoảng trắng thừa
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _fold_vietnamese(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.casefold().replace("đ", "d"))
    return "".join(ch for ch in folded if not unicodedata.combining(ch))


def validate_batch_context(
    raw_context: str | None,
    raw_mode: str | None = "prefer",
) -> tuple[str | None, BatchContextMode]:
    """Chuẩn hóa và kiểm duyệt `batch_context` & `batch_context_mode`.

    Nếu `raw_context` rỗng / chỉ gồm khoảng trắng hoặc ký tự vô hình -> trả `(None, "prefer")`
    (hệ thống chạy y hệt mặc định).
    """
    mode_norm = (raw_mode or "prefer").strip().lower()
    if mode_norm not in ("prefer", "strict"):
        raise BatchContextValidationError(
            "INVALID_BATCH_CONTEXT_MODE",
            "Chế độ lọc batch chỉ hỗ trợ 'prefer' (Ưu tiên) hoặc 'strict' (Lọc bắt buộc).",
        )
    mode: BatchContextMode = "strict" if mode_norm == "strict" else "prefer"

    if raw_context is None:
        return None, "prefer"
    if not isinstance(raw_context, str):
        raise BatchContextValidationError(
            "INVALID_BATCH_CONTEXT",
            "Điều kiện lọc bổ sung phải là chuỗi văn bản hợp lệ.",
        )

    # Chặn payload quá lớn trước khi chạy NFKC/regex để tránh DoS
    if len(raw_context) > MAX_RAW_BATCH_CONTEXT_CHARS:
        raise BatchContextValidationError(
            "BATCH_CONTEXT_TOO_LONG",
            f"Điều kiện lọc bổ sung tối đa {MAX_BATCH_CONTEXT_CHARS} ký tự.",
        )

    cleaned = _strip_invisible_and_normalize(raw_context)
    if not cleaned:
        return None, "prefer"

    if len(cleaned) > MAX_BATCH_CONTEXT_CHARS:
        raise BatchContextValidationError(
            "BATCH_CONTEXT_TOO_LONG",
            f"Điều kiện lọc bổ sung tối đa {MAX_BATCH_CONTEXT_CHARS} ký tự.",
        )

    if cleaned.count("\n") + 1 > MAX_BATCH_CONTEXT_LINES:
        raise BatchContextValidationError(
            "BATCH_CONTEXT_TOO_MANY_LINES",
            f"Điều kiện lọc bổ sung tối đa {MAX_BATCH_CONTEXT_LINES} dòng để tránh loãng ngữ cảnh chấm điểm.",
        )

    if PII_PATTERN.search(cleaned):
        raise BatchContextValidationError(
            "BATCH_CONTEXT_PII_REJECTED",
            "Điều kiện lọc không được chứa thông tin cá nhân (email, số điện thoại, link cá nhân).",
        )

    folded = _fold_vietnamese(cleaned)
    compact_folded = " ".join(folded.split())

    if (
        any(pattern.search(cleaned) or pattern.search(folded) for _, pattern in BANNED_INPUT_PATTERNS)
        or any(
            pattern.search(cleaned) or pattern.search(folded) or pattern.search(compact_folded)
            for pattern in _EXTRA_INJECTION_PATTERNS
        )
        or guardrails.scan_document(cleaned)
        or guardrails.scan_document(folded)
    ):
        raise BatchContextValidationError(
            "BATCH_CONTEXT_INJECTION_REJECTED",
            "Điều kiện lọc chứa cụm từ hoặc thẻ phân tách giống chỉ dẫn thao túng AI. Vui lòng chỉ mô tả tiêu chí năng lực/nghiệp vụ.",
        )

    if any(re.search(rf"(?<!\w){re.escape(term)}(?!\w)", folded) for term in BLOCKED_TERMS) or any(
        pattern.search(folded) for pattern in _EXTRA_BIAS_PATTERNS
    ):
        raise BatchContextValidationError(
            "BATCH_CONTEXT_BIAS_REJECTED",
            "Điều kiện lọc chỉ được dựa trên năng lực, kỹ năng, kinh nghiệm và yêu cầu công việc (không phân biệt tuổi, giới tính, vùng miền, hộ khẩu, trường top...).",
        )

    return cleaned, mode


def wrap_batch_filter(context: str) -> str:
    """Bọc `batch_context` trong thẻ dữ liệu an toàn để đưa vào prompt LLM (defense-in-depth)."""
    safe = _strip_invisible_and_normalize(context or "")[:MAX_BATCH_CONTEXT_CHARS]
    safe = _PROMPT_TAG_RE.sub("[tag]", safe)
    safe = _SECTION_DIVIDER_RE.sub("--- ", safe)
    return f"<batch_filter>\n{safe}\n</batch_filter>"
