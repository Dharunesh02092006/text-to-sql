"""Kaggle-hosted Qwen3-8B-AWQ provider.

The endpoint is expected to expose an OpenAI-compatible chat-completions API.
Configuration is read entirely from environment variables:

- ``QWEN_API_BASE_URL`` - base URL of the Kaggle inference endpoint
- ``QWEN_API_KEY`` - API key (optional, depending on the endpoint)
- ``QWEN_MODEL_NAME`` - model name (default ``qwen3-8b-awq``)
- ``QWEN_TIMEOUT_SECONDS`` - per-request timeout
- ``QWEN_MAX_RETRIES`` - bounded retries for transient failures
- ``QWEN_RETRY_BACKOFF_SECONDS`` - backoff between retries

Nothing is hardcoded. If the endpoint is not configured the provider reports
itself as unavailable rather than silently substituting another model.
"""

from __future__ import annotations

import time
from typing import Optional
from urllib.parse import urlparse

from openai import APIConnectionError, APIStatusError, AuthenticationError, OpenAI, RateLimitError

from app.core.config import get_settings
from app.core.logging import logger
from app.services.llm.provider import (
    LLMAuthenticationError,
    LLMProvider,
    LLMResponseTruncatedError,
)

# Transient HTTP statuses worth retrying.
_TRANSIENT_STATUS_CODES = {408, 429, 500, 502, 503, 504}


class KaggleQwenProvider(LLMProvider):
    def __init__(self) -> None:
        settings = get_settings()
        self._base_url = settings.QWEN_API_BASE_URL
        self._api_key = settings.QWEN_API_KEY
        self._model = settings.QWEN_MODEL_NAME
        self._timeout = settings.QWEN_TIMEOUT_SECONDS
        self._max_retries = settings.QWEN_MAX_RETRIES
        self._backoff = settings.QWEN_RETRY_BACKOFF_SECONDS
        self._client: Optional[OpenAI] = None
        self._available = bool(self._base_url)

        if self._base_url:
            try:
                hostname = urlparse(self._base_url).hostname or ""
                default_headers = (
                    {"ngrok-skip-browser-warning": "true"}
                    if hostname.endswith(".ngrok-free.dev")
                    else None
                )
                self._client = OpenAI(
                    base_url=self._base_url,
                    api_key=self._api_key or "EMPTY",
                    timeout=self._timeout,
                    max_retries=0,  # we implement bounded retries ourselves
                    default_headers=default_headers,
                )
            except Exception:  # pragma: no cover - client construction failures
                logger.exception("failed to construct OpenAI client for Kaggle Qwen")
                self._client = None
                self._available = False

    @property
    def name(self) -> str:
        return "kaggle-qwen"

    @property
    def is_available(self) -> bool:
        return self._available and self._client is not None

    async def health(self) -> dict:
        if not self._base_url:
            return {
                "available": False,
                "detail": "QWEN_API_BASE_URL is not configured; real model unreachable",
                "provider": self.name,
                "model": self._model,
            }
        if not self._client:
            return {
                "available": False,
                "detail": "OpenAI client construction failed",
                "provider": self.name,
                "model": self._model,
            }
        return {
            "available": True,
            "detail": "Kaggle Qwen endpoint configured",
            "provider": self.name,
            "model": self._model,
        }

    def chat(
        self,
        messages: list[dict],
        temperature: float = 0.2,
        max_tokens: Optional[int] = None,
    ) -> str:
        if not self._client:
            raise RuntimeError("Kaggle Qwen provider is not configured/reachable")

        last_error: Optional[Exception] = None
        requested_max_tokens = max_tokens
        for attempt in range(self._max_retries + 1):
            try:
                completion = self._client.chat.completions.create(
                    model=self._model,
                    messages=messages,  # type: ignore[arg-type]
                    temperature=temperature,
                    max_tokens=requested_max_tokens,
                )
                choice = completion.choices[0]
                if getattr(choice, "finish_reason", None) == "length":
                    last_error = LLMResponseTruncatedError(
                        "Qwen reached the configured response token limit."
                    )
                    if attempt < self._max_retries:
                        requested_max_tokens = min(
                            (requested_max_tokens or 512) * 2,
                            4096,
                        )
                        continue
                    raise last_error
                return choice.message.content or ""
            except AuthenticationError as exc:
                raise LLMAuthenticationError(
                    "The model endpoint rejected authentication."
                ) from exc
            except LLMResponseTruncatedError:
                raise
            except RateLimitError as exc:
                last_error = exc
                if attempt < self._max_retries and _is_transient_status(exc):
                    time.sleep(self._backoff * (attempt + 1))
                    continue
                raise
            except (APIConnectionError, APIStatusError) as exc:
                last_error = exc
                if attempt < self._max_retries and _is_transient_status(exc):
                    time.sleep(self._backoff * (attempt + 1))
                    continue
                raise
            except Exception as exc:  # pragma: no cover - unexpected provider errors
                logger.exception("unexpected error calling Kaggle Qwen")
                raise RuntimeError(f"Kaggle Qwen inference failed: {exc}") from exc
        raise RuntimeError(f"Kaggle Qwen inference failed after retries: {last_error}")


def _is_transient_status(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None) or getattr(exc, "http_status", None)
    return status in _TRANSIENT_STATUS_CODES
