"""Security helpers: credential encryption and confirmation tokens.

Connection credentials are encrypted at rest with Fernet (AES-128-CBC + HMAC)
using a key derived from ``ENCRYPTION_KEY``. Confirmation tokens are single-use,
short-lived, and bound to a session/connection/target database.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
from dataclasses import dataclass
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


class EncryptionError(Exception):
    """Raised when credential encryption/decryption fails."""


def _get_fernet() -> Fernet:
    settings = get_settings()
    key = settings.ENCRYPTION_KEY
    if not key:
        # Derive a stable dev key from SECRET_KEY so the app runs without an
        # explicit ENCRYPTION_KEY. This is NOT suitable for production.
        derived = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
        key = base64.urlsafe_b64encode(derived).decode("ascii")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, TypeError) as exc:
        raise EncryptionError("ENCRYPTION_KEY must be a base64-encoded 32-byte Fernet key") from exc


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a secret string and return a base64 ciphertext token."""
    fernet = _get_fernet()
    token = fernet.encrypt(plaintext.encode("utf-8"))
    return token.decode("ascii")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt a Fernet token back to the original secret string."""
    fernet = _get_fernet()
    try:
        return fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise EncryptionError("Failed to decrypt credential: invalid or corrupted token") from exc


def generate_confirmation_token() -> str:
    """Generate a cryptographically random confirmation token."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Hash a token for storage (we only ever compare hashes)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass
class ConfirmationPayload:
    action: str  # e.g. "drop_database", "create_table", "alter_table"
    session_id: str
    connection_id: str
    database: str
    target: str  # e.g. database name or table name
    expires_at: float
    token_hash: str
    used: bool = False


def make_token_binding(session_id: str, connection_id: str, database: str, target: str) -> str:
    """Produce a binding string that ties a token to its authorized context."""
    material = "|".join([session_id, connection_id, database, target])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def is_protected_database(database: str) -> bool:
    return database.lower() in get_protected_databases()


def get_protected_databases():
    from app.core.config import get_protected_databases as _gp

    return _gp()
