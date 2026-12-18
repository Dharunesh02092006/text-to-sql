"""Metadata model for confirmation tokens."""

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class ConfirmationToken(Base):
    """A short-lived, single-use confirmation token bound to a session context."""

    __tablename__ = "confirmation_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    session_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    connection_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    database: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    target: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    statement: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    binding: Mapped[str] = mapped_column(String(128), nullable=False)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id"), nullable=False, index=True
    )
    conversation: Mapped["Conversation"] = relationship(back_populates="confirmation_tokens")


from app.models.conversation import Conversation  # noqa: E402
