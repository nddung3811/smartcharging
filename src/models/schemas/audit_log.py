import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from src.models.schemas.common import ORMModel


class AuditLogCreate(BaseModel):
    event_type: str = Field(min_length=1, max_length=100)
    entity_type: str = Field(min_length=1, max_length=100)
    entity_id: str = Field(min_length=1, max_length=100)
    actor_type: str = Field(min_length=1, max_length=50)
    actor_id: uuid.UUID | None = None
    request_id: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    old_value: dict[str, Any] | None = None
    new_value: dict[str, Any] | None = None
    event_metadata: dict[str, Any] | None = None


class AuditLogResponse(AuditLogCreate, ORMModel):
    id: int
    created_at: datetime


class AuditLogListResponse(BaseModel):
    items: list[AuditLogResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)
