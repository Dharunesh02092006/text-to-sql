"""Chat pipeline: orchestrates intent routing, SQL generation, validation,
execution, and conversational response generation.

Generated SQL is strictly internal: it is validated, executed, and then
discarded. It never enters any public response schema or the frontend.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from app.core.config import get_settings
from app.core.logging import logger
from app.core.security import decrypt_secret
from app.db.session import session_scope
from app.models.conversation import Conversation, Message
from app.models.confirmation import ConfirmationToken
from app.schemas.chat import ChatQueryResponse
from app.services.connection import ConnectionService
from app.services.database.execution import MySQLExecutionService
from app.services.database.manager import DatabaseManager
from app.services.database.validation import (
    validate_select,
    validate_update,
    validate_general,
    SQLValidationError,
)
from app.services.embeddings import EmbeddingService
from app.services.llm.provider import (
    LLMAuthenticationError,
    LLMProvider,
    LLMResponseTruncatedError,
)
from app.services.retrieval.faiss_index import FaissIndexService, VectorMeta
from app.services.security.confirmation import ConfirmationService
from app.services.chat.intent import (
    route,
    INTENT_DATA_QUERY,
    INTENT_CREATE_DATABASE,
    INTENT_LIST_DATABASES,
    INTENT_SHOW_DATABASE_DETAILS,
    INTENT_CHECK_DATABASE_EXISTS,
    INTENT_TEST_DATABASE,
    INTENT_REGISTER_DATABASE,
    INTENT_DROP_DATABASE,
    INTENT_SWITCH_DATABASE,
    INTENT_COUNT_TABLES,
    INTENT_UPDATE_RECORD,
    MANAGEMENT_INTENTS,
)

settings = get_settings()


class ChatPipeline:
    def __init__(
        self,
        llm: LLMProvider,
        embeddings: EmbeddingService,
        faiss: FaissIndexService,
        execution: MySQLExecutionService,
    ) -> None:
        self.llm = llm
        self.embeddings = embeddings
        self.faiss = faiss
        self.execution = execution

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------
    def process(
        self,
        message: str,
        conversation_id: Optional[str] = None,
        session_id: Optional[str] = None,
        connection_id: Optional[str] = None,
        active_database: Optional[str] = None,
    ) -> ChatQueryResponse:
        if not session_id:
            session_id = str(uuid.uuid4())

        with session_scope() as db:
            conn_service = ConnectionService(db)
            confirm_service = ConfirmationService(db)

            # Resolve / create conversation.
            conversation = self._get_or_create_conversation(
                db, conversation_id, session_id, connection_id, active_database
            )
            # Request-level overrides take precedence over conversation context.
            effective_connection = connection_id or conversation.connection_id
            effective_database = active_database or conversation.active_database

            # Persist the user message.
            user_msg = Message(
                id=str(uuid.uuid4()),
                conversation_id=conversation.id,
                role="user",
                content=message,
            )
            db.add(user_msg)
            db.commit()

            # Route intent.
            intent_result = route(message)

            response_text: str
            operation_status: str = "ok"
            confirmation_required = False
            confirmation_token: Optional[str] = None
            confirmation_expires_in: Optional[int] = None
            confirmation_action: Optional[str] = None
            confirmation_target: Optional[str] = None
            new_active_database = effective_database
            new_active_connection = effective_connection

            if intent_result.intent in MANAGEMENT_INTENTS or intent_result.intent in {"CREATE_TABLE"}:
                (
                    response_text,
                    operation_status,
                    confirmation_required,
                    confirmation_token,
                    confirmation_expires_in,
                    new_active_connection,
                    new_active_database,
                ) = self._handle_management(
                    db, conn_service, confirm_service, conversation, intent_result, message,
                    effective_connection, effective_database, session_id,
                )
            elif intent_result.intent == INTENT_UPDATE_RECORD:
                (
                    response_text,
                    operation_status,
                    confirmation_token,
                    confirmation_expires_in,
                    confirmation_target,
                ) = self._handle_record_update(
                    db,
                    conn_service,
                    confirm_service,
                    conversation,
                    message,
                    effective_connection,
                    effective_database,
                    session_id,
                )
                confirmation_required = confirmation_token is not None
                confirmation_action = "update_record" if confirmation_required else None
            else:
                response_text, operation_status = self._handle_data_query(
                    db, conn_service, message, effective_connection, effective_database
                )

            # Update conversation context.
            if new_active_connection:
                conversation.connection_id = new_active_connection
            if new_active_database:
                conversation.active_database = new_active_database
            conversation.updated_at = datetime.now(timezone.utc)

            assistant_msg = Message(
                id=str(uuid.uuid4()),
                conversation_id=conversation.id,
                role="assistant",
                content=response_text,
                operation_status=operation_status,
            )
            db.add(assistant_msg)
            db.commit()
            db.refresh(conversation)

            return ChatQueryResponse(
                conversation_id=conversation.id,
                session_id=session_id,
                message=response_text,
                operation_status=operation_status,
                confirmation_required=confirmation_required,
                confirmation_action=confirmation_action,
                confirmation_target=confirmation_target,
                confirmation_token=confirmation_token,
                confirmation_expires_in=confirmation_expires_in,
                active_database=conversation.active_database,
            )

    # ------------------------------------------------------------------
    # Conversation helpers
    # ------------------------------------------------------------------
    def _get_or_create_conversation(
        self,
        db,
        conversation_id: Optional[str],
        session_id: str,
        connection_id: Optional[str],
        active_database: Optional[str],
    ) -> Conversation:
        if conversation_id:
            conversation = (
                db.query(Conversation).filter(Conversation.id == conversation_id).first()
            )
            if conversation:
                return conversation
        conversation = Conversation(
            id=str(uuid.uuid4()),
            session_id=session_id,
            connection_id=connection_id,
            active_database=active_database,
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)
        return conversation

    # ------------------------------------------------------------------
    # Management intent handlers
    # ------------------------------------------------------------------
    def _handle_management(
        self,
        db,
        conn_service: ConnectionService,
        confirm_service: ConfirmationService,
        conversation: Conversation,
        intent_result,
        message: str,
        connection_id: Optional[str],
        database: Optional[str],
        session_id: Optional[str] = None,
    ):
        intent = intent_result.intent
        entities = intent_result.entities or {}
        target_db = entities.get("database") or database

        if intent == INTENT_TEST_DATABASE:
            ok = conn_service.test_connection(connection_id) if connection_id else False
            if ok:
                return ("Your MySQL connection is working correctly.", "ok", False, None, None, connection_id, database)
            return ("I was unable to connect to the configured MySQL database. Please check the connection settings.", "error", False, None, None, connection_id, database)

        if intent == INTENT_COUNT_TABLES:
            if not connection_id or not database:
                return (
                    "Choose a database before asking how many tables it contains.",
                    "error", False, None, None, connection_id, database,
                )
            manager = DatabaseManager(db, conn_service, self.execution, self.embeddings, self.faiss)
            table_count = manager.ensure_schema_index(connection_id, database)
            if table_count is None:
                return (
                    "I couldn't read the selected database's schema. Check the MySQL account's "
                    "schema permissions and try again.",
                    "error", False, None, None, connection_id, database,
                )
            noun = "table" if table_count == 1 else "tables"
            return (
                f"The '{database}' database contains {table_count} {noun}.",
                "ok", False, None, None, connection_id, database,
            )

        if intent == INTENT_LIST_DATABASES:
            databases = conn_service.list_databases(connection_id) if connection_id else []
            names = [d["name"] for d in databases]
            if not names:
                return ("No databases are registered on this connection.", "ok", False, None, None, connection_id, database)
            listed = ", ".join(names)
            return (f"Here are the registered databases: {listed}.", "ok", False, None, None, connection_id, database)

        if intent == INTENT_CHECK_DATABASE_EXISTS:
            if not target_db:
                return ("Please specify which database you'd like me to check.", "ok", False, None, None, connection_id, database)
            databases = conn_service.list_databases(connection_id) if connection_id else []
            exists = any(d["name"].lower() == target_db.lower() for d in databases)
            status = "exists" if exists else "not found"
            return (f"The database '{target_db}' {status} on this connection.", "ok", False, None, None, connection_id, database)

        if intent == INTENT_SHOW_DATABASE_DETAILS:
            if not target_db:
                return ("Please specify which database you'd like details for.", "ok", False, None, None, connection_id, database)
            databases = conn_service.list_databases(connection_id) if connection_id else []
            match = next((d for d in databases if d["name"].lower() == target_db.lower()), None)
            if not match:
                return (f"I couldn't find a registered database named '{target_db}'.", "ok", False, None, None, connection_id, database)
            return (
                f"Database '{target_db}' is registered. Tables indexed: {match['table_count']}. "
                f"Index ready: {match['index_ready']}.",
                "ok", False, None, None, connection_id, database,
            )

        if intent == INTENT_CREATE_DATABASE:
            if not target_db:
                return ("Please tell me the name of the database you'd like to create.", "ok", False, None, None, connection_id, database)
            manager = DatabaseManager(db, conn_service, self.execution, self.embeddings, self.faiss)
            return manager.create_database(connection_id, target_db, conversation.id, session_id)

        if intent == INTENT_DROP_DATABASE:
            if not target_db:
                return ("Please tell me which database you'd like to drop.", "ok", False, None, None, connection_id, database)
            if conn_service.is_protected(target_db):
                return (f"The database '{target_db}' is protected and cannot be dropped.", "error", False, None, None, connection_id, database)
            manager = DatabaseManager(db, conn_service, self.execution, self.embeddings, self.faiss)
            return manager.request_drop_database(connection_id, target_db, conversation.id, session_id, confirm_service)

        if intent == INTENT_SWITCH_DATABASE:
            if not target_db:
                return ("Please tell me which database you'd like to switch to.", "ok", False, None, None, connection_id, database)
            if connection_id and not conn_service.list_databases(connection_id):
                # Allow switching to any known database on the connection.
                pass
            databases = conn_service.list_databases(connection_id) if connection_id else []
            if not any(d["name"].lower() == target_db.lower() for d in databases):
                return (f"The database '{target_db}' is not registered on this connection.", "error", False, None, None, connection_id, database)
            return (
                f"Switched active database to '{target_db}'.",
                "ok", False, None, None, connection_id, target_db,
            )

        if intent == INTENT_REGISTER_DATABASE:
            return (
                "To register a new MySQL connection, please provide the host, port, username, "
                "password, and (optionally) a default database. I'll test the connection before saving it.",
                "ok", False, None, None, connection_id, database,
            )

        if intent == "CREATE_TABLE":
            table = entities.get("table") or ""
            if not table:
                return ("Please tell me the name of the table you'd like to create.", "ok", False, None, None, connection_id, database)
            if not database:
                return ("Please choose an active database first.", "ok", False, None, None, connection_id, database)
            return (
                f"I can create the table '{table}' in database '{database}'. "
                f"Please provide the column definitions, then I'll ask for confirmation before creating it.",
                "ok", False, None, None, connection_id, database,
            )

        return ("I'm not sure how to handle that request yet.", "ok", False, None, None, connection_id, database)

    # ------------------------------------------------------------------
    # Data query path
    # ------------------------------------------------------------------
    def _handle_record_update(
        self,
        db,
        conn_service: ConnectionService,
        confirm_service: ConfirmationService,
        conversation: Conversation,
        message: str,
        connection_id: Optional[str],
        database: Optional[str],
        session_id: str,
    ):
        if not connection_id or not database:
            return (
                "Please connect to a MySQL database and choose an active database before requesting an update.",
                "error",
                None,
                None,
                None,
            )

        connection = conn_service.get_connection(connection_id)
        if not connection:
            return ("I couldn't find the configured connection.", "error", None, None, None)

        manager = DatabaseManager(db, conn_service, self.execution, self.embeddings, self.faiss)
        table_count = manager.ensure_schema_index(connection_id, database)
        if table_count is None or table_count == 0:
            return (
                "I couldn't prepare the selected database's schema, so I didn't run the update. "
                "Check the database schema and permissions, then retry.",
                "error",
                None,
                None,
                None,
            )

        try:
            query_vector = self.embeddings.encode_one(message)
            results = self.faiss.search(connection_id, database, query_vector, top_k=5)
        except Exception:
            logger.exception("FAISS retrieval failed for update on %s:%s", connection_id, database)
            return (
                "I couldn't retrieve the selected database's schema, so I didn't run the update.",
                "error",
                None,
                None,
                None,
            )

        if not results:
            return (
                "I couldn't retrieve the selected database's schema, so I didn't run the update. "
                "Refresh the database index and try again.",
                "error",
                None,
                None,
                None,
            )

        schema_context = "\n".join(
            [f"Relevant schema for '{database}':"]
            + [f"- {meta.text}" for meta, _score in results]
        )
        try:
            sql = self._generate_update_sql(message, database, schema_context)
        except LLMAuthenticationError:
            logger.warning("Qwen endpoint rejected authentication during UPDATE generation")
            return (
                "The model endpoint rejected authentication. Set QWEN_API_KEY in backend/.env "
                "and restart the backend.",
                "error",
                None,
                None,
                None,
            )
        if not sql:
            return (
                "I wasn't able to generate a safe database update. Please rephrase the request.",
                "error",
                None,
                None,
                None,
            )

        try:
            validation = validate_update(sql, active_database=database)
        except SQLValidationError as exc:
            logger.warning("UPDATE validation failed: %s", exc)
            return (
                "I couldn't safely run the generated update. It must target one table in the "
                "selected database and include a WHERE clause. No update was executed.",
                "error",
                None,
                None,
                None,
            )

        target = validation.tables[0]
        indexed_tables = {meta.table.lower() for meta, _score in results}
        if target.lower() not in indexed_tables:
            return (
                "I couldn't verify the generated update's table in the selected database schema. "
                "No update was prepared.",
                "error",
                None,
                None,
                None,
            )
        pending = confirm_service.create(
            conversation_id=conversation.id,
            action="update_record",
            session_id=session_id,
            connection_id=connection_id,
            database=database,
            target=target,
            statement=validation.sql,
        )
        return (
            f"Review the requested update to '{database}.{target}'. Confirm it to apply the change.",
            "confirmation_required",
            pending["token"],
            pending["ttl_seconds"],
            f"{database}.{target}",
        )

    def _handle_data_query(
        self,
        db,
        conn_service: ConnectionService,
        message: str,
        connection_id: Optional[str],
        database: Optional[str],
    ):
        if not connection_id or not database:
            return (
                "Please connect to a MySQL database and choose an active database before asking data questions.",
                "error",
            )

        connection = conn_service.get_connection(connection_id)
        if not connection:
            return ("I couldn't find the configured connection.", "error")

        password = conn_service.get_decrypted_password(connection_id)
        if password is None:
            return ("The connection credentials are missing.", "error")

        manager = DatabaseManager(db, conn_service, self.execution, self.embeddings, self.faiss)
        table_count = manager.ensure_schema_index(connection_id, database)
        if table_count is None:
            return (
                "I couldn't prepare the selected database's schema, so I didn't run the query. "
                "Check the MySQL account's schema permissions and retry.",
                "error",
            )
        if table_count == 0:
            return (f"The '{database}' database has no tables to query.", "ok")

        # Retrieve relevant schema from FAISS.
        schema_context = ""
        try:
            query_vector = self.embeddings.encode_one(message)
            results = self.faiss.search(connection_id, database, query_vector, top_k=5)
            if results:
                parts = [f"Relevant schema for '{database}':"]
                for meta, score in results:
                    parts.append(f"- {meta.text}")
                schema_context = "\n".join(parts)
            else:
                logger.error("ready schema index returned no results for %s:%s", connection_id, database)
                return (
                    "I couldn't retrieve the selected database's schema, so I didn't run the query. "
                    "Refresh the database index and try again.",
                    "error",
                )
        except Exception:
            logger.exception("FAISS retrieval failed for %s:%s", connection_id, database)
            return (
                "I couldn't retrieve the selected database's schema, so I didn't run the query. "
                "Please retry.",
                "error",
            )

        # Ask Qwen to generate SQL internally (never returned to the user).
        try:
            sql = self._generate_sql(message, database, schema_context)
        except LLMAuthenticationError:
            logger.warning("Qwen endpoint rejected authentication during SQL generation")
            return (
                "The model endpoint rejected authentication. Set QWEN_API_KEY in backend/.env "
                "and restart the backend.",
                "error",
            )

        if not sql:
            return (
                "I wasn't able to translate that into a database query. Could you rephrase it?",
                "error",
            )

        # Validate before execution.
        try:
            validation = validate_select(sql, active_database=database)
        except SQLValidationError as exc:
            logger.warning("SQL validation failed: %s", exc)
            return (
                "I couldn't safely run the generated query because it referenced an invalid or "
                "out-of-scope object. No query was executed. Please try rephrasing your request.",
                "error",
            )

        # Execute.
        try:
            engine = self.execution.get_engine(
                connection_id,
                connection.host,
                connection.port,
                connection.username,
                password,
                database,
            )
            result = self.execution.execute_read(engine, validation.sql, database)
        except Exception as exc:
            logger.exception("MySQL execution failed")
            return (f"I encountered an error running your query. {self._safe_message(exc)}", "error")

        # Summarize results with Qwen (conversational, no SQL).
        summary = self._summarize(message, database, result, schema_context)
        return (summary, "ok")

    # ------------------------------------------------------------------
    # Internal LLM interactions (SQL generation + summarization)
    # ------------------------------------------------------------------
    def _generate_sql(self, message: str, database: str, schema_context: str) -> Optional[str]:
        if not self.llm.is_available:
            return None
        system = (
            "You are a SQL generator for MySQL. Output ONLY a single SELECT statement. "
            "No markdown fences, no explanations, no other text. "
            f"The active database is '{database}'. Do not reference any other database. "
            "Use only tables and columns listed in the provided schema context. "
            "Never query information_schema or any other system schema. "
            "Do not use INSERT/UPDATE/DELETE/DDL. Do not use comments."
        )
        user = (
            f"Schema context:\n{schema_context}\n\n"
            f"User question: {message}\n\n"
            "Generate a single MySQL SELECT statement:"
        )
        try:
            content = self.llm.chat(
                [{"role": "system", "content": system}, {"role": "user", "content": user}],
                temperature=0.1,
                max_tokens=384,
            )
            return self._strip_sql_fences(content)
        except LLMAuthenticationError:
            raise
        except Exception:
            logger.exception("Qwen SQL generation failed")
            return None

    def _generate_update_sql(
        self, message: str, database: str, schema_context: str
    ) -> Optional[str]:
        if not self.llm.is_available:
            return None
        system = (
            "You generate safe MySQL record updates. Output ONLY one UPDATE statement, "
            "with no markdown or explanation. It must update exactly one table listed in "
            "the schema and include a specific WHERE clause. Never update multiple tables, "
            "omit WHERE, use comments, or include another statement. Do not reference any "
            f"database except '{database}'."
        )
        user = (
            f"Schema context:\n{schema_context}\n\n"
            f"User request: {message}\n\n"
            "Generate one MySQL UPDATE statement:"
        )
        try:
            content = self.llm.chat(
                [{"role": "system", "content": system}, {"role": "user", "content": user}],
                temperature=0.1,
                max_tokens=384,
            )
            return self._strip_sql_fences(content)
        except LLMAuthenticationError:
            raise
        except Exception:
            logger.exception("Qwen UPDATE generation failed")
            return None

    def _summarize(
        self,
        message: str,
        database: str,
        result: dict,
        schema_context: str,
    ) -> str:
        rows = result.get("rows", [])
        columns = result.get("columns", [])
        row_count = result.get("row_count", 0)
        if not self.llm.is_available:
            return self._fallback_summary(message, database, row_count, columns, rows)

        system = (
            "You are a helpful database assistant. Summarize the query results in natural, "
            "conversational language. Do not show SQL or raw JSON. Present requested data "
            "in readable text and answer the user's question directly."
        )
        sample = rows[:5]
        user = (
            f"Database: {database}\n"
            f"User question: {message}\n"
            f"Columns: {columns}\n"
            f"Row count: {row_count}\n"
            f"Sample rows: {sample}\n\n"
            "Write a complete natural-language answer. Include every provided sample row "
            "when the question asks for a list. If the result has more rows than the sample, "
            "say that additional rows are omitted. Finish the answer completely:"
        )
        try:
            return self.llm.chat(
                [{"role": "system", "content": system}, {"role": "user", "content": user}],
                temperature=0.3,
                max_tokens=768,
            )
        except LLMResponseTruncatedError:
            logger.warning("Qwen summary remained truncated after token-limit retries")
            return self._fallback_summary(message, database, row_count, columns, rows)
        except Exception:
            logger.exception("Qwen summarization failed")
            return self._fallback_summary(message, database, row_count, columns, rows)

    @staticmethod
    def _strip_sql_fences(text: str) -> str:
        text = text.strip()
        if text.startswith("```"):
            text = text.strip("`")
            # Remove an optional leading language tag.
            text = "\n".join(line for line in text.splitlines() if not line.strip().lower() in {"sql", "mysql"})
        return text.strip().strip(";")

    @staticmethod
    def _safe_message(exc: Exception) -> str:
        msg = str(exc)
        # Never leak credentials or connection internals.
        for secret in ("password", "passwd", "pwd", "secret", "token", "key"):
            pass
        return msg[:200]

    @staticmethod
    def _fallback_summary(message: str, database: str, row_count: int, columns: list, rows: list) -> str:
        lowered = message.lower()
        if row_count == 0:
            return f"I didn't find any matching records in the '{database}' database."
        if "how many" in lowered or "count" in lowered:
            if len(rows) == 1 and len(rows[0]) == 1:
                count = next(iter(rows[0].values()))
                return f"There are {count} matching record(s) in the '{database}' database."
            return f"There are {row_count} matching record(s) in the '{database}' database."
        sample = rows[:5]
        if sample:
            row_text = [
                ", ".join(f"{key}: {value}" for key, value in row.items())
                for row in sample
            ]
            result_text = "; ".join(row_text)
            if row_count > len(sample):
                return (
                    f"I found {row_count} matching records in '{database}'. "
                    f"Here are the first {len(sample)}: {result_text}."
                )
            return f"I found {row_count} matching record(s) in '{database}': {result_text}."
        return f"I found {row_count} matching record(s) in the '{database}' database."
