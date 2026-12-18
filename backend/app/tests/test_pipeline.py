"""Tests for the chat pipeline using faked LLM and MySQL execution."""

from contextlib import contextmanager
import tempfile

from app.models.registration import Connection, DatabaseRegistration
from app.services.chat.pipeline import ChatPipeline
from app.services.database.schema import ColumnInfo, TableInfo
from app.services.database.validation import SQLValidationError
from app.services.embeddings import EmbeddingService
from app.services.llm.provider import LLMAuthenticationError, LLMProvider
from app.services.retrieval import FaissIndexService, VectorMeta


class FakeLLM(LLMProvider):
    def __init__(self, sql="SELECT id, name FROM students", summary="There are 5 students."):
        self.sql = sql
        self.summary = summary
        self.calls = []
        self.call_options = []

    @property
    def name(self):
        return "fake-llm"

    @property
    def is_available(self):
        return True

    def health(self):
        return {"available": True, "provider": "fake", "model": "fake", "detail": "ok"}

    def chat(self, messages, temperature=0.2, max_tokens=None):
        self.calls.append(messages)
        self.call_options.append((temperature, max_tokens))
        user = messages[-1]["content"] if messages else ""
        if "Generate one MySQL UPDATE" in user:
            return self.sql
        if "Generate a single MySQL SELECT" in user:
            return self.sql
        return self.summary


class FakeResult:
    def __init__(self, rows, columns):
        self._rows = rows
        self._columns = columns

    def mappings(self):
        return self

    def all(self):
        return [dict(zip(self._columns, r)) for r in self._rows]

    def keys(self):
        return self._columns


class FakeConn:
    def __init__(self, existing_dbs):
        self.executed = []
        self.existing_dbs = existing_dbs

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, stmt, params=None):
        s = str(stmt)
        self.executed.append(s)
        if "SHOW DATABASES" in s.upper():
            return FakeResult([(d,) for d in self.existing_dbs], ["Database"])
        return FakeResult([], [])

    def commit(self):
        pass


class FakeEngine:
    def __init__(self, existing_dbs):
        self.existing_dbs = existing_dbs

    def connect(self):
        return FakeConn(self.existing_dbs)

    def dispose(self):
        pass


class FakeExecution:
    def __init__(self, existing_dbs=None, read_rows=None, read_columns=None, affected_rows=1):
        self.existing_dbs = existing_dbs or []
        self.read_rows = read_rows or []
        self.read_columns = read_columns or []
        self.created = []
        self.dropped = []
        self.disposed = []
        self.affected_rows = affected_rows
        self.writes = []

    def get_engine(self, connection_id, host, port, username, password, database=None):
        return FakeEngine(self.existing_dbs)

    def dispose_engine(self, connection_id, database=None):
        self.disposed.append((connection_id, database))

    @contextmanager
    def _connect(self, engine, database=None):
        yield FakeConn(self.existing_dbs)

    def execute_read(self, engine, sql, database, limit=None, timeout_seconds=None):
        return {
            "columns": self.read_columns,
            "rows": [dict(zip(self.read_columns, r)) for r in self.read_rows],
            "row_count": len(self.read_rows),
        }

    def execute_write(self, engine, sql, database, timeout_seconds=None):
        self.writes.append((sql, database))
        return {"affected_rows": self.affected_rows}


def _make_pipeline(db_session, llm, execution):
    # Register a connection with an encrypted password.
    from app.core.security import encrypt_secret
    conn = Connection(
        id="conn-1",
        name="test conn",
        host="127.0.0.1",
        port=3306,
        username="app_user",
        encrypted_password=encrypt_secret("pass"),
        default_database="college_db",
        is_active=True,
    )
    db_session.add(conn)
    db_session.add(
        DatabaseRegistration(
            id="dbreg-1",
            connection_id="conn-1",
            name="college_db",
            index_ready=True,
            table_count=1,
        )
    )
    db_session.commit()
    pipeline = ChatPipeline(
        llm=llm,
        embeddings=EmbeddingService(),
        faiss=FaissIndexService(index_dir=tempfile.mkdtemp(prefix="pipeline_test_")),
        execution=execution,
    )
    vector = pipeline.embeddings.encode_one(
        "Database: college_db. Table: students. Columns: id (int), name (varchar)."
    )
    pipeline.faiss.rebuild(
        "conn-1",
        "college_db",
        [vector],
        [
            VectorMeta(
                "conn-1", "college_db", "students", None, "table",
                "Database: college_db. Table: students. Columns: id (int), name (varchar).",
                pipeline.embeddings.identity,
            )
        ],
    )
    return pipeline, conn


def test_data_query_returns_natural_response_no_sql(db_session):
    llm = FakeLLM()
    execution = FakeExecution(read_columns=["cnt"], read_rows=[(5,)])
    pipeline, conn = _make_pipeline(db_session, llm, execution)

    response = pipeline.process(
        message="How many students scored above 80?",
        session_id="s1",
        connection_id="conn-1",
        active_database="college_db",
    )

    assert response.operation_status == "ok"
    assert response.message  # conversational
    # SQL must not appear in the response.
    assert "SELECT" not in response.message
    assert "FROM" not in response.message
    assert llm.call_options == [(0.1, 384), (0.3, 768)]


def test_fallback_summary_includes_all_sample_rows():
    summary = ChatPipeline._fallback_summary(
        "List the matching students",
        "college_db",
        2,
        ["name"],
        [{"name": "Alice"}, {"name": "Bob"}],
    )

    assert "Alice" in summary
    assert "Bob" in summary


def test_fallback_summary_uses_count_value():
    summary = ChatPipeline._fallback_summary(
        "How many students are there?",
        "college_db",
        1,
        ["cnt"],
        [{"cnt": 5}],
    )

    assert "5 matching record(s)" in summary


def test_data_query_sql_validation_rejects_unsafe(db_session, monkeypatch):
    llm = FakeLLM(sql="DROP TABLE students")
    execution = FakeExecution()
    pipeline, conn = _make_pipeline(db_session, llm, execution)

    response = pipeline.process(
        message="delete all students",
        session_id="s1",
        connection_id="conn-1",
        active_database="college_db",
    )

    assert response.operation_status == "error"
    assert "SELECT" not in response.message


def test_data_query_reports_model_authentication_failure(db_session):
    class AuthFailingLLM(FakeLLM):
        def chat(self, messages, temperature=0.2, max_tokens=None):
            raise LLMAuthenticationError("authentication rejected")

    pipeline, _ = _make_pipeline(db_session, AuthFailingLLM(), FakeExecution())

    response = pipeline.process(
        message="How many students scored above 80?",
        session_id="s1",
        connection_id="conn-1",
        active_database="college_db",
    )

    assert response.operation_status == "error"
    assert "QWEN_API_KEY" in response.message
    assert "authentication rejected" not in response.message


def test_count_tables_uses_synced_schema_without_calling_llm(db_session):
    llm = FakeLLM()
    pipeline, _ = _make_pipeline(db_session, llm, FakeExecution())

    response = pipeline.process(
        message="How many tables this database contains?",
        session_id="s1",
        connection_id="conn-1",
        active_database="college_db",
    )

    assert response.operation_status == "ok"
    assert "1 table" in response.message
    assert llm.calls == []


def test_update_requires_confirmation_before_any_write(db_session):
    llm = FakeLLM(sql="UPDATE students SET phone = '555-0100' WHERE id = 7")
    execution = FakeExecution()
    pipeline, _ = _make_pipeline(db_session, llm, execution)

    response = pipeline.process(
        message="Update student 7's phone number to 555-0100",
        session_id="s1",
        connection_id="conn-1",
        active_database="college_db",
    )

    assert response.operation_status == "confirmation_required"
    assert response.confirmation_required is True
    assert response.confirmation_action == "update_record"
    assert response.confirmation_target == "college_db.students"
    assert response.confirmation_token
    assert execution.writes == []


def test_update_rejects_generated_sql_without_where(db_session):
    llm = FakeLLM(sql="UPDATE students SET phone = '555-0100'")
    execution = FakeExecution()
    pipeline, _ = _make_pipeline(db_session, llm, execution)

    response = pipeline.process(
        message="Update all phone numbers",
        session_id="s1",
        connection_id="conn-1",
        active_database="college_db",
    )

    assert response.operation_status == "error"
    assert execution.writes == []


def test_first_data_query_builds_missing_schema_index(db_session, monkeypatch):
    llm = FakeLLM()
    pipeline, _ = _make_pipeline(db_session, llm, FakeExecution(read_rows=[(1, "Alice")]))
    pipeline.faiss.delete_scope("conn-1", "college_db")
    monkeypatch.setattr(
        "app.services.database.manager.extract_schema",
        lambda engine, database: [
            TableInfo(
                "students",
                [ColumnInfo("id", "int", False), ColumnInfo("name", "varchar", False)],
            )
        ],
    )

    response = pipeline.process(
        message="Show the students",
        session_id="s1",
        connection_id="conn-1",
        active_database="college_db",
    )

    assert response.operation_status == "ok"
    assert pipeline.faiss.status("conn-1", "college_db")["vector_count"] == 3


def test_create_database_flow(db_session):
    llm = FakeLLM()
    execution = FakeExecution(existing_dbs=[])
    pipeline, conn = _make_pipeline(db_session, llm, execution)

    response = pipeline.process(
        message="Create a database called college_db",
        session_id="s1",
        connection_id="conn-1",
    )

    assert response.operation_status == "ok"
    assert "college_db" in response.message
    assert "Created" in response.message or "created" in response.message
