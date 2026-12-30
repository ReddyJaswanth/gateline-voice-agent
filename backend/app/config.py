from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    public_base_url: str = "http://localhost:8000"

    # LLM settings
    llm_provider: Literal["mock", "gemini"] = "mock"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_model_fallback: str = "gemini-3.8-flash"

    # Twilio settings
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""
    twilio_validate_signature: bool = True

    # Feature flags
    sms_enabled: bool = False
    sms_allowlist_e164: str = ""
    transfer_enabled: bool = False
    transfer_agent_phone_number: str = ""

    # Storage
    database_url: str = "sqlite+aiosqlite:///./data/gateline.db"

    # Guardrails & caps
    max_call_seconds: int = Field(default=240, ge=30, le=900)
    max_turns: int = Field(default=18, ge=4, le=60)
    max_tool_rounds: int = Field(default=3, ge=1, le=6)
    llm_timeout_seconds: float = Field(default=6.0, ge=1.0, le=20.0)
    silence_prompt_seconds: float = Field(default=10.0, ge=3.0, le=60.0)
    silence_close_seconds: float = Field(default=10.0, ge=3.0, le=60.0)
    hold_ttl_seconds: int = Field(default=300, ge=30, le=1800)
    daily_call_cap: int = Field(default=50, ge=1, le=500)

    # Operator token for demo reset
    admin_reset_token: str = "dev-reset-token"

    @property
    def resolved_database_url(self) -> str:
        prefix = "sqlite+aiosqlite:///"
        if not self.database_url.startswith(prefix):
            return self.database_url
        raw_path = self.database_url[len(prefix) :]
        if raw_path == ":memory:":
            return self.database_url
        db_path = Path(raw_path)
        if not db_path.is_absolute():
            db_path = (BACKEND_DIR / db_path).resolve()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        return f"{prefix}{db_path.as_posix()}"

    @property
    def public_wss_url(self) -> str:
        base = self.public_base_url.rstrip("/")
        if base.startswith("https://"):
            return "wss://" + base[len("https://") :]
        if base.startswith("http://"):
            return "ws://" + base[len("http://") :]
        return base

    @property
    def sms_allowlist(self) -> set[str]:
        return {item.strip() for item in self.sms_allowlist_e164.split(",") if item.strip()}

    def is_sms_allowed(self, phone_e164: str) -> bool:
        if not self.sms_enabled or not self.twilio_account_sid or not self.twilio_auth_token:
            return False
        if not self.twilio_phone_number or not phone_e164:
            return False
        allowlist = self.sms_allowlist
        if allowlist:
            return phone_e164 in allowlist
        return True


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
