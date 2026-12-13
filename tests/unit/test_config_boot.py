"""Unit: production boot guards and model defaults."""

from __future__ import annotations

import pytest

from app.core.config import Settings, get_settings

pytestmark = pytest.mark.unit


def _settings(**kwargs) -> Settings:
    get_settings.cache_clear()
    # Avoid reading a local .env that could override test values
    return Settings(_env_file=None, **kwargs)


def test_default_gemini_models():
    s = _settings(app_env="development", database_url="sqlite:///./data/x.db", cron_secret="")
    assert s.gemini_model == "gemini-3.5-flash"
    assert s.gemini_fallback_model == "gemini-3.1-flash-lite"


def test_production_rejects_sqlite():
    s = _settings(
        app_env="production",
        database_url="sqlite:///./data/x.db",
        cron_secret="strong-secret",
        gemini_api_key="x",
        llm_provider="fake",
    )
    with pytest.raises(RuntimeError, match="SQLite"):
        s.validate_for_boot()


def test_production_rejects_weak_cron_secret():
    for bad in ("", "change-me", "CHANGE-ME"):
        s = _settings(
            app_env="production",
            database_url="postgresql+psycopg://u:p@h/db",
            cron_secret=bad,
            gemini_api_key="x",
            llm_provider="fake",
        )
        with pytest.raises(RuntimeError, match="CRON_SECRET"):
            s.validate_for_boot()


def test_production_rejects_weak_admin_token():
    s = _settings(
        app_env="production",
        database_url="postgresql+psycopg://u:p@h/db",
        cron_secret="not-change-me-abc123",
        admin_token="short",
        leads_hash_salt="long-enough-salt!!",
        gemini_api_key="x",
        llm_provider="fake",
    )
    with pytest.raises(RuntimeError, match="ADMIN_TOKEN"):
        s.validate_for_boot()


def test_production_accepts_strong_config():
    s = _settings(
        app_env="production",
        database_url="postgresql+psycopg://u:p@h/db",
        cron_secret="not-change-me-abc123",
        admin_token="a" * 32,
        leads_hash_salt="leads-hash-salt-16",
        gemini_api_key="x",
        llm_provider="fake",
        storage_backend="local",
    )
    s.validate_for_boot()  # must not raise
