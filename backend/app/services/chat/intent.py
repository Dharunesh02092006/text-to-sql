"""Intent routing for chat messages.

Routes database-management requests before ordinary data-query SQL generation.
Uses rule-based pattern matching first (deterministic, safe), with Qwen used
only for language understanding when patterns do not match. Free-form model
output never determines a privileged operation without backend validation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from app.core.logging import logger

INTENT_DATA_QUERY = "DATA_QUERY"
INTENT_CREATE_DATABASE = "CREATE_DATABASE"
INTENT_LIST_DATABASES = "LIST_DATABASES"
INTENT_SHOW_DATABASE_DETAILS = "SHOW_DATABASE_DETAILS"
INTENT_CHECK_DATABASE_EXISTS = "CHECK_DATABASE_EXISTS"
INTENT_TEST_DATABASE = "TEST_DATABASE"
INTENT_REGISTER_DATABASE = "REGISTER_DATABASE"
INTENT_DROP_DATABASE = "DROP_DATABASE"
INTENT_SWITCH_DATABASE = "SWITCH_DATABASE"
INTENT_CREATE_TABLE = "CREATE_TABLE"
INTENT_COUNT_TABLES = "COUNT_TABLES"
INTENT_UPDATE_RECORD = "UPDATE_RECORD"

MANAGEMENT_INTENTS = {
    INTENT_CREATE_DATABASE,
    INTENT_LIST_DATABASES,
    INTENT_SHOW_DATABASE_DETAILS,
    INTENT_CHECK_DATABASE_EXISTS,
    INTENT_TEST_DATABASE,
    INTENT_REGISTER_DATABASE,
    INTENT_DROP_DATABASE,
    INTENT_SWITCH_DATABASE,
    INTENT_COUNT_TABLES,
}


@dataclass
class IntentResult:
    intent: str
    confidence: float
    entities: dict  # e.g. {"database": "college_db", "table": "students"}


def _extract_database(message: str) -> Optional[str]:
    """Extract a database identifier from a message, if one is named."""
    lowered = message.lower()
    patterns = [
        r"database\s+(?:called|named)\s+['\"`]?([A-Za-z_][A-Za-z0-9_]*)['\"`]?",
        r"['\"`]?([A-Za-z_][A-Za-z0-9_]*)['\"`]?\s+database",
    ]
    for pattern in patterns:
        match = re.search(pattern, lowered)
        if match:
            name = match.group(1)
            if name not in {"called", "named", "the", "a", "an", "my", "this", "that"}:
                return name
    return None


def _extract_after_switch(message: str) -> Optional[str]:
    """Extract a database name following 'switch', 'use', or 'change'."""
    lowered = message.lower()
    pattern = r"\b(switch|use|change)\b\s+(?:to\s+)?(?:the\s+)?(?:database\s+)?['\"`]?([A-Za-z_][A-Za-z0-9_]*)['\"`]?"
    match = re.search(pattern, lowered)
    if match:
        name = match.group(2)
        if name not in {"to", "the", "database", "a", "an", "my"}:
            return name
    return None


def _extract_identifier(message: str, keyword: str) -> Optional[str]:
    lowered = message.lower()
    kw = keyword.lower()
    pattern = rf"{kw}\s+(?:a\s+)?(?:table\s+)?['\"`]?([A-Za-z_][A-Za-z0-9_]*)['\"`]?"
    match = re.search(pattern, lowered)
    return match.group(1) if match else None


def route(message: str, llm_hint: Optional[str] = None) -> IntentResult:
    """Classify a user message into an intent.

    ``llm_hint`` is an optional suggestion from the language model; it is only
    used when rule-based routing is inconclusive and is always validated by the
    backend before any privileged operation.
    """
    lowered = message.strip().lower()

    if (
        re.search(r"\bhow many\b.*\btables?\b", lowered)
        or re.search(r"\b(?:number|count)\s+of\s+tables?\b", lowered)
        or re.search(r"\btable\s+count\b", lowered)
    ):
        return IntentResult(INTENT_COUNT_TABLES, 0.95, {})

    # Drop / delete database (destructive -> confirmation).
    if re.search(r"\b(drop|delete|remove)\b.*?\bdatabase\b", lowered):
        return IntentResult(INTENT_DROP_DATABASE, 0.95, {"database": _extract_database(message) or ""})

    # Create database.
    if re.search(r"\bcreate\s+(?:a\s+)?database\b", lowered):
        return IntentResult(INTENT_CREATE_DATABASE, 0.95, {"database": _extract_database(message) or ""})

    # List databases.
    if re.search(r"\b(list|show|my)\s+databases\b", lowered) or lowered in {"list databases", "show databases"}:
        return IntentResult(INTENT_LIST_DATABASES, 0.95, {})

    # Test connection / database.
    if re.search(r"\btest\s+(?:the\s+)?(?:connection|database)\b", lowered) or "test connection" in lowered:
        return IntentResult(INTENT_TEST_DATABASE, 0.9, {})

    # Switch / use database.
    if re.search(r"\b(switch|use|change)\b", lowered):
        name = _extract_after_switch(message) or _extract_database(message)
        return IntentResult(INTENT_SWITCH_DATABASE, 0.9, {"database": name or ""})

    # Register database.
    if re.search(r"\bregister\s+(?:a\s+)?database\b", lowered) or re.search(r"\badd\s+(?:a\s+)?connection\b", lowered):
        return IntentResult(INTENT_REGISTER_DATABASE, 0.85, {})

    # Show database details.
    if re.search(r"\b(show|describe|details|info)\b.*?\bdatabase\b", lowered):
        return IntentResult(INTENT_SHOW_DATABASE_DETAILS, 0.85, {"database": _extract_database(message) or ""})

    # Check database existence.
    if re.search(r"\b(check|exist)\b.*?\bdatabase\b", lowered) or "does" in lowered and "exist" in lowered:
        return IntentResult(INTENT_CHECK_DATABASE_EXISTS, 0.85, {"database": _extract_database(message) or ""})

    # Create table (covers both "create table X" and "create a X table").
    if re.search(r"\bcreate\b.*?\btable\b", lowered):
        table = None
        for pattern in (
            r"table\s+['\"`]?([A-Za-z_][A-Za-z0-9_]*)['\"`]?",
            r"['\"`]?([A-Za-z_][A-Za-z0-9_]*)['\"`]?\s*table\b",
        ):
            match = re.search(pattern, lowered)
            if match:
                table = match.group(1)
                if table not in {"to", "the", "database", "a", "an", "my", "with", "and", "or", "where"}:
                    break
                table = None
        return IntentResult(INTENT_CREATE_TABLE, 0.9, {"table": table or ""})

    # Route record updates before the broad "change database" rule below.
    if re.search(r"\b(?:update|upadate|modify|edit)\b", lowered):
        return IntentResult(INTENT_UPDATE_RECORD, 0.9, {})

    # Default: ordinary data query.
    return IntentResult(INTENT_DATA_QUERY, 0.6, {})
