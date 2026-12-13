from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    database_url: str = "sqlite:///./data/invoiceguard.db"

    llm_provider: str = "gemini"  # gemini | fake
    llm_fallback_provider: str = "none"  # none | gemini | openai
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    gemini_fallback_model: str = "gemini-3.1-flash-lite"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str = "https://api.openai.com/v1"
    llm_timeout_seconds: float = 60.0

    storage_backend: str = "local"  # local | supabase
    storage_dir: str = "./data/storage"
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "invoices"

    max_upload_mb: int = 10
    max_files_per_request: int = 10

    jobs_mode: str = "thread"  # thread | inline
    job_max_attempts: int = 3

    upload_rate_per_minute: int = 30
    demo_mode: bool = False
    default_retention_days: int = 90
    cron_secret: str = ""
    admin_token: str = ""
    leads_hash_salt: str = ""
    analytics_events_retention_days: int = 180

    # Lead notifications (optional — NullNotifier when unset)
    notify_telegram_bot_token: str = ""
    notify_telegram_chat_id: str = ""
    resend_api_key: str = ""
    notify_email_to: str = ""

    @field_validator("app_env", "storage_backend", "llm_provider", "llm_fallback_provider")
    @classmethod
    def normalize_lower(cls, value: str) -> str:
        return (value or "").lower()

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def storage_path(self) -> Path:
        path = Path(self.storage_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def validate_for_boot(self) -> None:
        if not self.is_production:
            return
        if self.database_url.startswith("sqlite"):
            raise RuntimeError(
                "DATABASE_URL must not be SQLite in production — use Postgres (e.g. Supabase pooler)"
            )
        if not self.cron_secret or self.cron_secret.strip().lower() in {"", "change-me"}:
            raise RuntimeError("CRON_SECRET must be set to a strong value in production (not empty or change-me)")
        if not self.admin_token or len(self.admin_token) < 32:
            raise RuntimeError("ADMIN_TOKEN must be set to at least 32 characters in production")
        if not self.leads_hash_salt or len(self.leads_hash_salt) < 16:
            raise RuntimeError("LEADS_HASH_SALT must be set to at least 16 characters in production")
        if self.llm_provider == "gemini" and not self.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is required in production when LLM_PROVIDER=gemini")
        if self.storage_backend == "supabase":
            if not self.supabase_url or not self.supabase_service_role_key:
                raise RuntimeError(
                    "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required when STORAGE_BACKEND=supabase"
                )
        if self.llm_fallback_provider == "openai" and not self.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY required when LLM_FALLBACK_PROVIDER=openai in production")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.validate_for_boot()
    return settings
