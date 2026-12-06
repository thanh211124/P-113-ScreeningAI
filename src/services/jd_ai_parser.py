"""AI JD parser — bóc tách tiêu chí sàng lọc Vòng 1 bằng LLM, có hiểu ngữ cảnh (UC-02 / BO-01).

AI chỉ tập trung vào 4 nhóm dùng để CHẤM ĐIỂM CV Vòng 1:
  1. Kỹ năng — bắt buộc (must-have) / ưu tiên (nice-to-have)
  2. Kinh nghiệm & Dự án — thời gian kinh nghiệm tối thiểu (năm/tháng), lĩnh vực kinh nghiệm, yêu cầu dự án
  3. Học vấn & Chứng chỉ — bậc học, chuyên ngành, GPA tối thiểu, chứng chỉ (IELTS 6.5, TOEIC 700, AWS...)
  4. Lĩnh vực / Domain — ngành + nghiệp vụ đặc thù (fintech, game, y tế...) — khớp trọng số `domain` của chế độ chấm
cùng vài trường định danh vị trí (chức danh, cấp bậc, tóm tắt).

Lương & quyền lợi KHÔNG gửi cho AI: thuộc Vòng 2 (theo PRD), vẫn được bộ quy tắc lưu lại để dùng sau.
Các mục văn bản (mô tả công việc / yêu cầu / ưu tiên / quyền lợi) cũng lấy từ bộ quy tắc — chỉ để hiển thị.

Luồng hybrid:
1. Chạy parser rule-based (`jd_parser.parse_jd_text`) → baseline + chặn JD quá ngắn/dài trước khi tốn token.
2. Gọi LLM (structured output) cho 3 nhóm trên.
3. Hợp nhất: ưu tiên kết quả AI, trường nào AI bỏ trống thì lấy baseline.

Chống hallucination / tuân thủ "No LLM arithmetic":
- Kinh nghiệm, GPA: LLM chỉ CHÉP NGUYÊN VĂN câu trong JD; con số bóc bằng regex xác định.
- Điểm chứng chỉ: LLM ghi đúng con số trong JD; code kiểm tra con số đó có trong câu căn cứ.
- Kỹ năng / chứng chỉ: phải có căn cứ xuất hiện thật trong JD, không thì bị loại.
- Văn bản JD được bọc trong <jd> và prompt dặn coi là dữ liệu → giảm prompt injection.

Lùi về rule-based (kèm cảnh báo) khi: JD_PARSER_MODE=rule_based, chưa có OPENAI_API_KEY, LLM lỗi/timeout.
Kết quả vẫn ở trạng thái draft để recruiter rà soát (HITL) trước khi mở đợt.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import logging
import re
import time
import unicodedata
from collections.abc import Iterable
from typing import Any, Protocol

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.guardrails import guardrails
from src.agents.prompts import load_prompt
from src.config import get_settings
from src.models.job import EmploymentType, JobLevel
from src.services.jd_parser import (
    _EDUCATION_LEVELS,
    _PREFERENCE_HINT,
    ParsedJD,
    build_skill_vocabulary,
    collect_warnings,
    normalize_text,
    parse_experience_text,
    parse_gpa_text,
    parse_jd_text,
)
from src.services.llm import get_llm, has_llm_credentials

logger = logging.getLogger(__name__)

AI_PARSER = "llm_hybrid_v2"
MAX_SKILLS = 30
MAX_CERTIFICATES = 10
MAX_LIST_ITEMS = 10
MAX_AMBIGUITIES = 5
EDUCATION_LABELS = [label for label, _ in _EDUCATION_LEVELS]
# "ngành liên quan", "tương đương" không phải tên ngành cụ thể → không chấm được.
_VAGUE_MAJOR = re.compile(r"liên quan|tương đương|tương tự|các ngành khác|related|equivalent", re.I)


# -----------------------------------------------------------------------------
# Schema structured output (LLM điền)
# -----------------------------------------------------------------------------


class AISkill(BaseModel):
    name: str = Field(description="Tên kỹ năng ngắn gọn; dùng tên chuẩn trong skill_vocabulary nếu trùng nghĩa.")
    is_mandatory: bool = Field(description="true = bắt buộc (must-have); false = ưu tiên (nice-to-have).")
    evidence: str = Field(description="Cụm từ/câu chép NGUYÊN VĂN trong JD làm căn cứ (≤ 200 ký tự).")


class AICertificate(BaseModel):
    name: str = Field(description='Tên chứng chỉ, không kèm điểm. VD "IELTS", "TOEIC", "JLPT N2", "AWS Solutions Architect".')
    min_score: str | None = Field(description='Điểm tối thiểu ĐÚNG như JD ghi, chỉ con số (VD "6.5", "700"); không có → null.')
    is_mandatory: bool = Field(description="true = bắt buộc; false = ưu tiên / điểm cộng.")
    evidence: str = Field(description="Câu chép NGUYÊN VĂN trong JD làm căn cứ (≤ 200 ký tự).")


class AIDomainItem(BaseModel):
    name: str = Field(
        description='Kiến thức / kinh nghiệm nghiệp vụ đặc thù ngành, ngắn gọn. VD "Nghiệp vụ thanh toán điện tử", '
        '"Phát triển game mobile", "Chuẩn PCI-DSS".'
    )
    is_mandatory: bool = Field(description="true = bắt buộc; false = ưu tiên / điểm cộng.")
    evidence: str = Field(description="Câu chép NGUYÊN VĂN trong JD làm căn cứ (≤ 200 ký tự).")


class AIJDExtraction(BaseModel):
    """Tiêu chí sàng lọc Vòng 1 bóc tách từ JD. Trường nào JD không nêu → null hoặc []."""

    # --- Định danh vị trí ---
    title: str | None = Field(description="Chức danh vị trí tuyển dụng.")
    department: str | None = Field(description="Phòng ban / bộ phận / team.")
    location: str | None = Field(description="Địa điểm làm việc.")
    level: JobLevel | None = Field(description="Cấp bậc vị trí.")
    employment_type: EmploymentType | None = Field(description="Hình thức làm việc.")
    domain: str | None = Field(description="Lĩnh vực / miền nghiệp vụ của vị trí.")
    summary: str | None = Field(description="Tóm tắt 1-2 câu tiếng Việt: vị trí cần ứng viên như thế nào.")
    # --- Nhóm 4: Lĩnh vực / Domain (điền TRƯỚC skills để model tách nghiệp vụ ra khỏi kỹ năng) ---
    domain_knowledge: list[AIDomainItem] = Field(
        description="Kiến thức/kinh nghiệm NGHIỆP VỤ đặc thù ngành (tối đa 10): khái niệm, quy trình, chuẩn ngành. "
        "Không phải ngôn ngữ/framework/công cụ."
    )
    # --- Nhóm 1: Kỹ năng ---
    skills: list[AISkill] = Field(
        description="Kỹ năng công nghệ/công cụ/ngôn ngữ/kỹ năng mềm (tối đa 30). KHÔNG gồm chứng chỉ và nghiệp vụ ngành."
    )
    # --- Nhóm 2: Kinh nghiệm & Dự án ---
    experience_quote: str | None = Field(description="Dòng/câu NGUYÊN VĂN nêu thời gian kinh nghiệm tối thiểu bắt buộc.")
    no_experience_required: bool = Field(description="true nếu JD ghi rõ không yêu cầu kinh nghiệm.")
    experience_field: str | None = Field(description='Lĩnh vực của kinh nghiệm yêu cầu, VD "Backend", "Kế toán tổng hợp".')
    project_requirements: list[str] = Field(description="Yêu cầu về dự án đã làm, mỗi phần tử 1 ý (tối đa 10).")
    # --- Nhóm 3: Học vấn & Chứng chỉ ---
    education_level: str | None = Field(description=f"Bậc học tối thiểu, một trong: {', '.join(EDUCATION_LABELS)}.")
    majors: list[str] = Field(description="Chuyên ngành được chấp nhận (tối đa 10).")
    gpa_quote: str | None = Field(description="Câu NGUYÊN VĂN nêu GPA / điểm trung bình tối thiểu.")
    certificates: list[AICertificate] = Field(description="Chứng chỉ yêu cầu (tối đa 10).")
    # --- HITL ---
    ambiguities: list[str] = Field(description="Tối đa 5 điểm recruiter nên kiểm tra lại.")


class JDExtractor(Protocol):
    """Seam để test: thay LLM thật bằng hàm giả trả AIJDExtraction."""

    async def __call__(self, text: str, vocabulary: list[tuple[str, list[str]]]) -> AIJDExtraction: ...


# -----------------------------------------------------------------------------
# Gọi LLM
# -----------------------------------------------------------------------------


def build_extraction_prompt(vocabulary: list[tuple[str, list[str]]]) -> str:
    vocab_lines = "\n".join(
        f"- {name}" + (f" (alias: {', '.join(aliases[:6])})" if aliases else "") for name, aliases in vocabulary
    )
    return (
        load_prompt("jd_extraction.md")
        .replace("{{levels}}", ", ".join(level.value for level in JobLevel))
        .replace("{{employment_types}}", ", ".join(e.value for e in EmploymentType))
        .replace("{{education_levels}}", ", ".join(EDUCATION_LABELS))
        .replace("{{skill_vocabulary}}", vocab_lines or "(trống)")
    )


async def llm_extract(text: str, vocabulary: list[tuple[str, list[str]]]) -> AIJDExtraction:
    """Gọi LLM thật (model rẻ `MODEL_CLASSIFY` — đây là việc extraction)."""
    settings = get_settings()
    # function_calling + include_raw=True: vừa tương thích OpenAI/OpenRouter vừa lấy được usage_metadata thật.
    structured = get_llm("classify", max_tokens=2500).with_structured_output(
        AIJDExtraction,
        method="function_calling",
        include_raw=True,
    )
    jd = text[: settings.jd_llm_max_chars]
    messages = [
        SystemMessage(content=build_extraction_prompt(vocabulary)),
        HumanMessage(content=f"<jd>\n{jd}\n</jd>"),
    ]
    raw_bundle = await asyncio.wait_for(structured.ainvoke(messages), timeout=settings.jd_llm_timeout_seconds)
    if isinstance(raw_bundle, dict) and ("parsed" in raw_bundle or "raw" in raw_bundle):
        raw_msg = raw_bundle.get("raw")
        usage_meta = getattr(raw_msg, "usage_metadata", None) or {}
        if isinstance(usage_meta, dict) and (usage_meta.get("input_tokens") or usage_meta.get("output_tokens")):
            from src.services.ai_usage_service import extract_cached_tokens, record_ai_usage

            await record_ai_usage(
                feature="jd_parsing",
                model=settings.model_classify,
                prompt_tokens=int(usage_meta.get("input_tokens") or 0),
                completion_tokens=int(usage_meta.get("output_tokens") or 0),
                cached_tokens=extract_cached_tokens(usage_meta),
                total_tokens=int(usage_meta.get("total_tokens") or 0),
            )
        if raw_bundle.get("parsing_error") is not None and raw_bundle.get("parsed") is None:
            raise raw_bundle["parsing_error"]
        result = raw_bundle.get("parsed")
    else:
        result = raw_bundle
    if not isinstance(result, AIJDExtraction):
        result = AIJDExtraction.model_validate(result)
    return result


# -----------------------------------------------------------------------------
# Entry point
# -----------------------------------------------------------------------------


_JD_PARSE_CACHE_TTL_SECONDS = 1800.0
_JD_PARSE_CACHE_MAX = 64
_JD_PARSE_CACHE: dict[tuple[str, str, str], tuple[float, ParsedJD]] = {}


async def parse_jd(
    text: str,
    known_skills: Iterable[tuple[str, Iterable[str]]] | None = None,
    *,
    extractor: JDExtractor | None = None,
    db: AsyncSession | None = None,
) -> ParsedJD:
    """Bóc tách JD: rule-based baseline + AI hiểu ngữ cảnh. Luôn trả kết quả (không fail vì AI).

    `db` (tuỳ chọn): khi có, bước đối chiếu Thư viện JD chuẩn dùng pgvector thật (embedding), không có thì
    lùi về so khớp lexical. Kết quả đối chiếu CHỈ là gợi ý (warnings) — xem `_attach_rag_benchmark_suggestions`.
    """
    known = [(name, list(aliases)) for name, aliases in (known_skills or [])]
    settings = get_settings()
    norm_for_key = normalize_text(text)
    cache_key: tuple[str, str, str] | None = None
    if extractor is None and settings.app_env != "test":
        text_hash = hashlib.sha256(norm_for_key.encode("utf-8")).hexdigest()
        cache_key = (text_hash, settings.jd_parser_mode, settings.model_classify)
        cached = _JD_PARSE_CACHE.get(cache_key)
        if cached is not None:
            exp, cached_parsed = cached
            if time.monotonic() < exp:
                return copy.deepcopy(cached_parsed)
            _JD_PARSE_CACHE.pop(cache_key, None)

    baseline = parse_jd_text(text, known_skills=known)  # raise JDParseError nếu JD quá ngắn/dài
    # Guardrail: JD là dữ liệu tải lên — câu giống chỉ dẫn cho AI không bị làm theo, nhưng recruiter cần biết.
    injection_signals = guardrails.scan_document(text)
    if injection_signals:
        baseline.warnings.append(
            "AI lưu ý: JD chứa câu giống chỉ dẫn cho AI (" + ", ".join(injection_signals) + ") — đã coi là văn bản "
            "thường, không làm theo. Vui lòng kiểm tra lại nội dung JD."
        )

    if extractor is None:
        if settings.jd_parser_mode == "rule_based":
            return baseline
        if not has_llm_credentials():
            baseline.warnings.append(
                "Chưa cấu hình OPENAI_API_KEY — đang dùng bộ bóc tách theo quy tắc (không hiểu ngữ cảnh)."
            )
            return baseline
        extractor = llm_extract

    vocabulary = build_skill_vocabulary(known)
    try:
        ai = await extractor(norm_for_key, vocabulary)
    except Exception as exc:  # mạng, timeout, quota, schema lỗi... → không chặn recruiter
        logger.warning("AI JD extraction failed, fallback rule-based: %s", type(exc).__name__)
        baseline.warnings.append(
            "Không gọi được AI để phân tích JD (lỗi kết nối hoặc hết hạn mức) — đang dùng kết quả theo quy tắc."
        )
        await _attach_rag_benchmark_suggestions(baseline, text, db=db)
        return baseline

    merged = merge_ai_result(baseline, ai, text, vocabulary, model=settings.model_classify)
    await _attach_rag_benchmark_suggestions(merged, text, db=db)
    if cache_key is not None:
        if len(_JD_PARSE_CACHE) >= _JD_PARSE_CACHE_MAX:
            _JD_PARSE_CACHE.clear()
        _JD_PARSE_CACHE[cache_key] = (time.monotonic() + _JD_PARSE_CACHE_TTL_SECONDS, copy.deepcopy(merged))
    return merged


# Ngưỡng tương đồng tối thiểu (cosine) để JD chuẩn tìm bằng vector được dùng làm tham chiếu —
# tránh gợi ý từ một mẫu không liên quan khi thư viện không có vị trí tương tự.
RAG_MIN_VECTOR_SIMILARITY = 0.3
RAG_SUGGESTION_TIMEOUT_SECONDS = 20.0
RAG_MAX_SKILL_SUGGESTIONS = 5
RAG_MAX_DOMAIN_SUGGESTIONS = 3
RAG_SUGGESTION_PREFIX = "Gợi ý từ JD chuẩn"


async def _attach_rag_benchmark_suggestions(
    parsed: ParsedJD,
    raw_text: str,
    *,
    db: AsyncSession | None = None,
) -> None:
    """Đối chiếu JD đã bóc tách với Thư viện JD chuẩn (RAG) → gợi ý các mục thường có mà JD đang thiếu.

    Vai trò ADVISORY (chỉ gợi ý):
    - JD chuẩn KHÔNG được đưa vào prompt bóc tách và KHÔNG được ghi vào mandatory/preferred_skills,
      domain_knowledge... của đợt → không trộn tiêu chí mẫu vào JD thật, giữ nguyên kiểm chứng `is_grounded`.
    - Chỉ thêm 1 dòng vào `warnings` để recruiter tự cân nhắc bổ sung khi rà soát tiêu chí (HITL).
    - Mục nào đã xuất hiện trong văn bản JD thì không gợi ý lại.
    - Mọi lỗi (thiếu pgvector, embedding API lỗi, timeout...) đều bị nuốt — không bao giờ làm fail parse JD.
    """
    if not get_settings().rag_enabled:
        return
    try:
        await asyncio.wait_for(
            _rag_benchmark_suggestions(parsed, raw_text, db=db),
            timeout=RAG_SUGGESTION_TIMEOUT_SECONDS,
        )
    except Exception as exc:  # noqa: BLE001 — RAG chỉ mang tính gợi ý
        logger.debug("JD RAG benchmark suggestion skipped: %s", type(exc).__name__)


async def _rag_benchmark_suggestions(parsed: ParsedJD, raw_text: str, *, db: AsyncSession | None) -> None:
    from src.services.jd_rag_service import (
        build_structured_rag_query,
        infer_level,
        infer_role_family,
        retrieve_standard_jds,
    )

    role_family = infer_role_family(
        parsed.title,
        mandatory_skills=parsed.mandatory_skills,
        domain=parsed.domain,
    )
    level_hint = infer_level(
        parsed.title,
        experience_years_min=parsed.experience_years_min,
        explicit_level=parsed.level,
    )
    query = build_structured_rag_query(
        parsed.title,
        role_family=role_family,
        level=level_hint,
        mandatory_skills=parsed.mandatory_skills,
        domain=parsed.domain,
    )
    matches = await retrieve_standard_jds(
        query,
        db=db,
        role_family=role_family,
        level=level_hint,
        domain=parsed.domain,
        top_k=2,
        use_embeddings=db is not None,  # có db → pgvector thật; không có → lexical fallback
    )
    if not matches:
        return
    top = matches[0]
    if top.retrieval_mode != "lexical_fallback" and top.similarity < RAG_MIN_VECTOR_SIMILARITY:
        return

    text_folded = _fold(raw_text)
    existing = {
        _fold(s)
        for s in (
            *parsed.mandatory_skills,
            *parsed.preferred_skills,
            *(str(d.get("name") or "") for d in parsed.domain_knowledge),
            *(str(c.get("name") or "") for c in parsed.certificates),
        )
        if s
    }

    def _missing(items: Iterable[str], limit: int) -> list[str]:
        out: list[str] = []
        for item in items:
            name = (item or "").strip()
            if not name or _fold(name) in existing or _term_in_text([name], text_folded):
                continue
            if name.casefold() not in (o.casefold() for o in out):
                out.append(name)
            if len(out) >= limit:
                break
        return out

    missing_skills = _missing(top.mandatory_skills, RAG_MAX_SKILL_SUGGESTIONS)
    missing_domain = _missing(top.domain_knowledge, RAG_MAX_DOMAIN_SUGGESTIONS)
    if not missing_skills and not missing_domain:
        return

    parts: list[str] = []
    if missing_skills:
        parts.append(f"kỹ năng — {', '.join(missing_skills)}")
    if missing_domain:
        parts.append(f"nghiệp vụ — {', '.join(missing_domain)}")
    parsed.warnings.append(
        f"{RAG_SUGGESTION_PREFIX} ({top.title}): JD chưa nêu một số mục vị trí tương tự thường yêu cầu; "
        f"cân nhắc bổ sung nếu phù hợp ({'; '.join(parts)}). Hệ thống KHÔNG tự thêm vào tiêu chí chấm."
    )


# -----------------------------------------------------------------------------
# Hợp nhất + kiểm chứng
# -----------------------------------------------------------------------------


def _fold(value: str) -> str:
    """Chuẩn hoá để so khớp: NFC, chữ thường, bỏ dấu câu/gạch đầu dòng, gộp khoảng trắng."""
    value = unicodedata.normalize("NFC", value).casefold()
    value = re.sub(r"[\s\-–—•●▪◦*:;,()\"'“”‘’/|]+", " ", value)
    value = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", value)  # bỏ dấu chấm câu, giữ "6.5"
    return re.sub(r"\s+", " ", value).strip()


def is_grounded(quote: str | None, text_folded: str) -> bool:
    """Câu trích dẫn có thật trong JD không — khớp nguyên cụm, hoặc ≥ 80% từ có mặt (chịu được lỗi xuống dòng PDF)."""
    if not quote:
        return False
    q = _fold(quote)
    if not q:
        return False
    if q in text_folded:
        return True
    words = q.split()
    text_words = set(text_folded.split())
    return len(words) >= 3 and sum(w in text_words for w in words) / len(words) >= 0.8


def _clean_str(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    value = re.sub(r"\s+", " ", value).strip()
    return value[:limit] or None


def _clean_items(items: list[str], limit: int = MAX_LIST_ITEMS, max_len: int = 300) -> list[str]:
    out: list[str] = []
    for item in items:
        line = re.sub(r"^\s*(?:[-*•●▪◦+]|\d+[.)])\s*", "", item or "").strip()
        line = re.sub(r"\s+", " ", line)[:max_len]
        if line and line.casefold() not in (o.casefold() for o in out):
            out.append(line)
        if len(out) >= limit:
            break
    return out


def _canonical_skill_map(vocabulary: list[tuple[str, list[str]]]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for name, aliases in vocabulary:
        for term in (name, *aliases):
            mapping.setdefault(_fold(term), name)
    return mapping


def _term_in_text(terms: Iterable[str], text_folded: str) -> bool:
    for term in terms:
        t = _fold(term)
        if len(t) >= 2 and re.search(rf"(?<![\w+#]){re.escape(t)}(?![\w+#])", text_folded):
            return True
    return False


def _parse_score(raw: str | None, evidence: str) -> float | None:
    """Điểm chứng chỉ do AI đọc — chỉ nhận khi đúng con số đó có trong câu căn cứ (không để LLM tự đặt số)."""
    if not raw:
        return None
    match = re.search(r"\d+(?:[.,]\d+)?", raw)
    if not match:
        return None
    number = match.group(0)
    if not re.search(rf"(?<![\d.,]){re.escape(number)}(?![\d])", evidence) and not re.search(
        rf"(?<![\d.,]){re.escape(number.replace('.', ','))}(?![\d])", evidence
    ):
        return None
    return float(number.replace(",", "."))


def _optional_by_structure(evidence: str, baseline: ParsedJD) -> bool | None:
    """Câu căn cứ nằm ở mục "Ưu tiên" / có chữ "điểm cộng, lợi thế..." → True; nằm ở mục "Yêu cầu" → False.

    Dùng để chốt bắt buộc/ưu tiên cho chứng chỉ — LLM nhỏ hay lật kết quả này giữa các lần gọi.
    None = không xác định được → giữ ý kiến AI.
    """
    ev = _fold(evidence)
    if len(ev) < 3:
        return None
    if _PREFERENCE_HINT.search(evidence):
        return True
    for item in baseline.nice_to_have:
        if ev in _fold(item):
            return True
    for item in baseline.requirements:
        if ev in _fold(item):
            return bool(_PREFERENCE_HINT.search(item))
    if any(ev in _fold(item) for item in baseline.benefits):
        return None
    if baseline.nice_to_have:
        # JD có mục "Ưu tiên" rõ ràng mà câu (đã kiểm chứng có trong JD) không nằm trong đó → bắt buộc.
        return False
    return None


def _decide_mandatory(ai_says_mandatory: bool, evidence: str, baseline: ParsedJD) -> bool:
    """Bắt buộc/ưu tiên: ưu tiên cấu trúc JD (mục + từ "ưu tiên/lợi thế"), không xác định được mới nghe AI."""
    optional = _optional_by_structure(evidence, baseline)
    return ai_says_mandatory if optional is None else not optional


def merge_ai_result(
    baseline: ParsedJD,
    ai: AIJDExtraction,
    text: str,
    vocabulary: list[tuple[str, list[str]]],
    *,
    model: str | None = None,
) -> ParsedJD:
    text_folded = _fold(normalize_text(text))
    notes: list[str] = []
    result = ParsedJD(
        title=_clean_str(ai.title, 255) or baseline.title,
        department=_clean_str(ai.department, 100) or baseline.department,
        location=_clean_str(ai.location, 100) or baseline.location,
        level=ai.level or baseline.level,
        employment_type=ai.employment_type or baseline.employment_type,
        summary=_clean_str(ai.summary, 1000),
        domain=_clean_str(ai.domain, 100),
        # Mục văn bản + lương/quyền lợi (Vòng 2): giữ từ bộ quy tắc, AI không xử lý.
        responsibilities=baseline.responsibilities,
        requirements=baseline.requirements,
        nice_to_have=baseline.nice_to_have,
        benefits=baseline.benefits,
        min_salary=baseline.min_salary,
        max_salary=baseline.max_salary,
        currency=baseline.currency,
        parser=AI_PARSER,
        ai_model=model,
    )

    # --- Nhóm 3a: chứng chỉ (xử lý trước để loại chứng chỉ khỏi danh sách kỹ năng) --------------
    certificates: list[dict[str, Any]] = []
    dropped_certs: list[str] = []
    for cert in ai.certificates[: MAX_CERTIFICATES * 2]:
        name = _clean_str(cert.name, 100)
        evidence = _clean_str(cert.evidence, 300) or ""
        if not name:
            continue
        if not (is_grounded(evidence, text_folded) or _term_in_text([name], text_folded)):
            dropped_certs.append(name)
            continue
        if any(c["name"].casefold() == name.casefold() for c in certificates):
            continue
        score = _parse_score(cert.min_score, evidence)
        if cert.min_score and score is None:
            notes.append(f"Điểm tối thiểu của chứng chỉ {name} không khớp câu trong JD — vui lòng nhập lại.")
        certificates.append(
            {
                "name": name,
                "min_score": score,
                "is_mandatory": _decide_mandatory(cert.is_mandatory, evidence, baseline),
                "evidence": evidence or None,
            }
        )
        if len(certificates) >= MAX_CERTIFICATES:
            break
    # Lưới an toàn: chứng chỉ bộ quy tắc thấy (có căn cứ chắc chắn) mà AI bỏ sót → bổ sung.
    for cert in baseline.certificates:
        name = cert["name"].casefold()
        if len(certificates) < MAX_CERTIFICATES and not any(
            name in c["name"].casefold() or c["name"].casefold() in name for c in certificates
        ):
            certificates.append(cert)
    result.certificates = certificates
    cert_names = {c["name"].casefold() for c in result.certificates}

    canonical = _canonical_skill_map(vocabulary)
    aliases_of = {name: aliases for name, aliases in vocabulary}
    dropped: list[str] = []

    # --- Nhóm 4: domain — nghiệp vụ đặc thù ngành, phải có căn cứ trong JD ---------------------
    # Mục trùng giữa 2 nhóm: kỹ năng có trong từ điển kỹ thuật → giữ ở kỹ năng; còn lại → domain.
    domain_items: list[dict[str, Any]] = []
    for item in ai.domain_knowledge[: MAX_LIST_ITEMS * 2]:
        name = _clean_str(item.name, 150)
        evidence = _clean_str(item.evidence, 300) or ""
        if not name or _fold(name) in canonical or name.casefold() in cert_names:
            continue
        if any(d["name"].casefold() == name.casefold() for d in domain_items):
            continue
        if not (is_grounded(evidence, text_folded) or _term_in_text([name], text_folded)):
            dropped.append(name)
            continue
        domain_items.append(
            {"name": name, "is_mandatory": _decide_mandatory(item.is_mandatory, evidence, baseline), "evidence": evidence or None}
        )
        if len(domain_items) >= MAX_LIST_ITEMS:
            break
    result.domain_knowledge = domain_items
    domain_names = {d["name"].casefold() for d in domain_items}

    # --- Nhóm 1: kỹ năng — chuẩn hoá tên theo từ điển + loại kỹ năng không có căn cứ trong JD ----
    mandatory: list[str] = []
    preferred: list[str] = []
    seen: set[str] = set()
    for skill in ai.skills[: MAX_SKILLS * 2]:
        raw = _clean_str(skill.name, 100)
        if not raw or raw.casefold() in cert_names:
            continue
        name = canonical.get(_fold(raw), raw)
        if name.casefold() in domain_names and _fold(raw) not in canonical:
            continue  # đã nằm ở nhóm domain
        evidence = _clean_str(skill.evidence, 300) or ""
        if not (is_grounded(evidence, text_folded) or _term_in_text([name, raw, *aliases_of.get(name, [])], text_folded)):
            dropped.append(raw)
            continue
        is_mandatory = _decide_mandatory(skill.is_mandatory, evidence, baseline)
        key = name.casefold()
        if key in seen:
            # Cùng kỹ năng xuất hiện cả 2 nơi → bắt buộc thắng.
            if is_mandatory and name in preferred:
                preferred.remove(name)
                mandatory.append(name)
            continue
        seen.add(key)
        (mandatory if is_mandatory else preferred).append(name)
        if evidence:
            result.skill_evidence[name] = evidence
    result.mandatory_skills = mandatory[:MAX_SKILLS]
    result.preferred_skills = preferred[: max(0, MAX_SKILLS - len(result.mandatory_skills))]
    if not ai.skills:
        # AI không trả kỹ năng nào → giữ kết quả từ điển cho recruiter có điểm bắt đầu.
        result.mandatory_skills, result.preferred_skills = baseline.mandatory_skills, baseline.preferred_skills

    # --- Nhóm 2: kinh nghiệm & dự án — AI chọn câu đúng ngữ cảnh, regex bóc con số --------------
    exp_min = exp_max = None
    if ai.experience_quote and is_grounded(ai.experience_quote, text_folded):
        exp_min, exp_max = parse_experience_text(ai.experience_quote)
    if exp_min is None and ai.no_experience_required:
        exp_min = 0.0
    if exp_min is None:
        exp_min, exp_max = baseline.experience_years_min, baseline.experience_years_max
    elif baseline.experience_years_min is not None and baseline.experience_years_min != exp_min:
        notes.append(
            f"Kinh nghiệm tối thiểu: AI đọc theo ngữ cảnh là {exp_min:g} năm, "
            f"quy tắc đọc được {baseline.experience_years_min:g} năm — vui lòng xác nhận."
        )
    result.experience_years_min, result.experience_years_max = exp_min, exp_max
    result.experience_field = _clean_str(ai.experience_field, 100)
    result.project_requirements = _clean_items(ai.project_requirements)

    # --- Nhóm 3b: học vấn, chuyên ngành, GPA -----------------------------------------------------
    result.education_level = (
        ai.education_level if ai.education_level in EDUCATION_LABELS else baseline.education_level
    )
    result.majors = [m for m in _clean_items(ai.majors, max_len=100) if not _VAGUE_MAJOR.search(m)]
    if len(result.majors) < len(_clean_items(ai.majors, max_len=100)):
        notes.append("JD chấp nhận cả 'ngành liên quan' — cân nhắc khi chấm điểm chuyên ngành.")
    gpa = (None, None)
    if ai.gpa_quote and is_grounded(ai.gpa_quote, text_folded):
        gpa = parse_gpa_text(ai.gpa_quote)
    result.min_gpa, result.gpa_scale = gpa if gpa[0] is not None else (baseline.min_gpa, baseline.gpa_scale)

    if dropped or dropped_certs:
        notes.append(
            "Đã bỏ kỹ năng/chứng chỉ/nghiệp vụ AI đề xuất nhưng không tìm thấy căn cứ trong JD: "
            f"{', '.join([*dropped, *dropped_certs][:10])}."
        )

    ambiguities = [a for a in (_clean_str(x, 300) for x in ai.ambiguities[:MAX_AMBIGUITIES]) if a]
    result.warnings = [*collect_warnings(result), *notes, *(f"AI lưu ý: {a}" for a in ambiguities)]
    return result
