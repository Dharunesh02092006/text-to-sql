"""Schema extraction from a MySQL database.

Connects to a target MySQL database, extracts tables/columns/types, builds
descriptive text for each schema entry, and returns structures ready for
embedding and FAISS indexing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.core.logging import logger


@dataclass
class ColumnInfo:
    name: str
    type: str
    nullable: bool
    default: Optional[str] = None
    comment: Optional[str] = None


@dataclass
class TableInfo:
    name: str
    columns: List[ColumnInfo] = field(default_factory=list)
    comment: Optional[str] = None


def quote_identifier(name: str) -> str:
    """Safely quote a MySQL identifier (backtick escaping)."""
    return "`" + name.replace("`", "``") + "`"


def extract_schema(engine: Engine, database: str) -> List[TableInfo]:
    """Extract tables and columns for ``database`` using information_schema."""
    tables: List[TableInfo] = []
    try:
        with engine.connect() as conn:
            table_rows = conn.execute(
                text(
                    "SELECT table_name, table_comment FROM information_schema.tables "
                    "WHERE table_schema = :db AND table_type = 'BASE TABLE' "
                    "ORDER BY table_name"
                ),
                {"db": database},
            ).all()

            for table_row in table_rows:
                table_name = table_row[0]
                table_comment = table_row[1] or None
                col_rows = conn.execute(
                    text(
                        "SELECT column_name, data_type, is_nullable, column_default, column_comment "
                        "FROM information_schema.columns "
                        "WHERE table_schema = :db AND table_name = :tbl "
                        "ORDER BY ordinal_position"
                    ),
                    {"db": database, "tbl": table_name},
                ).all()
                columns = [
                    ColumnInfo(
                        name=r[0],
                        type=r[1],
                        nullable=(r[2] == "YES"),
                        default=r[3],
                        comment=r[4] or None,
                    )
                    for r in col_rows
                ]
                tables.append(
                    TableInfo(name=table_name, columns=columns, comment=table_comment)
                )
    except Exception:
        logger.exception("failed to extract schema for database %s", database)
        raise
    return tables


def table_to_text(table: TableInfo, database: str) -> str:
    """Build a descriptive text for a table (used for embedding)."""
    parts = [f"Database: {database}. Table: {table.name}."]
    if table.comment:
        parts.append(f"Comment: {table.comment}.")
    parts.append("Columns: " + ", ".join(
        f"{c.name} ({c.type}){' nullable' if c.nullable else ''}"
        for c in table.columns
    ))
    if table.columns:
        parts.append(
            "Primary key columns: " + ", ".join(c.name for c in table.columns if c.name.lower().endswith("_id"))
        )
    return " ".join(parts)


def column_to_text(table: TableInfo, column: ColumnInfo, database: str) -> str:
    return (
        f"Database: {database}. Table: {table.name}. Column: {column.name} "
        f"({column.type}){' nullable' if column.nullable else ''}."
    )
