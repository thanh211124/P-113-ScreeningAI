"""LLM adapter, injectable at the worker boundary for deterministic tests."""

import json
import logging
import re
from difflib import SequenceMatcher
from pathlib import Path

from openai import AsyncOpenAI
from pydantic import ValidationError

from src.config import get_settings
from src.interview_config import get_interview_settings
from src.schemas.interview import PlanContent
from src.services.interview_context import normalize
from src.services.llm import borrow_openai_client

logger = logging.getLogger(__name__)
MAX_GENERATED_QUESTION_WORDS = 35
_ORIGIN_ASYNC_OPENAI = AsyncOpenAI
_PROMPT_PATH = Path(__file__).resolve().parents[2] / "prompts" / "interview_planner.md"
_CACHED_INTERVIEW_PROMPT: str | None = None


def _get_interview_prompt() -> str:
    global _CACHED_INTERVIEW_PROMPT
    if _CACHED_INTERVIEW_PROMPT is None:
        _CACHED_INTERVIEW_PROMPT = _PROMPT_PATH.read_text(encoding="utf-8")
    return _CACHED_INTERVIEW_PROMPT


def _question_length_issues(content: PlanContent) -> list[str]:
    return [
        f"Question #{index}: questionText có {len(question.question_text.split())} từ, "
        f"vượt quá {MAX_GENERATED_QUESTION_WORDS} từ. Rút còn một câu hỏi trực tiếp, một ý chính."
        for index, question in enumerate(content.questions)
        if len(question.question_text.split()) > MAX_GENERATED_QUESTION_WORDS
    ]


def _compact_with_map(text: str) -> tuple[str, list[int]]:
    """Loại bỏ khoảng trắng & dấu câu để khớp nguyên văn bất chấp ngắt dòng PDF (đặc biệt tiếng Nhật/CJK)."""
    chars: list[str] = []
    idx_map: list[int] = []
    for idx, ch in enumerate(text):
        if ch.isspace() or ch in "•·▪●-–—.,;:()[]{}\"'「」『』、。":
            continue
        chars.append(ch.casefold())
        idx_map.append(idx)
    return "".join(chars), idx_map


def _find_verbatim_slice(citation: str, source: str) -> str | None:
    """Tìm đúng chuỗi con nguyên văn tương ứng trong `source` nếu citation chỉ lệch ngắt dòng/dấu câu nhẹ."""
    if not citation or not source:
        return None
    norm_cit = normalize(citation)
    if len(norm_cit) >= 4 and norm_cit in normalize(source):
        return citation

    # 1. Khớp chính xác sau khi bỏ khoảng trắng & dấu câu (xử lý lỗi PDF ngắt dòng tiếng Nhật/Anh)
    comp_cit, _ = _compact_with_map(citation)
    if len(comp_cit) >= 6:
        comp_src, idx_map = _compact_with_map(source)
        pos = comp_src.find(comp_cit)
        if pos != -1:
            start = idx_map[pos]
            end = idx_map[pos + len(comp_cit) - 1] + 1
            return source[start:end].strip()

        # 1b. CV 2 cột bị chèn chữ cột phải vào giữa câu (vd: "...簡単なショッピ GPA: 3.14\nング...")
        # -> lấy đúng đoạn chung liên tiếp dài nhất (>= 12 ký tự) nằm nguyên văn trong source
        match = SequenceMatcher(None, comp_cit, comp_src, autojunk=False).find_longest_match(
            0, len(comp_cit), 0, len(comp_src)
        )
        if match.size >= 12 and match.size >= min(12, int(len(comp_cit) * 0.35)):
            start = idx_map[match.b]
            end = idx_map[match.b + match.size - 1] + 1
            return source[start:end].strip()

    # 2. Khớp dòng/câu gần nhất trong source nếu độ tương đồng cao (>= 0.55)
    segments = [seg.strip() for seg in re.split(r"[\n;]+", source) if len(seg.strip()) >= 12]
    best_seg: str | None = None
    best_score = 0.0
    for seg in segments:
        score = SequenceMatcher(None, norm_cit, normalize(seg)).ratio()
        if score > best_score:
            best_score = score
            best_seg = seg
    if best_seg and best_score >= 0.55:
        return best_seg[:220].strip()
    return None


def _snap_citations_to_source(content: PlanContent, context: dict) -> None:
    """Chuẩn hóa lại trích dẫn bị lệch ngắt dòng/dấu câu sang đúng chuỗi con nguyên văn trong cv/jd."""
    cv_src = str(context.get("cv", ""))
    jd_src = str(context.get("jd", ""))
    for q in content.questions:
        if not q.context_citation or q.citation_source == "none":
            continue
        primary_key = q.citation_source
        secondary_key = "jd" if primary_key == "cv" else "cv"
        primary_src = cv_src if primary_key == "cv" else jd_src
        secondary_src = jd_src if primary_key == "cv" else cv_src

        matched = _find_verbatim_slice(q.context_citation, primary_src)
        if matched:
            q.context_citation = matched
            continue
        swapped = _find_verbatim_slice(q.context_citation, secondary_src)
        if swapped:
            q.context_citation = swapped
            q.citation_source = secondary_key


async def generate_interview_plan(context: dict) -> PlanContent:
    from src.agents.interview_graph import run_interview_graph

    settings = get_settings()
    interview_settings = get_interview_settings()
    api_key = interview_settings.llm_api_key or settings.openai_api_key
    base_url = interview_settings.llm_base_url or settings.openai_base_url
    model = interview_settings.llm_model or settings.model_generate
    if not api_key or api_key.startswith("your-"):
        raise RuntimeError("INTERVIEW_LLM_NOT_CONFIGURED")

    prompt = _get_interview_prompt()
    system_content = prompt + "\nSchema JSON:\n" + json.dumps(
        PlanContent.model_json_schema(), ensure_ascii=False, separators=(",", ":")
    )
    user_content = json.dumps(context, ensure_ascii=False, separators=(",", ":"))

    base_messages = [
        {"role": "system", "content": system_content},
        {"role": "user", "content": user_content},
    ]

    async with borrow_openai_client(
        AsyncOpenAI,
        _ORIGIN_ASYNC_OPENAI,
        api_key=api_key,
        base_url=base_url or None,
        timeout=interview_settings.llm_timeout_seconds,
        max_retries=0,
    ) as client:

        async def _create_valid_plan(messages: list[dict[str, str]]) -> tuple[PlanContent, str]:
            for attempt in range(2):
                result = await client.chat.completions.create(
                    model=model,
                    temperature=0,
                    max_tokens=3500,
                    messages=messages,
                    response_format={"type": "json_object"},
                )
                usage = getattr(result, "usage", None)
                if usage is not None:
                    from src.services.ai_usage_service import extract_cached_tokens, record_ai_usage

                    await record_ai_usage(
                        feature="interview_plan",
                        model=model,
                        prompt_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
                        completion_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
                        cached_tokens=extract_cached_tokens(usage),
                        total_tokens=int(getattr(usage, "total_tokens", 0) or 0),
                    )
                raw_reply = result.choices[0].message.content or "{}"
                try:
                    return PlanContent.model_validate_json(raw_reply), raw_reply
                except ValidationError as exc:
                    if attempt:
                        raise
                    fields = [
                        f"{'.'.join(map(str, issue['loc'])) or 'root'} ({issue['type']})"
                        for issue in exc.errors(include_input=False, include_context=False, include_url=False)[:12]
                    ]
                    logger.warning("Interview plan schema rejected; requesting one repair (%d validation issues)", exc.error_count())
                    messages = [
                        *messages,
                        {"role": "assistant", "content": raw_reply},
                        {"role": "user", "content": (
                            "JSON vừa trả về không đúng schema kế hoạch. Các trường lỗi: "
                            + "; ".join(fields)
                            + ". Trả lại toàn bộ một JSON object đúng schema đã cung cấp; "
                            "giữ 5–8 câu hỏi, orderIndex liên tục từ 0 và tổng thời lượng agenda bằng durationMinutes."
                        )},
                    ]
            raise AssertionError("Unreachable schema repair state")

        async def _initial_plan(_ctx: dict) -> tuple[PlanContent, str]:
            return await _create_valid_plan(base_messages)

        async def _repair_plan(_ctx: dict, prev_reply: str, issues: list[str]) -> tuple[PlanContent, str]:
            repair_instruction = (
                "JSON bạn vừa trả về có các lỗi sau:\n"
                + "\n".join(f"- {msg}" for msg in issues)
                + "\n\nHãy giữ nguyên cấu trúc JSON hợp lệ và CHỈ sửa các câu bị lỗi. "
                "Rút `questionText` dài còn tối đa 35 từ, chỉ một ý chính. "
                "mỗi `contextCitation` PHẢI là chuỗi con nguyên văn (copy exact substring, KHÔNG dịch sang tiếng Việt nếu nguồn là tiếng Anh) "
                "nằm đúng trong trường `cv` hoặc `jd` của dữ liệu gốc. Trả về đầy đủ JSON theo đúng schema."
            )
            return await _create_valid_plan([
                *base_messages,
                {"role": "assistant", "content": prev_reply},
                {"role": "user", "content": repair_instruction},
            ])

        content, _trace = await run_interview_graph(
            context,
            initial_plan_fn=_initial_plan,
            repair_plan_fn=_repair_plan,
            max_repairs=1,
        )
        return content
