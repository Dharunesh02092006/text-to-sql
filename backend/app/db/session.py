"""SQLAlchemy engine and session for the application metadata database.

The metadata database stores connection metadata, conversations, messages and
confirmation tokens. It is intentionally separate from the customer MySQL
databases the assistant queries. SQLite is used by default so the application
runs without a provisioned MySQL server; point ``DATABASE_URL`` at a real
database server for production deployments.
"""

from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.logging import logger

settings = get_settings()

engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {},
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    """Context-managed transactional scope for non-FastAPI code."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("metadata database transaction rolled back")
        raise
    finally:
        db.close()


def init_db() -> None:
    """Create all metadata tables. Intended for startup/dev; Alembic is the
    preferred migration strategy for production (see backend/alembic)."""
    from app.models import registration  # noqa: F401  (registers models)
    from app.models import conversation  # noqa: F401
    from app.models import confirmation  # noqa: F401

    Base = __import__("app.db.base", fromlist=["Base"]).Base
    Base.metadata.create_all(bind=engine)
    logger.info("metadata database initialized")
