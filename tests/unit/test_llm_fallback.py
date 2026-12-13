"""Unit: LLM fallback chain."""

from __future__ import annotations

import pytest

from app.core.errors import AppError
from app.core.llm.base import LLMResponse
from app.core.llm.fallback import FallbackLLMProvider
from app.core.llm.gemini import TransientLLMError

pytestmark = pytest.mark.unit


class Boom:
    name = "primary"

    def extract(self, data, mime_type, prompt):
        raise TransientLLMError("rate limited")


class Ok:
    name = "secondary"

    def extract(self, data, mime_type, prompt):
        return LLMResponse(text="{}", model="s", latency_ms=1, provider="secondary")


def test_fallback_success():
    out = FallbackLLMProvider(Boom(), Ok()).extract(b"x", "application/pdf", "p")
    assert out.provider == "primary->secondary"


def test_fallback_exhausted():
    with pytest.raises(AppError) as exc:
        FallbackLLMProvider(Boom(), Boom()).extract(b"x", "application/pdf", "p")
    assert exc.value.code == "LLM_FALLBACK_EXHAUSTED"
