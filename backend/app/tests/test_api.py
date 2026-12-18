"""Tests for HTTP API endpoints."""

import pytest

from app.core.config import get_settings


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


def test_model_status_configured_false(client):
    response = client.get("/model/status")
    assert response.status_code == 200
    data = response.json()
    assert data["configured"] is False
    assert data["provider"] == "mock"
    # No API keys or endpoint credentials leaked.
    assert "api_key" not in str(data).lower()


def test_embedding_status_reports_active_backend(client):
    response = client.get("/embeddings/status")

    assert response.status_code == 200
    data = response.json()
    assert data["model"] == "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    assert data["dimension"] == 384
    assert data["backend"] == "deterministic-mock"
    assert data["using_mock"] is True
    assert "failed to load" not in data["detail"]



def test_list_connections_empty(client):
    response = client.get("/connections")
    assert response.status_code == 200
    assert response.json() == []


def test_list_databases_discovers_mysql_schemas(client, db_session, monkeypatch):
    from app.core.security import encrypt_secret
    from app.models.registration import Connection, DatabaseRegistration
    from app.services import connection as connection_module

    connection = Connection(
        id="connection-1",
        name="Local MySQL",
        host="127.0.0.1",
        port=3306,
        username="root",
        encrypted_password=encrypt_secret("test-password"),
        is_active=True,
    )
    db_session.add(connection)
    db_session.commit()

    class FakeResult:
        def scalars(self):
            return self

        def all(self):
            return ["college_db", "mysql", "performance_schema"]

    class FakeMySQLConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def execute(self, statement):
            assert str(statement) == "SHOW DATABASES"
            return FakeResult()

    class FakeEngine:
        def connect(self):
            return FakeMySQLConnection()

    monkeypatch.setattr(
        connection_module._execution_service,
        "get_engine",
        lambda *args, **kwargs: FakeEngine(),
    )

    response = client.get("/connections/connection-1/databases")

    assert response.status_code == 200
    assert [database["name"] for database in response.json()] == ["college_db"]
    assert db_session.query(DatabaseRegistration).count() == 1


def test_list_databases_reports_discovery_failure(client, db_session, monkeypatch):
    from app.core.security import encrypt_secret
    from app.models.registration import Connection
    from app.services import connection as connection_module
    from sqlalchemy.exc import SQLAlchemyError

    connection = Connection(
        id="connection-1",
        name="Local MySQL",
        host="127.0.0.1",
        port=3306,
        username="root",
        encrypted_password=encrypt_secret("test-password"),
        is_active=True,
    )
    db_session.add(connection)
    db_session.commit()

    def fail_discovery(*args, **kwargs):
        raise SQLAlchemyError("offline")

    monkeypatch.setattr(connection_module._execution_service, "get_engine", fail_discovery)

    response = client.get("/connections/connection-1/databases")

    assert response.status_code == 502
    assert response.json()["detail"] == "Could not retrieve databases from the MySQL server."


def test_backend_startup_discovers_databases_for_active_connections(db_session, monkeypatch):
    from contextlib import contextmanager

    from app import main as app_main
    from app.models.registration import Connection
    from app.services.connection import ConnectionService

    db_session.add_all(
        [
            Connection(
                id="active-connection",
                name="Active",
                host="127.0.0.1",
                port=3306,
                username="root",
                is_active=True,
            ),
            Connection(
                id="inactive-connection",
                name="Inactive",
                host="127.0.0.1",
                port=3306,
                username="root",
                is_active=False,
            ),
        ]
    )
    db_session.commit()
    discovered = []

    @contextmanager
    def fake_session_scope():
        yield db_session

    monkeypatch.setattr(app_main, "init_db", lambda: None)
    monkeypatch.setattr(app_main, "session_scope", fake_session_scope)
    monkeypatch.setattr(
        ConnectionService,
        "list_databases",
        lambda self, connection_id: (
            discovered.append(connection_id) or [{"name": "college_db"}]
        ),
    )
    indexed = []
    monkeypatch.setattr(
        "app.services.database.manager.DatabaseManager.ensure_schema_index",
        lambda self, connection_id, database: indexed.append((connection_id, database)) or 1,
    )

    app_main.on_startup()

    assert discovered == ["active-connection"]
    assert indexed == [("active-connection", "college_db")]


def test_chat_query_without_database(client):
    response = client.post(
        "/chat/query",
        json={"message": "List my databases", "session_id": "s1"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "message" in data
    assert "sql" not in data.keys()
    assert "SELECT" not in data["message"]


@pytest.mark.parametrize(
    ("affected_rows", "expected_message"),
    [
        (0, "0 affected rows"),
        (2, "2 row(s) were affected"),
        (-1, "did not report an affected-row count"),
    ],
)
def test_confirm_record_update_reports_mysql_affected_rows(
    client, db_session, monkeypatch, affected_rows, expected_message
):
    from app.core.security import encrypt_secret
    from app.models.confirmation import ConfirmationToken
    from app.models.conversation import Conversation
    from app.models.registration import Connection
    from app.services.security.confirmation import ConfirmationService
    from app.api import chat as chat_api

    connection = Connection(
        id="update-connection",
        name="Local MySQL",
        host="127.0.0.1",
        port=3306,
        username="app_user",
        encrypted_password=encrypt_secret("test-password"),
        is_active=True,
    )
    conversation = Conversation(
        id="update-conversation",
        session_id="update-session",
        connection_id=connection.id,
        active_database="college_db",
    )
    db_session.add_all([connection, conversation])
    db_session.commit()
    pending = ConfirmationService(db_session).create(
        conversation_id=conversation.id,
        action="update_record",
        session_id=conversation.session_id,
        connection_id=connection.id,
        database="college_db",
        target="students",
        statement="UPDATE students SET phone = '555-0100' WHERE id = 7",
    )
    executed = []
    monkeypatch.setattr(chat_api._execution, "get_engine", lambda *args, **kwargs: object())
    monkeypatch.setattr(
        chat_api._execution,
        "execute_write",
        lambda engine, sql, database: executed.append((sql, database))
        or {"affected_rows": affected_rows},
    )

    response = client.post("/chat/confirm", json={"token": pending["token"]})

    assert response.status_code == 200
    assert response.json()["operation_status"] == "ok"
    assert expected_message in response.json()["message"]
    assert executed == [("UPDATE students SET phone = '555-0100' WHERE id = 7", "college_db")]
    assert db_session.query(ConfirmationToken).filter_by(token_hash=pending["token_hash"]).first().used
