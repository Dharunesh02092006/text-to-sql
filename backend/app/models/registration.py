"""Metadata models for registered MySQL connections / databases."""

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Connection(Base):
    """A registered MySQL connection. Credentials are stored encrypted."""

    __tablename__ = "connections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    host: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(Integer, default=3306)
    username: Mapped[str] = mapped_column(String(255), nullable=False)
    # Encrypted password (never returned to the frontend).
    encrypted_password: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    default_database: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    index_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    schema_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    databases: Mapped[list["DatabaseRegistration"]] = relationship(
        back_populates="connection", cascade="all, delete-orphan"
    )


class DatabaseRegistration(Base):
    """A database registered under a connection."""

    __tablename__ = "database_registrations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    connection_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("connections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Schema/index lifecycle state.
    index_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    table_count: Mapped[int] = mapped_column(Integer, default=0)
    synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    connection: Mapped["Connection"] = relationship(back_populates="databases")
