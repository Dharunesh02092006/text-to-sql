"""Conversation history endpoints (read-only context for the UI)."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.chat import ConversationOut, MessageOut
from app.db.session import session_scope
from app.models.conversation import Conversation, Message

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationOut])
def list_conversations():
    with session_scope() as db:
        rows = db.query(Conversation).order_by(Conversation.updated_at.desc()).all()
        return [
            ConversationOut(
                id=r.id, session_id=r.session_id,
                connection_id=r.connection_id, active_database=r.active_database,
                title=r.title, created_at=r.created_at.isoformat(), updated_at=r.updated_at.isoformat(),
            )
            for r in rows
        ]


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
def get_messages(conversation_id: str):
    with session_scope() as db:
        conversation = db.query(Conversation).filter(Conversation.id == conversation_id).first()
        if not conversation:
            raise HTTPException(status_code=404, detail="conversation not found")
        rows = db.query(Message).filter(Message.conversation_id == conversation_id).order_by(Message.created_at).all()
        return [
            MessageOut(
                id=r.id, role=r.role, content=r.content,
                operation_status=r.operation_status, created_at=r.created_at.isoformat(),
            )
            for r in rows
        ]
