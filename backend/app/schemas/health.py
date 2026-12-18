"""Health and status schemas."""

from typing import Any, Dict, Optional

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str


class ModelStatusResponse(BaseModel):
    configured: bool
    reachable: bool
    provider: str
    model: str
    detail: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
