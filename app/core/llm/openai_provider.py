from __future__ import annotations

import base64
import json
import time

import httpx

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.llm.base import LLMResponse
from app.core.llm.gemini import TransientLLMError


class OpenAIProvider:
    """OpenAI-compatible vision fallback (images). PDFs are not supported here."""

    name = "openai"

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        if not self.settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is not set")

    def extract(self, data: bytes, mime_type: str, prompt: str) -> LLMResponse:
        if mime_type == "application/pdf":
            raise AppError(
                "OpenAI fallback does not accept PDFs directly; use Gemini primary/fallback",
                code="LLM_UNSUPPORTED_MIME",
                status_code=415,
            )

        b64 = base64.b64encode(data).decode("ascii")
        url = f"{self.settings.openai_base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": self.settings.openai_model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{mime_type};base64,{b64}"},
                        },
                    ],
                }
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key}",
            "Content-Type": "application/json",
        }
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                res = client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise TransientLLMError(f"OpenAI timeout: {exc}") from exc
        except httpx.HTTPError as exc:
            raise TransientLLMError(f"OpenAI transport error: {exc}") from exc

        if res.status_code in (429, 500, 502, 503):
            raise TransientLLMError(f"OpenAI transient {res.status_code}: {res.text[:200]}")
        if res.status_code >= 400:
            raise AppError(
                f"OpenAI extraction failed: {res.status_code} {res.text[:200]}",
                code="LLM_ERROR",
                status_code=502,
            )

        body = res.json()
        text = (
            body.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
            .strip()
        )
        usage = body.get("usage") or {}
        latency_ms = int((time.perf_counter() - started) * 1000)
        # Ensure JSON string even if model wraps it
        if text and not text.lstrip().startswith("{"):
            try:
                json.loads(text)
            except json.JSONDecodeError:
                pass
        return LLMResponse(
            text=text,
            model=self.settings.openai_model,
            latency_ms=latency_ms,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            provider=self.name,
        )
