"""Chat API schemas.

Generated SQL is deliberately absent from every public response schema.
"""

from typing import Any, List, Optional

from pydantic import BaseModel, Field


class ChatQueryRequest(BaseModel):
    message: str = Field(..., min_length=1, description="Natural-language user message")
    conversation_id: Optional[str] = Field(
        default=None, description="Existing conversation to continue"
    )
    session_id: Optional[str] = Field(
        default=None, description="Session identifier (created if omitted)"
    )
    connection_id: Optional[str] = Field(
        default=None, description="Explicit connection context for this request"
    )
    active_database: Optional[str] = Field(
        default=None, description="Explicit database context for this request"
    )


class ChatQueryResponse(BaseModel):
    conversation_id: str
    session_id: str
    message: str = Field(..., description="Final conversational assistant response")
    operation_status: Optional[str] = Field(
        default=None, description="e.g. ok, confirmation_required, error"
    )
    confirmation_required: bool = False
    confirmation_action: Optional[str] = None
    confirmation_target: Optional[str] = None
    confirmation_token: Optional[str] = Field(
        default=None,
        description="Short-lived confirmation token returned only when confirmation is required",
    )
    confirmation_expires_in: Optional[int] = Field(
        default=None, description="Token TTL in seconds"
    )
    active_database: Optional[str] = None
    data: Optional[Any] = Field(
        default=None, description="Optional read-only context payload (never SQL)"
    )


class ChatConfirmRequest(BaseModel):
    token: str = Field(..., description="Confirmation token returned by the assistant")


class ChatConfirmResponse(BaseModel):
    ok: bool
    message: str
    operation_status: Optional[str] = None
    conversation_id: Optional[str] = None


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    operation_status: Optional[str] = None
    created_at: str


class ConversationOut(BaseModel):
    id: str
    session_id: str
    connection_id: Optional[str] = None
    active_database: Optional[str] = None
    title: Optional[str] = None
    created_at: str
    updated_at: str
