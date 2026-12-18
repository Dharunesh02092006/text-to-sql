"""SQL validation and authorization.

Model-generated SQL is untrusted. This layer parses SQL with sqlparse and
enforces a strict policy before anything is executed against MySQL:

- Only SELECT is allowed for ordinary data queries.
- No multi-statement scripts.
- No access to databases other than the active one.
- No DDL/DML for data-query intent (routed through explicit policy).
- Result limits and statement timeouts are enforced at execution time.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

import sqlparse
from sqlparse.sql import Identifier, IdentifierList, Statement
from sqlparse.tokens import Comment, DML, DDL, Keyword


@dataclass
class ValidationResult:
    valid: bool
    statement_type: Optional[str]  # "SELECT" | "INSERT" | ...
    tables: List[str]
    reason: Optional[str] = None
    sql: Optional[str] = None  # normalized SQL (internal use only)


ALLOWED_DATA_STATEMENTS = {"SELECT"}
# Statement types that require explicit confirmation before execution.
CONFIRMATION_STATEMENTS = {"INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP", "TRUNCATE"}
# Schema-changing / destructive operations.
DESTRUCTIVE_STATEMENTS = {"DROP", "TRUNCATE", "ALTER"}


class SQLValidationError(Exception):
    pass


def normalize_sql(sql: str) -> str:
    return " ".join(sql.split())


def validate_select(sql: str, active_database: Optional[str] = None) -> ValidationResult:
    """Validate an ordinary data-query SELECT statement.

    Returns a ValidationResult. Raises SQLValidationError on any policy
    violation. The returned ``sql`` must never be sent to the frontend.
    """
    if not sql or not sql.strip():
        raise SQLValidationError("empty SQL statement")

    statements = sqlparse.split(sql)
    if len(statements) != 1:
        raise SQLValidationError("only a single SQL statement is allowed")

    stmt = sqlparse.parse(statements[0])[0]
    first_token = stmt.token_first(skip_cm=True)
    if first_token is None:
        raise SQLValidationError("could not parse SQL statement")

    statement_type = first_token.normalized if first_token.is_keyword else ""
    if first_token.ttype in DML:
        statement_type = first_token.normalized.upper()

    if statement_type.upper() != "SELECT":
        raise SQLValidationError(
            f"only SELECT statements are allowed for data queries; got {statement_type}"
        )

    # Reject references to other databases (db.table or `db`.table).
    for token in stmt.flatten():
        if isinstance(token, (Identifier, IdentifierList)):
            for ident in _iter_identifiers(token):
                # get_real_name() strips the qualifier, so inspect the raw
                # token text to detect a qualified name like `other_db`.table.
                raw = ident.value or ""
                name = ident.get_real_name()
                if "." in raw:
                    db_part = raw.split(".")[0].strip("`").strip('"')
                    if active_database and db_part.lower() != active_database.lower():
                        raise SQLValidationError(
                            f"SQL references database '{db_part}', which is outside the active database"
                        )
                elif name and "." in name:
                    db_part = name.split(".")[0].strip("`")
                    if active_database and db_part.lower() != active_database.lower():
                        raise SQLValidationError(
                            f"SQL references database '{db_part}', which is outside the active database"
                        )

    # Fallback: catch qualified references parsed as separate tokens
    # (e.g. FROM other_db.students or JOIN other_db.tbl).
    if active_database:
        for match in re.finditer(
            r"\b(?:from|join|into|update|table)\s+([A-Za-z_`][A-Za-z0-9_`]*)\.([A-Za-z_`][A-Za-z0-9_`]*)",
            sql,
            re.IGNORECASE,
        ):
            db_part = match.group(1).strip("`")
            if db_part.lower() != active_database.lower():
                raise SQLValidationError(
                    f"SQL references database '{db_part}', which is outside the active database"
                )

    tables = _extract_tables(stmt)
    return ValidationResult(valid=True, statement_type="SELECT", tables=tables, sql=normalize_sql(sql))


def validate_update(sql: str, active_database: Optional[str] = None) -> ValidationResult:
    """Validate a single-table UPDATE scoped to an explicit WHERE clause."""
    if not sql or not sql.strip():
        raise SQLValidationError("empty SQL statement")

    statements = sqlparse.split(sql)
    if len(statements) != 1:
        raise SQLValidationError("only a single SQL statement is allowed")

    stmt = sqlparse.parse(statements[0])[0]
    tokens = [token for token in stmt.tokens if not token.is_whitespace]
    if any(token.ttype in Comment for token in stmt.flatten()):
        raise SQLValidationError("SQL comments are not allowed")
    if len(tokens) < 4 or tokens[0].normalized.upper() != "UPDATE":
        raise SQLValidationError("only UPDATE statements are allowed")
    if tokens[2].normalized.upper() != "SET" or not isinstance(tokens[1], Identifier):
        raise SQLValidationError("UPDATE must target exactly one table")
    if not isinstance(tokens[-1], sqlparse.sql.Where):
        raise SQLValidationError("UPDATE must include a WHERE clause")
    if not tokens[-1].value[len("WHERE"):].strip():
        raise SQLValidationError("UPDATE WHERE clause cannot be empty")

    raw_table = tokens[1].value.strip()
    table_parts = [part.strip().strip("`").strip('"') for part in raw_table.split(".")]
    if (
        len(table_parts) > 2
        or any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", part) for part in table_parts)
    ):
        raise SQLValidationError("UPDATE must target one unaliased table")
    if len(table_parts) == 2 and active_database:
        if table_parts[0].lower() != active_database.lower():
            raise SQLValidationError(
                f"SQL references database '{table_parts[0]}', which is outside the active database"
            )

    tables = _extract_tables(stmt)
    if len(tables) != 1:
        raise SQLValidationError("UPDATE must target exactly one table")

    return ValidationResult(
        valid=True,
        statement_type="UPDATE",
        tables=tables,
        sql=normalize_sql(sql),
    )


def validate_general(sql: str) -> ValidationResult:
    """Validate an arbitrary statement for management/DDL/DML policy.

    Used for schema-changing operations that require confirmation. Returns the
    statement type so the caller can decide whether confirmation is needed.
    """
    if not sql or not sql.strip():
        raise SQLValidationError("empty SQL statement")

    statements = sqlparse.split(sql)
    if len(statements) != 1:
        raise SQLValidationError("only a single SQL statement is allowed")

    stmt = sqlparse.parse(statements[0])[0]
    first_token = stmt.token_first(skip_cm=True)
    if first_token is None:
        raise SQLValidationError("could not parse SQL statement")

    statement_type = first_token.normalized.upper() if first_token.is_keyword else ""
    tables = _extract_tables(stmt)
    return ValidationResult(valid=True, statement_type=statement_type, tables=tables, sql=normalize_sql(sql))


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------
def _iter_identifiers(token) -> List[Identifier]:
    found: List[Identifier] = []
    if isinstance(token, IdentifierList):
        for ident in token.get_identifiers():
            found.extend(_iter_identifiers(ident))
    elif isinstance(token, Identifier):
        found.append(token)
    return found


def _extract_tables(stmt: Statement) -> List[str]:
    tables: List[str] = []
    from_seen = False
    for token in stmt.tokens:
        if token.is_keyword and token.normalized.upper() in ("FROM", "JOIN", "INTO", "TABLE", "UPDATE"):
            from_seen = True
            continue
        if from_seen and isinstance(token, (Identifier, IdentifierList)):
            for ident in _iter_identifiers(token):
                name = ident.get_real_name()
                if name and name not in tables:
                    tables.append(name)
            from_seen = False
    return tables
