"""MySQL execution service for target databases.

Engines are created per connection and cached. Execution enforces:

- read-only mode for ordinary data queries
- statement timeouts
- result row limits
- active-database scoping (the SQL is run against the selected database only)
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, Result, URL
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.logging import logger

settings = get_settings()


class MySQLExecutionService:
    def __init__(self) -> None:
        self._engines: Dict[str, Engine] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Engine management
    # ------------------------------------------------------------------
    def _engine_key(self, connection_id: str, database: Optional[str] = None) -> str:
        return f"{connection_id}::{database or ''}"

    def get_engine(
        self,
        connection_id: str,
        host: str,
        port: int,
        username: str,
        password: str,
        database: Optional[str] = None,
    ) -> Engine:
        key = self._engine_key(connection_id, database)
        with self._lock:
            if key not in self._engines:
                url = URL.create(
                    drivername="mysql+pymysql",
                    username=username,
                    password=password,
                    host=host,
                    port=port,
                    database=database,
                    query={"charset": "utf8mb4"},
                )
                engine = create_engine(
                    url,
                    pool_pre_ping=True,
                    pool_recycle=1800,
                    connect_args={"connect_timeout": 10},
                )
                self._engines[key] = engine
                logger.info("created MySQL engine for %s", key)
            return self._engines[key]

    def dispose_engine(self, connection_id: str, database: Optional[str] = None) -> None:
        key = self._engine_key(connection_id, database)
        with self._lock:
            engine = self._engines.pop(key, None)
            if engine is not None:
                try:
                    engine.dispose()
                except Exception:
                    logger.exception("failed to dispose engine %s", key)
                logger.info("disposed MySQL engine for %s", key)

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------
    @contextmanager
    def _connect(self, engine: Engine, database: Optional[str] = None):
        # Use the database already in the engine URL; optionally set the active schema.
        conn = engine.connect()
        try:
            if database:
                conn.execute(text(f"USE {self._quote_ident(database)}"))
            yield conn
        finally:
            conn.close()

    @staticmethod
    def _quote_ident(name: str) -> str:
        return "`" + name.replace("`", "``") + "`"

    def execute_read(
        self,
        engine: Engine,
        sql: str,
        database: str,
        limit: int = None,
        timeout_seconds: int = None,
    ) -> Dict[str, Any]:
        """Execute a read-only SELECT and return rows + column names.

        Never used for DDL/DML. ``sql`` must already be validated.
        """
        limit = limit or settings.DEFAULT_QUERY_LIMIT
        timeout_seconds = timeout_seconds or settings.QUERY_TIMEOUT_SECONDS
        # Enforce a LIMIT if the statement has none, to bound result size.
        safe_sql = self._ensure_limit(sql, limit)
        try:
            with self._connect(engine, database) as conn:
                conn.connection.cursor().execute(f"SET SESSION MAX_EXECUTION_TIME={int(timeout_seconds * 1000)}")
                result: Result = conn.execute(text(safe_sql))
                rows = [dict(row) for row in result.mappings().all()]
                columns = list(result.keys()) if result.keys() else []
                return {"columns": columns, "rows": rows, "row_count": len(rows)}
        except SQLAlchemyError as exc:
            logger.exception("MySQL read execution failed")
            raise RuntimeError(f"Query execution failed: {exc}") from exc

    def execute_write(
        self,
        engine: Engine,
        sql: str,
        database: str,
        timeout_seconds: int = None,
    ) -> Dict[str, Any]:
        """Execute a DML/DDL statement. Returns affected row count."""
        timeout_seconds = timeout_seconds or settings.QUERY_TIMEOUT_SECONDS
        try:
            with self._connect(engine, database) as conn:
                conn.connection.cursor().execute(f"SET SESSION MAX_EXECUTION_TIME={int(timeout_seconds * 1000)}")
                result: Result = conn.execute(text(sql))
                conn.commit()
                return {"affected_rows": result.rowcount}
        except SQLAlchemyError as exc:
            logger.exception("MySQL write execution failed")
            raise RuntimeError(f"Statement execution failed: {exc}") from exc

    @staticmethod
    def _ensure_limit(sql: str, limit: int) -> str:
        stripped = sql.strip().rstrip(";")
        upper = stripped.upper()
        if "LIMIT" in upper:
            return stripped
        return f"{stripped} LIMIT {limit}"
