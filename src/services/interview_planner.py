"""LLM adapter, injectable at the worker boundary for deterministic tests."""

import json

from openai import AsyncOpenAI

from src.config import get_settings
from src.interview_config import get_interview_settings
from src.schemas.interview import PlanContent
from src.services.interview_context import validate_grounding


async def generate_interview_plan(context: dict) -> PlanContent:
    settings = get_settings()
    interview_settings = get_interview_settings()
    api_key = interview_settings.llm_api_key or settings.openai_api_key
    base_url = interview_settings.llm_base_url or settings.openai_base_url
    model = interview_settings.llm_model or settings.model_generate
    if not api_key or api_key.startswith("your-"):
        raise RuntimeError("INTERVIEW_LLM_NOT_CONFIGURED")
    from pathlib import Path

    prompt = (Path(__file__).resolve().parents[2] / "prompts" / "interview_planner.md").read_text(encoding="utf-8")
    kwargs = {"api_key": api_key, "timeout": interview_settings.llm_timeout_seconds, "max_retries": 0}
    if base_url:
        kwargs["base_url"] = base_url
    async with AsyncOpenAI(**kwargs) as client:
        result = await client.chat.completions.create(
            model=model, temperature=0,
            messages=[{"role": "system", "content": prompt + "\nSchema JSON:\n" + json.dumps(PlanContent.model_json_schema())},
                      {"role": "user", "content": json.dumps(context, ensure_ascii=False)}],
            response_format={"type": "json_object"},
        )
    content = PlanContent.model_validate_json(result.choices[0].message.content or "{}")
    validate_grounding(content, context)
    return content
