"""Database-management operations (create/drop/register) with safeguards.

These handlers are invoked by the chat pipeline for management intents. All
DDL is executed through validated, scoped SQL; destructive operations require
a confirmation token.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Optional, Tuple

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.logging import logger
from app.core.security import decrypt_secret, is_protected_database
from app.db.session import session_scope
from app.models.registration import Connection, DatabaseRegistration
from app.models.conversation import Conversation
from app.models.confirmation import ConfirmationToken
from app.services.connection import ConnectionService
from app.services.database.execution import MySQLExecutionService
from app.services.database.schema import (
    column_to_text,
    extract_schema,
    quote_identifier,
    table_to_text,
)
from app.services.embeddings import EmbeddingService
from app.services.retrieval.faiss_index import FaissIndexService, VectorMeta
from app.services.security.confirmation import ConfirmationService

settings = get_settings()

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


class DatabaseManager:
    def __init__(
        self,
        db,
        conn_service: ConnectionService,
        execution: MySQLExecutionService,
        embeddings: EmbeddingService,
        faiss: FaissIndexService,
    ) -> None:
        self.db = db
        self.conn_service = conn_service
        self.execution = execution
        self.embeddings = embeddings
        self.faiss = faiss

    # ------------------------------------------------------------------
    # Create database
    # ------------------------------------------------------------------
    def create_database(
        self,
        connection_id: Optional[str],
        name: str,
        conversation_id: str,
        session_id: str,
    ) -> Tuple[str, str, bool, Optional[str], Optional[int], Optional[str], Optional[str]]:
        """Returns (text, status, confirmation_required, token, ttl, conn, db)."""
        if not connection_id:
            return ("Please choose a connection first.", "ok", False, None, None, None, None)
        if not self._valid_identifier(name):
            return (
                f"'{name}' is not a valid database identifier. Use only letters, digits, "
                f"and underscores, starting with a letter or underscore (max 64 chars).",
                "error", False, None, None, connection_id, None,
            )
        if is_protected_database(name):
            return (f"The name '{name}' is reserved and cannot be used.", "error", False, None, None, connection_id, None)

        connection = self.conn_service.get_connection(connection_id)
        if not connection:
            return ("Connection not found.", "error", False, None, None, connection_id, None)
        password = self.conn_service.get_decrypted_password(connection_id)
        if password is None:
            return ("Connection credentials are missing.", "error", False, None, None, connection_id, None)

        # Check existing databases on the server.
        try:
            engine = self.execution.get_engine(
                connection_id, connection.host, connection.port,
                connection.username, password, database=None,
            )
            existing = self._list_server_databases(engine)
        except Exception as exc:
            logger.exception("failed to list server databases")
            return (f"I couldn't list databases on the server. {exc}", "error", False, None, None, connection_id, None)

        if name.lower() in (d.lower() for d in existing):
            return (f"The database '{name}' already exists.", "ok", False, None, None, connection_id, None)

        # Create the database (DDL - no confirmation needed for creation).
        try:
            with self.execution._connect(engine, database=None) as conn:
                conn.execute(text(f"CREATE DATABASE {quote_identifier(name)}"))
                conn.commit()
        except SQLAlchemyError as exc:
            logger.exception("CREATE DATABASE failed")
            return (f"Failed to create database '{name}'. {exc}", "error", False, None, None, connection_id, None)

        # Register in metadata and build index.
        db_reg = self.conn_service._ensure_database_registration(connection_id, name)
        if not self.sync_schema_and_index(connection_id, name, engine):
            self.execution.dispose_engine(connection_id, None)
            return (
                f"The database '{name}' was created, but its schema could not be indexed. "
                "Check the MySQL account's schema permissions and retry.",
                "error", False, None, None, connection_id, name,
            )
        self.execution.dispose_engine(connection_id, None)

        return (
            f"Created database '{name}' and registered it. The schema index is now ready.",
            "ok", False, None, None, connection_id, name,
        )

    # ------------------------------------------------------------------
    # Drop database (confirmation flow)
    # ------------------------------------------------------------------
    def request_drop_database(
        self,
        connection_id: Optional[str],
        name: str,
        conversation_id: str,
        session_id: str,
        confirm_service: ConfirmationService,
    ) -> Tuple[str, str, bool, Optional[str], Optional[int], Optional[str], Optional[str]]:
        if not connection_id:
            return ("Please choose a connection first.", "ok", False, None, None, None, None)
        if is_protected_database(name):
            return (f"The database '{name}' is protected and cannot be dropped.", "error", False, None, None, connection_id, None)

        connection = self.conn_service.get_connection(connection_id)
        if not connection:
            return ("Connection not found.", "error", False, None, None, connection_id, None)

        databases = self.conn_service.list_databases(connection_id)
        if not any(d["name"].lower() == name.lower() for d in databases):
            return (f"The database '{name}' is not registered on this connection.", "error", False, None, None, connection_id, None)

        token_payload = confirm_service.create(
            conversation_id=conversation_id,
            action="drop_database",
            session_id=session_id,
            connection_id=connection_id,
            database=name,
            target=name,
        )
        return (
            f"Dropping the database '{name}' is destructive and cannot be undone. "
            f"Please confirm by running the confirmation action.",
            "confirmation_required", True,
            token_payload["token"], token_payload["ttl_seconds"],
            connection_id, name,
        )

    def execute_drop_database(
        self,
        token: str,
        connection_id: str,
        name: str,
        session_id: str,
        confirm_service: ConfirmationService,
    ) -> Tuple[str, str]:
        """Perform a confirmed drop. Validates the token first."""
        if is_protected_database(name):
            return (f"The database '{name}' is protected and cannot be dropped.", "error")

        if not confirm_service.consume(
            token=token,
            session_id=session_id,
            connection_id=connection_id,
            database=name,
            target=name,
            action="drop_database",
        ):
            return ("Invalid, expired, or already-used confirmation token. Please re-request the drop.", "error")

        connection = self.conn_service.get_connection(connection_id)
        if not connection:
            return ("Connection not found.", "error")
        password = self.conn_service.get_decrypted_password(connection_id)
        if password is None:
            return ("Connection credentials are missing.", "error")

        # Double-check the database still exists before dropping (never retry blindly).
        try:
            engine = self.execution.get_engine(
                connection_id, connection.host, connection.port,
                connection.username, password, database=None,
            )
            existing = self._list_server_databases(engine)
        except Exception as exc:
            logger.exception("failed to list server databases before drop")
            return (f"I couldn't verify the database before dropping. {exc}", "error")

        if name.lower() not in (d.lower() for d in existing):
            # Already gone - idempotent, still clean up metadata.
            logger.info("database %s already absent on server; cleaning up metadata", name)
        else:
            try:
                with self.execution._connect(engine, database=None) as conn:
                    conn.execute(text(f"DROP DATABASE {quote_identifier(name)}"))
                    conn.commit()
                logger.info("dropped database %s on connection %s", name, connection_id)
            except SQLAlchemyError as exc:
                logger.exception("DROP DATABASE failed")
                return (f"Failed to drop database '{name}'. {exc}", "error")

        # Clean up metadata, cached engine, schema documents, FAISS index.
        self._drop_metadata_and_index(connection_id, name)
        self.execution.dispose_engine(connection_id, None)
        self.execution.dispose_engine(connection_id, name)

        return (f"The database '{name}' has been dropped and all its cached data removed.", "ok")

    # ------------------------------------------------------------------
    # Schema sync
    # ------------------------------------------------------------------
    def ensure_schema_index(self, connection_id: str, database: str) -> Optional[int]:
        """Ensure the selected database has a FAISS index and return its table count."""
        connection = self.conn_service.get_connection(connection_id)
        if not connection:
            logger.warning("cannot index schema for unknown connection %s", connection_id)
            return None

        password = self.conn_service.get_decrypted_password(connection_id)
        if password is None:
            logger.warning("cannot index schema: credentials are missing for %s", connection_id)
            return None

        try:
            engine = self.execution.get_engine(
                connection_id,
                connection.host,
                connection.port,
                connection.username,
                password,
                database,
            )
            registration = (
                self.db.query(DatabaseRegistration)
                .filter(DatabaseRegistration.connection_id == connection_id)
                .filter(DatabaseRegistration.name == database)
                .first()
            )
            try:
                status = self.faiss.status(connection_id, database)
                index_ready = status["index_ready"]
                if registration and registration.table_count > 0:
                    index_ready = index_ready and status["vector_count"] > 0
                    index_ready = index_ready and self.faiss.uses_embedding_model(
                        connection_id,
                        database,
                        self.embeddings.identity,
                    )
            except Exception:
                logger.warning(
                    "schema index status failed for %s:%s; rebuilding",
                    connection_id,
                    database,
                    exc_info=True,
                )
                index_ready = False

            if not registration or not registration.index_ready or not index_ready:
                if not self.sync_schema_and_index(connection_id, database, engine):
                    return None
                registration = (
                    self.db.query(DatabaseRegistration)
                    .filter(DatabaseRegistration.connection_id == connection_id)
                    .filter(DatabaseRegistration.name == database)
                    .first()
                )

            if not registration or not registration.index_ready:
                logger.error("schema index did not become ready for %s:%s", connection_id, database)
                return None
            return registration.table_count
        except Exception:
            logger.exception("failed to ensure schema index for %s:%s", connection_id, database)
            return None

    def sync_schema_and_index(self, connection_id: str, database: str, engine: Engine) -> bool:
        """Extract schema, embed, build/replace FAISS index; update metadata."""
        try:
            tables = extract_schema(engine, database)
            documents = []
            metas = []
            for table in tables:
                table_text = table_to_text(table, database)
                documents.append(table_text)
                metas.append(VectorMeta(
                    connection_id=connection_id, database=database, table=table.name,
                    column=None, kind="table", text=table_text,
                    embedding_model=self.embeddings.identity,
                ))
                for column in table.columns:
                    column_text = column_to_text(table, column, database)
                    documents.append(column_text)
                    metas.append(VectorMeta(
                        connection_id=connection_id, database=database, table=table.name,
                        column=column.name, kind="column", text=column_text,
                        embedding_model=self.embeddings.identity,
                    ))

            vectors = self.embeddings.encode(documents) if documents else []
            if len(vectors) != len(metas):
                raise RuntimeError("embedding count does not match schema document count")
            self.faiss.rebuild(connection_id, database, vectors, metas)

            db_reg = (
                self.db.query(DatabaseRegistration)
                .filter(DatabaseRegistration.connection_id == connection_id)
                .filter(DatabaseRegistration.name == database)
                .first()
            )
            if not db_reg:
                db_reg = DatabaseRegistration(
                    id=str(uuid.uuid4()),
                    connection_id=connection_id,
                    name=database,
                )
                self.db.add(db_reg)
            db_reg.index_ready = True
            db_reg.table_count = len(tables)
            db_reg.synced_at = datetime.now(timezone.utc)
            connection = self.db.query(Connection).filter(Connection.id == connection_id).first()
            if connection:
                connection.index_ready = True
                connection.schema_synced_at = datetime.now(timezone.utc)
            self.db.commit()
            logger.info("synced schema and index for %s:%s (%d tables)", connection_id, database, len(tables))
            return True
        except Exception:
            self.db.rollback()
            logger.exception("schema indexing failed for %s:%s", connection_id, database)
            self._mark_not_ready(connection_id, database)
            return False

    def _mark_not_ready(self, connection_id: str, database: str) -> None:
        db_reg = (
            self.db.query(DatabaseRegistration)
            .filter(DatabaseRegistration.connection_id == connection_id)
            .filter(DatabaseRegistration.name == database)
            .first()
        )
        if db_reg:
            db_reg.index_ready = False
            self.db.commit()

    def _drop_metadata_and_index(self, connection_id: str, database: str) -> None:
        self.db.query(DatabaseRegistration).filter(
            DatabaseRegistration.connection_id == connection_id,
            DatabaseRegistration.name == database,
        ).delete(synchronize_session=False)
        self.db.commit()
        self.faiss.delete_scope(connection_id, database)
        logger.info("removed metadata and FAISS index for %s:%s", connection_id, database)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _valid_identifier(name: str) -> bool:
        return bool(_IDENTIFIER_RE.match(name or ""))

    @staticmethod
    def _list_server_databases(engine: Engine):
        with engine.connect() as conn:
            rows = conn.execute(text("SHOW DATABASES")).all()
        return [r[0] for r in rows]
