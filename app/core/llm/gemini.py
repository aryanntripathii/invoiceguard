from __future__ import annotations

import time

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.llm.base import LLMResponse


class TransientLLMError(AppError):
    status_code = 502
    code = "LLM_TRANSIENT"


class GeminiProvider:
    name = "gemini"

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        if not self.settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not set")

    def extract(self, data: bytes, mime_type: str, prompt: str) -> LLMResponse:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.settings.gemini_api_key)
        started = time.perf_counter()
        try:
            response = client.models.generate_content(
                model=self.settings.gemini_model,
                contents=[
                    types.Content(
                        role="user",
                        parts=[
                            types.Part.from_bytes(data=data, mime_type=mime_type),
                            types.Part.from_text(text=prompt),
                        ],
                    )
                ],
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    response_mime_type="application/json",
                ),
            )
        except Exception as exc:  # noqa: BLE001
            message = str(exc).lower()
            if any(x in message for x in ("429", "500", "502", "503", "timeout", "temporar")):
                raise TransientLLMError(f"Gemini transient error: {exc}") from exc
            raise AppError(f"Gemini extraction failed: {exc}", code="LLM_ERROR", status_code=502) from exc

        latency_ms = int((time.perf_counter() - started) * 1000)
        text = (response.text or "").strip()
        usage = getattr(response, "usage_metadata", None)
        input_tokens = getattr(usage, "prompt_token_count", None) if usage else None
        output_tokens = getattr(usage, "candidates_token_count", None) if usage else None
        return LLMResponse(
            text=text,
            model=self.settings.gemini_model,
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            provider=self.name,
        )
