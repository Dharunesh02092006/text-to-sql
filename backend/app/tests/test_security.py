"""Tests for credential encryption and confirmation tokens."""

import time

from app.core.security import (
    encrypt_secret,
    decrypt_secret,
    generate_confirmation_token,
    hash_token,
    is_protected_database,
    make_token_binding,
)
from app.services.security.confirmation import ConfirmationService


def test_encrypt_decrypt_roundtrip():
    secret = "super-secret-password"
    encrypted = encrypt_secret(secret)
    assert encrypted != secret
    assert decrypt_secret(encrypted) == secret


def test_decrypt_invalid_token_raises():
    try:
        decrypt_secret("not-a-valid-token!!!!")
    except Exception:
        return
    raise AssertionError("decrypting an invalid token should raise")


def test_token_hashing_is_one_way():
    token = generate_confirmation_token()
    h = hash_token(token)
    assert h != token
    assert hash_token(token) == hash_token(token)


def test_protected_database():
    assert is_protected_database("mysql")
    assert is_protected_database("information_schema")
    assert not is_protected_database("college_db")
    assert not is_protected_database("MyDb")


def test_confirmation_create_consume_valid(db_session):
    service = ConfirmationService(db_session)
    created = service.create(
        conversation_id="conv-1",
        action="drop_database",
        session_id="session-1",
        connection_id="conn-1",
        database="mydb",
        target="mydb",
    )
    token = created["token"]
    assert service.consume(
        token=token,
        session_id="session-1",
        connection_id="conn-1",
        database="mydb",
        target="mydb",
        action="drop_database",
    ) is True


def test_confirmation_one_time_use(db_session):
    service = ConfirmationService(db_session)
    created = service.create(
        conversation_id="conv-1",
        action="drop_database",
        session_id="session-1",
        connection_id="conn-1",
        database="mydb",
        target="mydb",
    )
    token = created["token"]
    assert service.consume(
        token=token,
        session_id="session-1",
        connection_id="conn-1",
        database="mydb",
        target="mydb",
        action="drop_database",
    ) is True
    assert service.consume(
        token=token,
        session_id="session-1",
        connection_id="conn-1",
        database="mydb",
        target="mydb",
        action="drop_database",
    ) is False


def test_confirmation_binding_mismatch(db_session):
    service = ConfirmationService(db_session)
    created = service.create(
        conversation_id="conv-1",
        action="drop_database",
        session_id="session-1",
        connection_id="conn-1",
        database="mydb",
        target="mydb",
    )
    token = created["token"]
    assert service.consume(
        token=token,
        session_id="session-1",
        connection_id="conn-2",  # wrong connection
        database="mydb",
        target="mydb",
        action="drop_database",
    ) is False


def test_confirmation_expired(db_session):
    service = ConfirmationService(db_session)
    from datetime import datetime, timezone, timedelta
    from app.models.confirmation import ConfirmationToken
    import uuid

    record = ConfirmationToken(
        id=str(uuid.uuid4()),
        token_hash=hash_token("expired-token"),
        action="drop_database",
        session_id="session-1",
        connection_id="conn-1",
        database="mydb",
        target="mydb",
        binding=make_token_binding("session-1", "conn-1", "mydb", "mydb"),
        used=False,
        expires_at=datetime.now(timezone.utc) - timedelta(seconds=60),
        conversation_id="conv-1",
    )
    db_session.add(record)
    db_session.commit()
    assert service.consume(
        token="expired-token",
        session_id="session-1",
        connection_id="conn-1",
        database="mydb",
        target="mydb",
        action="drop_database",
    ) is False
