"""Connection schemas. Secrets are never returned in responses."""

from typing import Any, List, Optional

from pydantic import BaseModel, Field


class ConnectionRegisterRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    host: str = Field(..., min_length=1)
    port: int = Field(default=3306, ge=1, le=65535)
    username: str = Field(..., min_length=1)
    password: str = Field(..., description="MySQL password (encrypted at rest, never returned)")
    default_database: Optional[str] = Field(default=None, max_length=255)


class ConnectionRegisterResponse(BaseModel):
    id: str
    name: str
    host: str
    port: int
    username: str
    default_database: Optional[str] = None
    index_ready: bool = False
    test_ok: bool


class ConnectionOut(BaseModel):
    id: str
    name: str
    host: str
    port: int
    username: str
    default_database: Optional[str] = None
    is_active: bool
    index_ready: bool
    schema_synced_at: Optional[str] = None


class DatabaseOut(BaseModel):
    id: str
    connection_id: str
    name: str
    index_ready: bool
    table_count: int
    synced_at: Optional[str] = None


class ConnectionTestRequest(BaseModel):
    host: str
    port: int = 3306
    username: str
    password: str
    database: Optional[str] = None
