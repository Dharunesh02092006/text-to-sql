"""Mock LLM provider for local development and tests.

This provider is used when ``USE_MOCK_LLM=true`` or when the real Kaggle
endpoint is not configured. It produces deterministic, conversational
responses that reflect the user's intent without ever exposing SQL. It does
NOT connect to MySQL or execute any database operation.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from app.core.config import get_settings
from app.core.logging import logger
from app.services.llm.provider import LLMProvider


class MockLLMProvider(LLMProvider):
    """Deterministic stand-in for Qwen. Safe for offline development/tests."""

    def __init__(self) -> None:
        settings = get_settings()
        self._model = settings.QWEN_MODEL_NAME
        self._available = True

    @property
    def name(self) -> str:
        return "mock-llm"

    @property
    def is_available(self) -> bool:
        return self._available

    async def health(self) -> dict:
        return {
            "available": True,
            "detail": "Mock LLM provider (offline development)",
            "provider": self.name,
            "model": self._model,
        }

    def chat(
        self,
        messages: list[dict],
        temperature: float = 0.2,
        max_tokens: Optional[int] = None,
    ) -> str:
        user_message = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                user_message = str(m.get("content", ""))
                break

        response = self._deterministic_response(user_message)
        logger.info("mock LLM responded to message (length=%d)", len(user_message))
        return response

    @staticmethod
    def _deterministic_response(message: str) -> str:
        text = message.strip()
        lowered = text.lower()

        if any(w in lowered for w in ("create database", "create a database")):
            match = re.search(r"database\s+(?:called\s+)?['\"`]?([A-Za-z_][A-Za-z0-9_]*)['\"`]?", lowered)
            name = match.group(1) if match else "<database>"
            return (
                f"I can create the database '{name}' for you. "
                f"This is a schema-changing operation. Shall I proceed?"
            )

        if any(w in lowered for w in ("drop database", "delete database")):
            match = re.search(r"(?:drop|delete)\s+(?:the\s+)?database\s+['\"`]?([A-Za-z_][A-Za-z0-9_]*)['\"`]?", lowered)
            name = match.group(1) if match else "<database>"
            return (
                f"Dropping the database '{name}' is destructive and cannot be undone. "
                f"Please confirm that you want to proceed."
            )

        if any(w in lowered for w in ("list databases", "show databases", "my databases")):
            return "Here are the databases available on your connection."

        if "switch" in lowered and "database" in lowered:
            return "I can switch your active database. Which database would you like to use?"

        if "test" in lowered and ("connection" in lowered or "database" in lowered):
            return "I can test your MySQL connection. Shall I run the connection test now?"

        if any(w in lowered for w in ("create table", "add table")):
            return "I can create that table for you. Shall I proceed?"

        if any(w in lowered for w in ("how many", "count", "list", "show", "find", "get")):
            return "I ran your request against the active database. Here is the result."

        return "I received your message. How can I help you with your database?"
