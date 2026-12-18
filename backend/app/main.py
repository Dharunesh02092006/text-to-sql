"""FastAPI application entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import chat, connections, conversations, health
from app.core.config import get_settings
from app.core.logging import configure_logging, logger
from app.db.session import init_db, session_scope
from app.models.registration import Connection
from app.services.connection import ConnectionService, DatabaseDiscoveryError
from app.services.database.manager import DatabaseManager

configure_logging()
settings = get_settings()

app = FastAPI(title=settings.APP_NAME, version=settings.APP_VERSION)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(connections.router)
app.include_router(conversations.router)
app.include_router(chat.router)


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    with session_scope() as db:
        service = ConnectionService(db)
        connection_ids = (
            db.query(Connection.id)
            .filter(Connection.is_active.is_(True))
            .all()
        )
        for (connection_id,) in connection_ids:
            try:
                databases = service.list_databases(connection_id)
            except DatabaseDiscoveryError:
                logger.warning(
                    "startup database discovery failed for connection %s",
                    connection_id,
                )
                continue

            manager = DatabaseManager(
                db,
                service,
                chat._execution,
                chat._embeddings,
                chat._faiss,
            )
            for database in databases:
                if manager.ensure_schema_index(connection_id, database["name"]) is None:
                    logger.warning(
                        "startup schema indexing failed for %s:%s",
                        connection_id,
                        database["name"],
                    )


@app.get("/", tags=["root"])
def root():
    return {"service": settings.APP_NAME, "version": settings.APP_VERSION, "status": "ok"}
