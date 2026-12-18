"""Primary chat endpoint and confirmation endpoint."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import get_settings
from app.core.logging import logger
from app.core.security import hash_token
from app.db.session import session_scope
from app.models.confirmation import ConfirmationToken
from app.models.conversation import Conversation
from app.schemas.chat import (
    ChatQueryRequest, ChatQueryResponse, ChatConfirmRequest, ChatConfirmResponse,
)
from app.services.connection import ConnectionService
from app.services.database.execution import MySQLExecutionService
from app.services.database.manager import DatabaseManager
from app.services.database.validation import SQLValidationError, validate_update
from app.services.embeddings import EmbeddingService
from app.services.llm.kaggle_qwen import KaggleQwenProvider
from app.services.llm.mock import MockLLMProvider
from app.services.llm.provider import LLMProvider
from app.services.retrieval.faiss_index import FaissIndexService
from app.services.security.confirmation import ConfirmationService
from app.services.chat.pipeline import ChatPipeline

settings = get_settings()
router = APIRouter(tags=["chat"])

# Shared, long-lived services.
_embeddings = EmbeddingService()
_faiss = FaissIndexService()
_execution = MySQLExecutionService()


def _get_llm() -> LLMProvider:
    if settings.USE_MOCK_LLM or not settings.QWEN_API_BASE_URL:
        return MockLLMProvider()
    return KaggleQwenProvider()


def _build_pipeline(db: Session) -> ChatPipeline:
    return ChatPipeline(
        llm=_get_llm(),
        embeddings=_embeddings,
        faiss=_faiss,
        execution=_execution,
    )


@router.get("/embeddings/status")
def embedding_status():
    """Report the active embedding backend without exposing local error details."""
    return _embeddings.status()


@router.post("/chat/query", response_model=ChatQueryResponse)
def chat_query(payload: ChatQueryRequest, db: Session = Depends(get_db)):
    """Main natural-language chat endpoint.

    The response contains only the final conversational message. Generated
    SQL is never included.
    """
    pipeline = _build_pipeline(db)
    try:
        return pipeline.process(
            message=payload.message,
            conversation_id=payload.conversation_id,
            session_id=payload.session_id,
            connection_id=payload.connection_id,
            active_database=payload.active_database,
        )
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001
        logger.exception("chat query failed")
        return ChatQueryResponse(
            conversation_id=payload.conversation_id or str(uuid.uuid4()),
            session_id=payload.session_id or str(uuid.uuid4()),
            message="I encountered an error processing your request. Please try again.",
            operation_status="error",
        )


@router.post("/chat/confirm", response_model=ChatConfirmResponse)
def chat_confirm(payload: ChatConfirmRequest, db: Session = Depends(get_db)):
    """Submit a confirmation token for a pending database operation."""
    with session_scope() as db_session:
        record = (
            db_session.query(ConfirmationToken)
            .filter(ConfirmationToken.token_hash == hash_token(payload.token))
            .first()
        )
        if not record or record.used:
            raise HTTPException(status_code=400, detail="invalid or already-used confirmation token")

        now = datetime.now(timezone.utc)
        expires_at = record.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if now > expires_at:
            raise HTTPException(status_code=400, detail="confirmation token expired")

        conversation = db_session.query(Conversation).filter(Conversation.id == record.conversation_id).first()
        if not conversation:
            raise HTTPException(status_code=404, detail="conversation not found")

        pipeline = _build_pipeline(db_session)
        conn_service = ConnectionService(db_session)
        manager = DatabaseManager(db_session, conn_service, _execution, _embeddings, _faiss)

        if record.action == "drop_database":
            text, status = manager.execute_drop_database(
                token=payload.token,
                connection_id=record.connection_id or "",
                name=record.target or "",
                session_id=record.session_id,
                confirm_service=ConfirmationService(db_session),
            )
            active_db = conversation.active_database
            if active_db and active_db.lower() == (record.target or "").lower():
                conversation.active_database = None
                db_session.commit()
            return ChatConfirmResponse(
                ok=(status == "ok"), message=text, operation_status=status,
                conversation_id=conversation.id,
            )

        if record.action == "update_record":
            if not record.connection_id or not record.database or not record.target or not record.statement:
                raise HTTPException(status_code=400, detail="pending update is incomplete")
            try:
                validation = validate_update(record.statement, active_database=record.database)
            except SQLValidationError as exc:
                logger.warning("pending UPDATE validation failed: %s", exc)
                raise HTTPException(status_code=400, detail="pending update is no longer valid") from exc
            if len(validation.tables) != 1 or validation.tables[0].lower() != record.target.lower():
                raise HTTPException(status_code=400, detail="pending update target mismatch")

            conn_service = ConnectionService(db_session)
            connection = conn_service.get_connection(record.connection_id)
            password = conn_service.get_decrypted_password(record.connection_id)
            if not connection or password is None:
                raise HTTPException(status_code=400, detail="database connection is unavailable")
            confirmation_service = ConfirmationService(db_session)
            if not confirmation_service.consume(
                token=payload.token,
                session_id=record.session_id,
                connection_id=record.connection_id,
                database=record.database,
                target=record.target,
                action="update_record",
            ):
                raise HTTPException(status_code=400, detail="invalid or expired update confirmation")

            try:
                engine = _execution.get_engine(
                    record.connection_id,
                    connection.host,
                    connection.port,
                    connection.username,
                    password,
                    record.database,
                )
                result = _execution.execute_write(engine, validation.sql, record.database)
            except Exception as exc:
                logger.exception("confirmed MySQL UPDATE failed")
                raise HTTPException(status_code=502, detail="MySQL could not apply the confirmed update") from exc

            affected_rows = result.get("affected_rows")
            if affected_rows is None or affected_rows < 0:
                message = "MySQL committed the statement but did not report an affected-row count."
            elif affected_rows == 0:
                message = (
                    "MySQL committed the statement but reported 0 affected rows. No matching row "
                    "may have been found, or the requested values may already be set."
                )
            else:
                message = f"MySQL committed the update successfully. {affected_rows} row(s) were affected."
            return ChatConfirmResponse(
                ok=True,
                message=message,
                operation_status="ok",
                conversation_id=conversation.id,
            )

        raise HTTPException(status_code=400, detail=f"unsupported confirmation action: {record.action}")
