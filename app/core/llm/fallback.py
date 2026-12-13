from __future__ import annotations

import logging

from app.core.errors import AppError
from app.core.llm.base import LLMProvider, LLMResponse
from app.core.llm.gemini import TransientLLMError

logger = logging.getLogger(__name__)


class FallbackLLMProvider:
    """Try primary; on transient failure, try secondary once."""

    name = "fallback"

    def __init__(self, primary: LLMProvider, secondary: LLMProvider | None = None):
        self.primary = primary
        self.secondary = secondary

    def extract(self, data: bytes, mime_type: str, prompt: str) -> LLMResponse:
        try:
            return self.primary.extract(data, mime_type, prompt)
        except TransientLLMError as primary_exc:
            if self.secondary is None:
                raise
            logger.warning(
                "Primary LLM transient failure; trying fallback",
                extra={"action": "llm_fallback"},
            )
            try:
                response = self.secondary.extract(data, mime_type, prompt)
                return LLMResponse(
                    text=response.text,
                    model=response.model,
                    latency_ms=response.latency_ms,
                    input_tokens=response.input_tokens,
                    output_tokens=response.output_tokens,
                    provider=f"{self.primary.name}->{response.provider}",
                )
            except Exception as secondary_exc:  # noqa: BLE001
                raise AppError(
                    f"Primary and fallback LLM failed: {primary_exc}; {secondary_exc}",
                    code="LLM_FALLBACK_EXHAUSTED",
                    status_code=502,
                ) from secondary_exc
