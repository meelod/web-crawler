from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any, Awaitable, Callable

from google import genai
from google.genai import types
from google.genai.errors import ClientError

from app.config import settings
from app.utils.trace import trace

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
BASE_RETRY_DELAY = 10  # seconds


class GeminiClient:
    """Calls Gemini for text or PDF analysis. Uses primary model; on 429 can switch to optional fallback models or retry with backoff."""

    def __init__(self) -> None:
        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not set")
        fallback = [
            m.strip()
            for m in settings.gemini_fallback_models.split(",")
            if m.strip()
        ]
        self.models = [settings.gemini_model, *fallback]
        self.model_index = 0
        self.model = self.models[self.model_index]
        self.client = genai.Client(api_key=settings.gemini_api_key)
        trace(f"[gemini.init] models={self.models}")

    async def analyze_text(self, prompt: str) -> str:
        return await self._call_with_retry(self._analyze_text, prompt)

    async def analyze_pdf_bytes(self, pdf_bytes: bytes, prompt: str) -> str:
        return await self._call_with_retry(self._analyze_pdf, pdf_bytes, prompt)

    async def _analyze_text(self, prompt: str) -> str:
        loop = asyncio.get_running_loop()
        trace(f"[gemini.text] model={self.model} prompt_chars={len(prompt)}")

        def _call():
            return self.client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    max_output_tokens=4096,
                ),
            )

        response = await loop.run_in_executor(None, _call)
        text = response.text or ""
        if not text.strip():
            trace("[gemini.text] empty_response=true")
            raise RuntimeError("Gemini returned empty text response")
        trace(f"[gemini.text] response_chars={len(text)}")
        return text

    async def _analyze_pdf(self, pdf_bytes: bytes, prompt: str) -> str:
        loop = asyncio.get_running_loop()
        trace(
            f"[gemini.pdf] model={self.model} bytes={len(pdf_bytes)} prompt_chars={len(prompt)}"
        )

        def _call():
            return self.client.models.generate_content(
                model=self.model,
                contents=[
                    types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"),
                    prompt,
                ],
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    max_output_tokens=4096,
                ),
            )

        response = await loop.run_in_executor(None, _call)
        text = response.text or ""
        if not text.strip():
            trace("[gemini.pdf] empty_response=true")
            raise RuntimeError("Gemini returned empty PDF response")
        trace(f"[gemini.pdf] response_chars={len(text)}")
        return text

    async def _call_with_retry(
        self,
        fn: Callable[..., Awaitable[str]],
        *args: Any,
    ) -> str:
        """Try each model in order. For each model, retry up to MAX_RETRIES on
        retryable errors (429, empty response). Move to next model on exhaustion."""
        last_error: Exception | None = None
        for model_idx, model_name in enumerate(self.models):
            self.model = model_name
            for attempt in range(MAX_RETRIES):
                try:
                    trace(
                        f"[gemini.retry] model={model_name} attempt={attempt + 1}/{MAX_RETRIES}"
                    )
                    return await fn(*args)
                except Exception as e:
                    last_error = e
                    if not self._is_retryable_error(e):
                        trace(f"[gemini.retry] non_retryable_error={e}")
                        raise
                    delay = self._retry_delay_seconds(e, attempt)
                    trace(f"[gemini.retry] retryable model={model_name} delay={delay:.0f}s error={e}")
                    await asyncio.sleep(delay)
            # Exhausted retries for this model, try next
            trace(f"[gemini.retry] exhausted_model={model_name} trying_next={model_idx + 1 < len(self.models)}")
        # Reset to primary model for future calls
        self.model = self.models[0]
        if last_error:
            trace(f"[gemini.retry] all_models_exhausted error={last_error}")
            raise last_error
        raise RuntimeError("LLM call failed unexpectedly")

    def _is_retryable_error(self, error: Exception) -> bool:
        if isinstance(error, ClientError):
            return "429" in str(error) or "RESOURCE_EXHAUSTED" in str(error)

        message = str(error).lower()
        return (
            "429" in message
            or "rate limit" in message
            or "resource_exhausted" in message
            or "empty" in message  # empty responses are retryable
        )

    def _retry_delay_seconds(self, error: Exception, attempt: int) -> float:
        # Short delay for empty responses, longer for rate limits
        if "empty" in str(error).lower():
            return 2 * (attempt + 1)
        delay = BASE_RETRY_DELAY * (2 ** attempt)
        retry_match = re.search(r"retry (?:in|after)\s+(\d+\.?\d*)s?", str(error), re.IGNORECASE)
        if retry_match:
            delay = max(float(retry_match.group(1)) + 1, delay)
        return delay


def parse_json_response(text: str) -> dict | list:
    # Strip markdown code blocks if present
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Recover from responses that include explanation text around JSON.
    # Try array first since batch match responses are always arrays.
    for opener, closer in (("[", "]"), ("{", "}")):
        start = text.find(opener)
        if start == -1:
            continue
        depth = 0
        for idx in range(start, len(text)):
            ch = text[idx]
            if ch == opener:
                depth += 1
            elif ch == closer:
                depth -= 1
                if depth == 0:
                    candidate = text[start : idx + 1]
                    try:
                        return json.loads(candidate)
                    except json.JSONDecodeError:
                        break
    raise json.JSONDecodeError("Could not parse JSON from model response", text, 0)
