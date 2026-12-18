"""Pytest configuration and fixtures.

Tests use a file-based SQLite metadata database (so all sessions share the
same database) and the mock LLM/embedding providers so they are fully offline
and deterministic. All tables are cleared before each test for isolation.
"""

import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_metadata.db")
os.environ.setdefault("USE_MOCK_LLM", "true")
os.environ.setdefault("USE_MOCK_EMBEDDINGS", "true")
os.environ.setdefault("QWEN_API_BASE_URL", "")
os.environ.setdefault("ENCRYPTION_KEY", "")

import importlib  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import app.db.session as session_module  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.core.config import get_settings, get_protected_databases  # noqa: E402
from app.core.logging import configure_logging  # noqa: E402

TEST_DB_PATH = os.path.abspath("test_metadata.db")


@pytest.fixture(scope="session", autouse=True)
def _configure():
    configure_logging()
    get_settings.cache_clear()
    get_protected_databases.cache_clear()


@pytest.fixture
def db_engine():
    engine = create_engine("sqlite:///./test_metadata.db", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    try:
        os.remove(TEST_DB_PATH)
    except OSError:
        pass


@pytest.fixture
def db_session(db_engine):
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    session = TestingSessionLocal()
    session_module.engine = db_engine
    session_module.SessionLocal = TestingSessionLocal
    yield session
    session.close()


@pytest.fixture
def client(db_session):
    from app.main import app

    def override_get_db():
        yield db_session

    app.dependency_overrides[session_module.get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _clear_tables(db_engine):
    from sqlalchemy import text

    # Clear all data before each test for isolation.
    with db_engine.connect() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(text(f"DELETE FROM {table.name}"))
        conn.commit()
