import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from src.db.models.notification import NotificationType
from src.models.schemas.common import ORMModel


class NotificationCreate(BaseModel):
    user_id: uuid.UUID
    notification_type: NotificationType
    title: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1)
    payload: dict[str, Any] | None = None


class NotificationReadUpdate(BaseModel):
    is_read: bool = True


class NotificationResponse(NotificationCreate, ORMModel):
    id: uuid.UUID
    is_read: bool
    read_at: datetime | None
    popup_shown_at: datetime | None
    created_at: datetime


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)
