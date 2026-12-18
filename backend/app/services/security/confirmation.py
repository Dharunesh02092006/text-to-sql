"""Confirmation-token service.

Tokens are short-lived, single-use, and bound to a session/connection/database
target. The plaintext token is returned to the caller (and via the API to the
frontend) only once; only its hash is stored.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import logger
from app.core.security import generate_confirmation_token, hash_token, make_token_binding
from app.models.confirmation import ConfirmationToken

settings = get_settings()


class ConfirmationService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self,
        conversation_id: str,
        action: str,
        session_id: str,
        connection_id: Optional[str],
        database: Optional[str],
        target: str,
        statement: Optional[str] = None,
    ) -> dict:
        """Create a confirmation token and return the plaintext token + metadata."""
        token = generate_confirmation_token()
        token_hash = hash_token(token)
        binding = make_token_binding(session_id, connection_id or "", database or "", target)
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=settings.CONFIRMATION_TOKEN_TTL_SECONDS)

        record = ConfirmationToken(
            id=str(uuid.uuid4()),
            token_hash=token_hash,
            action=action,
            session_id=session_id,
            connection_id=connection_id,
            database=database,
            target=target,
            statement=statement,
            binding=binding,
            used=False,
            expires_at=expires_at,
            conversation_id=conversation_id,
        )
        self.db.add(record)
        self.db.commit()
        logger.info("created confirmation token for action=%s session=%s", action, session_id)

        return {
            "token": token,
            "token_hash": token_hash,
            "action": action,
            "session_id": session_id,
            "connection_id": connection_id,
            "database": database,
            "target": target,
            "expires_at": expires_at.isoformat(),
            "ttl_seconds": settings.CONFIRMATION_TOKEN_TTL_SECONDS,
        }

    def consume(
        self,
        token: str,
        session_id: str,
        connection_id: Optional[str],
        database: Optional[str],
        target: str,
        action: str,
    ) -> bool:
        """Validate and consume a token. Returns True if valid and unused.

        Binding, expiry, one-time use, and action are all checked.
        """
        token_hash = hash_token(token)
        record = (
            self.db.query(ConfirmationToken)
            .filter(ConfirmationToken.token_hash == token_hash)
            .first()
        )
        if record is None:
            logger.warning("confirmation token not found")
            return False

        now = datetime.now(timezone.utc)
        if record.used:
            logger.warning("confirmation token already used: %s", record.id)
            return False
        if record.expires_at.tzinfo is None:
            expires_at = record.expires_at.replace(tzinfo=timezone.utc)
        else:
            expires_at = record.expires_at
        if now > expires_at:
            logger.warning("confirmation token expired: %s", record.id)
            return False

        # Binding must match the presented context.
        expected_binding = make_token_binding(session_id, connection_id or "", database or "", target)
        if record.binding != expected_binding:
            logger.warning("confirmation token binding mismatch")
            return False
        if record.action != action:
            logger.warning("confirmation token action mismatch: %s vs %s", record.action, action)
            return False

        record.used = True
        self.db.commit()
        logger.info("consumed confirmation token %s for action=%s", record.id, action)
        return True

    def revoke_unused(self, session_id: str) -> int:
        """Revoke all unused tokens for a session (e.g. on cancel)."""
        count = (
            self.db.query(ConfirmationToken)
            .filter(ConfirmationToken.session_id == session_id)
            .filter(ConfirmationToken.used == False)  # noqa: E712
            .update({ConfirmationToken.used: True}, synchronize_session=False)
        )
        self.db.commit()
        return count
