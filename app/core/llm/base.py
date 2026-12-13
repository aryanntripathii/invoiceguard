from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class LLMResponse:
    text: str
    model: str
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    provider: str = "unknown"


class LLMProvider(Protocol):
    name: str

    def extract(self, data: bytes, mime_type: str, prompt: str) -> LLMResponse:
        """Return raw text (JSON) extracted from the document."""
        ...
