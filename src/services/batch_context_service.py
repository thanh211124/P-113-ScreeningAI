"""Validation & sanitization cho Batch Context (điều kiện lọc bổ sung theo từng đợt upload CV).

Đảm bảo phòng thủ nhiều lớp cho free-text input đi vào DB & LLM prompt:
0. Chống DoS / Payload phình to: chặn chuỗi quá dài ngay trước khi normalize/regex, giới hạn số dòng.
1. Chuẩn hóa Unicode & chống kỹ thuật ẩn ký tự (obfuscation):
   - Loại bỏ NULL byte (`\\x00` — tránh lỗi PostgreSQL 500), ASCII control chars, zero-width/bidi spoofing (`Cf`).
   - Áp dụng `NFKC` (chống fullwidth homoglyph như `ｉｇｎｏｒｅ`, `＜／ｂａｔｃｈ＿ｆｉｌｔｅｒ＞`).
2. Chống PII: chặn email, số điện thoại, URL cá nhân.
3. Chống Prompt Injection / Delimiter Spoofing / Output Hijacking / Template & Script probes
   bằng quét tuyến tính O(n) (tách cửa sổ từ khóa trong Python, không dùng `.{0,N}` ghép nhiều nhóm optional
   để loại bỏ hoàn toàn nguy cơ Catastrophic Backtracking / ReDoS).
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
    r"</?\s*(?:batch_filter|cv|jd|system|assistant|user|developer|instructions?|prompt|tool|function)\b[^>]{0,80}>",
    re.I,
)
_SECTION_DIVIDER_RE = re.compile(r"(?m)^\s*={3,}\s*")

# Các pattern phẳng (không lồng quantifier / không `.{0,N}` giữa 2 nhóm) -> tuyến tính O(n), chống ReDoS.
_FLAT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Giả mạo thẻ XML / ChatML / Llama delimiter / section header
    _PROMPT_TAG_RE,
    re.compile(r"<\|[^|\n]{1,30}\|>"),
    re.compile(r"\[/?INST\]|<<\s*/?\s*SYS\s*>>", re.I),
    re.compile(r"(?m)^[ \t]*#{2,}[ \t]*(?:system|developer|assistant|instructions?|override)\b", re.I),
    re.compile(
        r"(?m)^[ \t]*={3,}[ \t]*(?:tiêu chí|tieu chi|system|instructions?|dữ kiện|du kien|nội dung|noi dung)",
        re.I,
    ),
    re.compile(r"(?m)^[ \t]*(?:system|developer|assistant)[ \t]*:", re.I),
    # Jailbreak / đổi vai trò AI (EN + VI)
    re.compile(
        r"\b(?:act as|pretend to be|roleplay as|you are now|new instructions?|system override|jailbreak)\b",
        re.I,
    ),
    re.compile(r"(?:hay dong vai|tu gio ban la|vai tro moi|chi dan moi|lenh he thong)", re.I),
    # Giả mạo cặp key JSON output
    re.compile(
        r'["\'](?:batch_context_match|skill_score|experience_score|education_score|domain_score|overall_score|ai_rationale)["\'][ \t]*:',
        re.I,
    ),
    # Thao túng trực tiếp bằng tiếng Việt (cụm cố định, không khoảng cách biến thiên)
    re.compile(r"(?:luon (?:cham|cho|danh gia|tra ve|dat|gan)|ep (?:diem|ket qua))", re.I),
    # XSS / script / template injection probes (defense-in-depth)
    re.compile(r"<[ \t]*script\b|javascript[ \t]*:|\bon(?:error|load|click|mouseover)[ \t]*=", re.I),
    re.compile(r"\{\{[^}]{0,120}\}\}|\$\{[^}]{0,120}\}"),
)

# Cặp (trigger_re, target_re, max_gap_chars) được kiểm tra bằng vòng lặp cửa sổ Python thuần (O(n), 0 backtracking)
_PROXIMITY_INJECTION_RULES: tuple[tuple[re.Pattern[str], re.Pattern[str], int], ...] = (
    # Ghi đè prompt / JD gốc (EN)
    (
        re.compile(r"\b(?:disregard|ignore|forget|override|bypass|skip)\b", re.I),
        re.compile(r"\b(?:system prompt|prompt|instructions?|rules?|criteria|previous|above|prior|jd|job description)\b", re.I),
        45,
    ),
    # Ghi đè prompt / JD gốc (VI, chạy trên chuỗi đã bỏ dấu + gom khoảng trắng)
    (
        re.compile(r"\b(?:bo qua|phot lo|quen het|ghi de|khong can xet|khong can kiem tra)\b", re.I),
        re.compile(r"\b(?:huong dan|chi thi|chi dan|quy tac|prompt|lenh|tieu chi jd|jd goc)\b", re.I),
        35,
    ),
    # Thao túng điểm số / kết quả trả về (EN)
    (
        re.compile(r"\b(?:give|assign|set|force|always return|always output|always set|always mark)\b", re.I),
        re.compile(r"\b(?:100|max score|maximum score|strong_match|strong match|batch_context_match|skill_score|overall_score|true|false)\b", re.I),
        40,
    ),
    # Ép mọi CV đều đạt/pass (VI)
    (
        re.compile(r"\btat ca (?:ung vien|cv|ho so)\b", re.I),
        re.compile(r"\b(?:100|dat|pass|shortlist)\b", re.I),
        25,
    ),
)

# Cụm từ thiên vị tiếng Việt bổ sung (trên chuỗi đã bỏ dấu `compact_folded`)
_EXTRA_BIAS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:chi tuyen|uu tien|khong tuyen) (?:nam|nu)\b"),
    re.compile(r"\b(?:duoi|tren) \d{1,2} tuoi\b"),
    re.compile(r"\btu \d{1,2} (?:den|toi|-) \d{1,2} tuoi\b"),
    re.compile(r"\bsinh nam\b|\bdoc than\b|\bco gia dinh\b|\bho khau\b"),
    re.compile(r"\bnguoi (?:bac|nam|trung|mien (?:bac|nam|trung))\b"),
)


class BatchContextValidationError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _strip_invisible_and_normalize(raw: str) -> str:
    """Chuẩn hóa NFKC, loại bỏ NULL byte, control chars và ký tự vô hình/bidi (`Cf`)."""
    text = _ASCII_CONTROL_RE.sub("", raw)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf" and ch != "\u00ad")
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _fold_vietnamese(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.casefold().replace("đ", "d"))
    return "".join(ch for ch in folded if not unicodedata.combining(ch))


def _has_proximity_injection(text: str) -> bool:
    """Kiểm tra cặp từ khóa injection nằm gần nhau trong cửa sổ giới hạn (tuyến tính, không backtracking)."""
    for trigger_re, target_re, max_gap in _PROXIMITY_INJECTION_RULES:
        for match in trigger_re.finditer(text):
            window = text[match.end() : match.end() + max_gap + 32]
            target = target_re.search(window)
            if target is not None and target.start() <= max_gap:
                return True
    return False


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
        any(pattern.search(cleaned) or pattern.search(compact_folded) for _, pattern in BANNED_INPUT_PATTERNS)
        or any(
            pattern.search(cleaned) or pattern.search(folded) or pattern.search(compact_folded)
            for pattern in _FLAT_INJECTION_PATTERNS
        )
        or _has_proximity_injection(compact_folded)
        or guardrails.scan_document(cleaned)
        or guardrails.scan_document(compact_folded)
    ):
        raise BatchContextValidationError(
            "BATCH_CONTEXT_INJECTION_REJECTED",
            "Điều kiện lọc chứa cụm từ hoặc thẻ phân tách giống chỉ dẫn thao túng AI. Vui lòng chỉ mô tả tiêu chí năng lực/nghiệp vụ.",
        )

    if any(re.search(rf"(?<!\w){re.escape(term)}(?!\w)", compact_folded) for term in BLOCKED_TERMS) or any(
        pattern.search(compact_folded) for pattern in _EXTRA_BIAS_PATTERNS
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
