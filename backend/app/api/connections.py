"""Read-only connection endpoints for UI context.

Connection registration itself is driven through chat (REGISTER_DATABASE
intent) to keep chat as the user-initiated operation interface. These
endpoints only expose non-sensitive metadata.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.connection import (
    ConnectionOut, ConnectionRegisterRequest, ConnectionRegisterResponse,
    DatabaseOut, ConnectionTestRequest,
)
from app.services.connection import ConnectionService, DatabaseDiscoveryError
from app.services.database.execution import MySQLExecutionService

router = APIRouter(prefix="/connections", tags=["connections"])


@router.get("", response_model=list[ConnectionOut])
def list_connections(db: Session = Depends(get_db)):
    service = ConnectionService(db)
    return service.list_connections()


@router.get("/{connection_id}/databases", response_model=list[DatabaseOut])
def list_databases(connection_id: str, db: Session = Depends(get_db)):
    service = ConnectionService(db)
    try:
        return service.list_databases(connection_id)
    except DatabaseDiscoveryError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/register", response_model=ConnectionRegisterResponse)
def register_connection(payload: ConnectionRegisterRequest, db: Session = Depends(get_db)):
    service = ConnectionService(db)
    result = service.register(
        name=payload.name,
        host=payload.host,
        port=payload.port,
        username=payload.username,
        password=payload.password,
        default_database=payload.default_database,
        test_first=True,
    )
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("error", "registration failed"))
    return ConnectionRegisterResponse(
        id=result["connection_id"],
        name=payload.name,
        host=payload.host,
        port=payload.port,
        username=payload.username,
        default_database=payload.default_database,
        index_ready=False,
        test_ok=result.get("test_ok", False),
    )


@router.post("/test")
def test_connection(payload: ConnectionTestRequest):
    """Test a MySQL connection without saving credentials."""
    execution = MySQLExecutionService()
    try:
        engine = execution.get_engine(
            "__test__", payload.host, payload.port,
            payload.username, payload.password, payload.database,
        )
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "connection test failed"}
    finally:
        execution.dispose_engine("__test__", payload.database)


from sqlalchemy import text  # noqa: E402
