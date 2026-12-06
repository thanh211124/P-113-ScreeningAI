"""Cascade LLM router — model rẻ cho việc rẻ, model mạnh cho việc mạnh.

Vì sao tồn tại: template cũ dùng MỘT model cho mọi việc — đội nào cũng
đốt gpt-4o để classify query (bài học cost-management + good practice
router 2 tầng). `get_llm(task_type)` là điểm duy nhất quyết định model:

- "classify": model rẻ (gpt-4o-mini) — reason node, routing, guardrail mềm
- "generate": model mạnh (gpt-4o) — sinh câu trả lời cuối
- "judge":    model KHÁC generator — tránh self-preference bias khi tự
              chấm điểm (bài học team 002 DevCoach: judge phải tách khỏi
              generator, nếu không eval sẽ tự khen chính nó)

Đổi model = đổi 1 dòng .env, không sửa code.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Literal

from langchain_openai import ChatOpenAI

from src.config import get_settings

TaskType = Literal["classify", "generate", "judge"]

_SHARED_OPENAI_CLIENTS: dict[tuple[str, str, float, int], Any] = {}


@asynccontextmanager
async def borrow_openai_client(
    client_cls: type[Any],
    origin_cls: type[Any],
    *,
    api_key: str,
    base_url: str | None = None,
    timeout: float = 30.0,
    max_retries: int = 0,
) -> AsyncIterator[Any]:
    """Reuse pooled AsyncOpenAI client in prod/dev; use `async with` for monkeypatched test fakes."""
    kwargs: dict[str, Any] = {"api_key": api_key, "timeout": timeout, "max_retries": max_retries}
    if base_url:
        kwargs["base_url"] = base_url
    if client_cls is origin_cls:
        key = (api_key, base_url or "", float(timeout), int(max_retries))
        client = _SHARED_OPENAI_CLIENTS.get(key)
        if client is None:
            client = client_cls(**kwargs)
            _SHARED_OPENAI_CLIENTS[key] = client
        yield client
        return
    async with client_cls(**kwargs) as client:
        yield client

_TASK_TO_SETTING = {
    "classify": "model_classify",
    "generate": "model_generate",
    "judge": "model_judge",
}


_PLACEHOLDER_KEYS = {"", "sk-your-key-here", "your-openai-key", "test-key"}


def has_llm_credentials() -> bool:
    """True nếu đã cấu hình API key thật (không phải giá trị mẫu trong .env.example / CI)."""
    return get_settings().openai_api_key.strip() not in _PLACEHOLDER_KEYS


def get_llm(task_type: TaskType = "generate", *, max_tokens: int | None = None) -> ChatOpenAI:
    """Trả về LLM phù hợp với loại task (cascade router).

    Args:
        task_type: "classify" | "generate" | "judge".

    Raises:
        ValueError: nếu cấu hình để judge trùng model generate — đánh mất
            tính khách quan của eval (fail loudly, không fallback im lặng).
    """
    settings = get_settings()

    if task_type == "judge" and settings.model_judge == settings.model_generate:
        raise ValueError(
            "MODEL_JUDGE phải khác MODEL_GENERATE — judge trùng generator "
            "gây self-preference bias (xem team 002 RCA về eval tự khen). "
            "Sửa MODEL_JUDGE trong .env."
        )

    model_name = getattr(settings, _TASK_TO_SETTING[task_type])
    # Judge cần temperature thấp để chấm điểm ổn định, không sáng tạo.
    temperature = 0.0 if task_type in ("classify", "judge") else settings.llm_temperature

    kwargs: dict = {
        "model": model_name,
        "api_key": settings.openai_api_key,
        "temperature": temperature,
        # OpenRouter / endpoint tương thích OpenAI — để trống thì dùng api.openai.com.
        "base_url": settings.openai_base_url or None,
    }
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
    return ChatOpenAI(**kwargs)
