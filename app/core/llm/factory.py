from __future__ import annotations

from app.core.config import Settings, get_settings
from app.core.llm.base import LLMProvider
from app.core.llm.fake import FakeLLMProvider
from app.core.llm.fallback import FallbackLLMProvider
from app.core.llm.gemini import GeminiProvider

_provider: LLMProvider | None = None


def _build_secondary(settings: Settings) -> LLMProvider | None:
    mode = (settings.llm_fallback_provider or "none").lower()
    if mode in ("", "none", "off", "false"):
        return None
    if mode == "gemini":
        secondary_settings = settings.model_copy(
            update={"gemini_model": settings.gemini_fallback_model}
        )
        return GeminiProvider(secondary_settings)
    if mode == "openai":
        from app.core.llm.openai_provider import OpenAIProvider

        return OpenAIProvider(settings)
    raise RuntimeError(f"Unknown LLM_FALLBACK_PROVIDER: {mode}")


def build_llm_provider(settings: Settings | None = None) -> LLMProvider:
    settings = settings or get_settings()
    if settings.llm_provider == "fake":
        return FakeLLMProvider()

    primary = GeminiProvider(settings)
    secondary = _build_secondary(settings)
    if secondary is None:
        return primary
    return FallbackLLMProvider(primary, secondary)


def get_llm_provider() -> LLMProvider:
    global _provider
    if _provider is not None:
        return _provider
    _provider = build_llm_provider()
    return _provider


def set_llm_provider(provider: LLMProvider | None) -> None:
    global _provider
    _provider = provider
