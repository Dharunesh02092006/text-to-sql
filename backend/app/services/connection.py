"""Connection management: register, test, list, credentials encryption."""

from __future__ import annotations

import uuid
from typing import List, Optional

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import logger
from app.core.security import (
    EncryptionError,
    decrypt_secret,
    encrypt_secret,
    is_protected_database,
)
from app.db.session import session_scope
from app.models.registration import Connection, DatabaseRegistration
from app.services.database.execution import MySQLExecutionService

settings = get_settings()
_execution_service = MySQLExecutionService()
_MYSQL_SYSTEM_DATABASES = frozenset(
    {"information_schema", "mysql", "performance_schema", "sys"}
)


class DatabaseDiscoveryError(Exception):
    """Raised when databases cannot be discovered for a saved connection."""


class ConnectionService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------
    def register(
        self,
        name: str,
        host: str,
        port: int,
        username: str,
        password: str,
        default_database: Optional[str] = None,
        test_first: bool = True,
    ) -> dict:
        """Test (optionally) then persist a connection with encrypted credentials."""
        connection_id = str(uuid.uuid4())

        test_ok = False
        if test_first:
            test_ok = self._test_raw(host, port, username, password, default_database)
            if not test_ok:
                return {"ok": False, "error": "connection test failed; connection not saved"}

        encrypted = encrypt_secret(password)
        connection = Connection(
            id=connection_id,
            name=name,
            host=host,
            port=port,
            username=username,
            encrypted_password=encrypted,
            default_database=default_database,
            is_active=True,
        )
        self.db.add(connection)
        self.db.commit()
        self.db.refresh(connection)
        logger.info("registered connection %s (%s)", connection_id, name)

        # Optionally register the default database and kick off schema sync.
        db_reg = None
        if default_database:
            db_reg = self._ensure_database_registration(connection_id, default_database)

        return {
            "ok": True,
            "connection_id": connection_id,
            "test_ok": test_ok,
            "database": db_reg,
        }

    def _test_raw(
        self, host: str, port: int, username: str, password: str, database: Optional[str]
    ) -> bool:
        try:
            engine = _execution_service.get_engine(
                "__test__", host, port, username, password, database
            )
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            _execution_service.dispose_engine("__test__", database)
            return True
        except Exception:
            logger.warning("connection test failed for %s:%s", host, port)
            _execution_service.dispose_engine("__test__", database)
            return False

    # ------------------------------------------------------------------
    # Listing / get (secrets never returned)
    # ------------------------------------------------------------------
    def list_connections(self) -> List[dict]:
        rows = self.db.query(Connection).order_by(Connection.created_at.desc()).all()
        return [
            {
                "id": c.id,
                "name": c.name,
                "host": c.host,
                "port": c.port,
                "username": c.username,
                "default_database": c.default_database,
                "is_active": c.is_active,
                "index_ready": c.index_ready,
                "schema_synced_at": c.schema_synced_at.isoformat() if c.schema_synced_at else None,
            }
            for c in rows
        ]

    def get_connection(self, connection_id: str) -> Optional[Connection]:
        return self.db.query(Connection).filter(Connection.id == connection_id).first()

    def get_decrypted_password(self, connection_id: str) -> Optional[str]:
        connection = self.get_connection(connection_id)
        if not connection or not connection.encrypted_password:
            return None
        return decrypt_secret(connection.encrypted_password)

    def test_connection(self, connection_id: str) -> bool:
        connection = self.get_connection(connection_id)
        if not connection:
            return False
        password = self.get_decrypted_password(connection_id)
        if password is None:
            return False
        return self._test_raw(
            connection.host, connection.port, connection.username, password, connection.default_database
        )

    # ------------------------------------------------------------------
    # Database registration under a connection
    # ------------------------------------------------------------------
    def _ensure_database_registration(self, connection_id: str, database: str) -> dict:
        existing = (
            self.db.query(DatabaseRegistration)
            .filter(DatabaseRegistration.connection_id == connection_id)
            .filter(DatabaseRegistration.name == database)
            .first()
        )
        if existing:
            return {
                "id": existing.id,
                "connection_id": connection_id,
                "name": existing.name,
                "index_ready": existing.index_ready,
                "table_count": existing.table_count,
            }
        db_reg = DatabaseRegistration(
            id=str(uuid.uuid4()),
            connection_id=connection_id,
            name=database,
            index_ready=False,
            table_count=0,
        )
        self.db.add(db_reg)
        self.db.commit()
        self.db.refresh(db_reg)
        return {
            "id": db_reg.id,
            "connection_id": connection_id,
            "name": db_reg.name,
            "index_ready": db_reg.index_ready,
            "table_count": db_reg.table_count,
        }

    def list_databases(self, connection_id: str) -> List[dict]:
        connection = self.get_connection(connection_id)
        if not connection:
            raise DatabaseDiscoveryError("Connection not found.")

        try:
            password = self.get_decrypted_password(connection_id)
            if password is None:
                raise DatabaseDiscoveryError("Connection credentials are missing.")
            engine = _execution_service.get_engine(
                connection_id,
                connection.host,
                connection.port,
                connection.username,
                password,
            )
            with engine.connect() as mysql_connection:
                names = mysql_connection.execute(text("SHOW DATABASES")).scalars().all()
        except DatabaseDiscoveryError:
            raise
        except (SQLAlchemyError, EncryptionError) as exc:
            logger.exception("failed to discover databases for connection %s", connection_id)
            raise DatabaseDiscoveryError(
                "Could not retrieve databases from the MySQL server."
            ) from exc

        visible_names = sorted(
            {name for name in names if name.casefold() not in _MYSQL_SYSTEM_DATABASES},
            key=str.casefold,
        )
        for name in visible_names:
            self._ensure_database_registration(connection_id, name)

        rows = (
            self.db.query(DatabaseRegistration)
            .filter(DatabaseRegistration.connection_id == connection_id)
            .filter(DatabaseRegistration.name.in_(visible_names))
            .order_by(DatabaseRegistration.name)
            .all()
        )
        return [
            {
                "id": r.id,
                "connection_id": r.connection_id,
                "name": r.name,
                "index_ready": r.index_ready,
                "table_count": r.table_count,
                "synced_at": r.synced_at.isoformat() if r.synced_at else None,
            }
            for r in rows
        ]

    def get_protected_databases(self) -> List[str]:
        from app.core.security import get_protected_databases

        return get_protected_databases()

    def is_protected(self, database: str) -> bool:
        return is_protected_database(database)
