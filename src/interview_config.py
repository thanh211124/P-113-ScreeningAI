"""Configuration owned by US-19..21; no changes to the team's shared Settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class InterviewSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_prefix="INTERVIEW_")

    enabled: bool = False
    embedded_worker: bool = True
    pii_mode: Literal["legacy", "vault"] = "legacy"
    key_id: str = "v1"
    keys_json: str = "{}"
    poll_seconds: float = Field(default=3, ge=0.1, le=60)
    lease_seconds: int = Field(default=180, ge=30)
    llm_timeout_seconds: float = Field(default=90, ge=1, le=150)
    max_attempts: int = Field(default=3, ge=1, le=5)
    pdf_font_path: str = ""
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""

    @model_validator(mode="after")
    def valid_lease(self):
        if self.lease_seconds <= self.llm_timeout_seconds + 15:
            raise ValueError("Interview lease must exceed the LLM timeout by at least 15 seconds.")
        return self


@lru_cache
def get_interview_settings() -> InterviewSettings:
    return InterviewSettings()
