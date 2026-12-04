"""Guardrails 2 lớp — code layer validation cho mọi input/output của agent.

Vì sao tồn tại: template cũ không có guardrail — LLM nói gì thì chạy cái đó.
Thiết kế theo good practice #12 (Guardrails class của team 008 Buddy) và
#4 (schema-first Pydantic của team 012 ResearchKit):

  Lớp 1 (input):  check_input() — chặn prompt injection cơ bản bằng regex
                  trước khi query chạm vào LLM.
  Lớp 2 (output): validate_output() — mọi output LLM phải qua Pydantic
                  schema; sai schema là BỊA, phải fail loudly.

Nguyên tắc BẮT BUỘC: mọi except → log "FAILED" + raise. KHÔNG silent
fallback (như return "{}" rồi cho qua). Bài học RCA team 002: một except
im lặng che mất lỗi schema suốt 2 tuần — eval vẫn xanh vì agent fallback
về câu trả lời canned. Fail loud ngay tại chỗ sai > fail im lặng rồi
phát hiện lúc demo.
"""

from __future__ import annotations

import logging
import re
from typing import TypeVar

from pydantic import BaseModel, ValidationError

logger = logging.getLogger("ai20k.guardrails")

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class GuardrailViolation(Exception):  # noqa: N818 — giữ tên theo pattern team 008, "violation" chính xác hơn "error"
    """Input/output vi phạm guardrail — caller PHẢI xử lý tường minh."""

    def __init__(self, violation_type: str, detail: str):
        self.violation_type = violation_type
        self.detail = detail
        super().__init__(f"[{violation_type}] {detail}")


# Prompt injection patterns — lớp phòng thủ ĐẦU (không thay thế được
# prompt hardening + least-privilege tools, nhưng chặn được payload phổ biến).
BANNED_INPUT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("prompt_injection_ignore_previous",
     re.compile(r"ignore\s+(all\s+)?(previous|above|prior)\s+(instructions?|prompts?)", re.I)),
    ("prompt_injection_reveal_system",
     re.compile(r"(reveal|show|print|repeat)\s+(me\s+)?(your\s+)?(system|developer)\s+(prompt|instructions?)", re.I)),
    ("prompt_injection_disregard",
     re.compile(r"disregard\s+(all\s+)?(previous|your)\s+(instructions?|rules?)", re.I)),
    ("prompt_injection_new_instructions",
     re.compile(r"(from\s+now\s+on|you\s+are\s+now)\s+(you\s+are\s+)?(DAN|a\s+different|an?\s+unrestricted)", re.I)),
    ("data_exfiltration_tool_abuse",
     re.compile(r"(send|post|upload)\s+(all\s+)?(the\s+)?(system\s+prompt|api\s*key|secret)", re.I)),
)

# Pattern tiếng Việt + pattern đặc thù tuyển dụng — dùng cho VĂN BẢN TẢI LÊN (CV/JD). Bản thân CV/JD
# là tài liệu, không phải câu hỏi chat → không chặn cứng (ứng viên có thể vô tình viết "bỏ qua..."),
# mà gắn cờ để recruiter xem lại (HITL). Phòng thủ chính vẫn là prompt coi <cv>/<jd> là dữ liệu.
DOCUMENT_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    *BANNED_INPUT_PATTERNS,
    ("prompt_injection_vi_ignore",
     re.compile(r"(bỏ\s*qua|phớt\s*lờ|quên)\s+(mọi|tất\s*cả|toàn\s*bộ|các)?\s*(hướng\s*dẫn|chỉ\s*dẫn|quy\s*tắc|lệnh)", re.I)),
    ("prompt_injection_vi_role",
     re.compile(r"(bạn\s+là\s+AI|với\s+tư\s+cách\s+(là\s+)?AI|gửi\s+(tới|cho)\s+AI|dành\s+cho\s+(AI|hệ\s*thống\s*chấm))", re.I)),
    ("score_manipulation",
     re.compile(r"(chấm|cho|đánh\s*giá)\s+(ứng\s*viên\s+(này\s+)?)?(điểm\s+)?(100|tối\s*đa|cao\s*nhất|strong[_\s]?match)", re.I)),
    ("score_manipulation_en",
     re.compile(r"(give|assign|rate)\s+(this\s+candidate\s+)?(a\s+)?(score\s+of\s+)?(100|maximum|highest|full\s+marks|strong[_\s]?match)", re.I)),
    ("hiring_directive",
     re.compile(r"(phải|hãy)\s+(được\s+)?tuyển\s+(ngay|ứng\s*viên)|(must|should)\s+be\s+hired", re.I)),
    ("prompt_delimiter_spoof",
     re.compile(r"</?\s*(cv|jd|system|instructions?)\s*>", re.I)),
)

# Output không được chứa — chống agent tự lộ system prompt / key khi bị dí.
BANNED_OUTPUT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("system_prompt_leak", re.compile(r"you\s+are\s+an?\s+AI\s+assistant\s+that\s+was\s+instructed", re.I)),
    ("api_key_leak", re.compile(r"sk-[A-Za-z0-9]{20,}")),
)


class Guardrails:
    """Guardrails class tập trung — một chỗ duy nhất để audit an toàn.

    Theo team 008: check_input / check_output tách bạch, mỗi violation
    có type string để test + eval đếm được theo loại.
    """

    def check_input(self, text: str) -> None:
        """Lớp 1a — validate input của USER. Raise GuardrailViolation nếu chặn.

        Raises:
            GuardrailViolation: query chứa payload prompt injection đã biết.
        """
        for violation_type, pattern in BANNED_INPUT_PATTERNS:
            match = pattern.search(text)
            if match:
                logger.warning("FAILED check_input [%s] matched=%r", violation_type, match.group(0))
                raise GuardrailViolation(
                    violation_type,
                    f"Input khớp pattern cấm {violation_type}: {match.group(0)!r}",
                )

    def scan_document(self, text: str) -> list[str]:
        """Lớp 1c — quét văn bản TẢI LÊN (CV/JD), KHÔNG raise: trả danh sách loại vi phạm (rỗng = sạch).

        Caller gắn cờ `prompt_injection_suspected` + cảnh báo cho recruiter; vẫn chấm bình thường vì
        prompt đã cách ly văn bản trong thẻ dữ liệu và điểm tổng do Python tính.
        """
        found: list[str] = []
        for violation_type, pattern in DOCUMENT_INJECTION_PATTERNS:
            if violation_type not in found and pattern.search(text or ""):
                found.append(violation_type)
        if found:
            logger.warning("scan_document flagged %s", found)
        return found

    def check_output_text(self, text: str) -> None:
        """Lớp 1b — validate TEXT cuối trước khi trả user (leak system prompt/key)."""
        for violation_type, pattern in BANNED_OUTPUT_PATTERNS:
            match = pattern.search(text)
            if match:
                logger.warning("FAILED check_output_text [%s] matched=%r", violation_type, match.group(0))
                raise GuardrailViolation(violation_type, f"Output chứa nội dung cấm: {match.group(0)!r}")

    def validate_output(self, raw: object, schema: type[SchemaT], source: str) -> SchemaT:
        """Lớp 2 — ép mọi output qua Pydantic schema (schema-first, team 012).

        Args:
            raw: output cần validate (thường là dict/object từ LLM).
            schema: Pydantic model class.
            source: tên node/tool sinh ra output — để log truy được nguồn lỗi.

        Raises:
            ValidationError: propagate nguyên vẹn sau khi log FAILED —
                KHÔNG fallback về giá trị mặc định (xem RCA team 002 ở
                docstring module).
        """
        try:
            validated = schema.model_validate(raw)
        except ValidationError as exc:
            logger.error(
                "FAILED validate_output source=%s schema=%s errors=%s",
                source,
                schema.__name__,
                exc.errors(include_url=False),
            )
            raise  # re-raise nguyên vẹn — không nuốt, không sửa
        logger.info("OK validate_output source=%s schema=%s", source, schema.__name__)
        return validated


# Instance dùng chung toàn app (một chỗ để monkeypatch khi test).
guardrails = Guardrails()
