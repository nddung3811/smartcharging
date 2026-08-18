import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from src.db.models.conversation import MessageRole
from src.models.schemas.common import ORMModel


class ConversationMessageCreate(BaseModel):
    role: MessageRole = MessageRole.USER
    content: str = Field(min_length=1)
    message_metadata: dict[str, Any] | None = None


class ConversationMessageResponse(ConversationMessageCreate, ORMModel):
    id: int
    conversation_id: uuid.UUID
    created_at: datetime


class ConversationMessageListResponse(BaseModel):
    items: list[ConversationMessageResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)


class ConversationResponse(ConversationCreate, ORMModel):
    id: uuid.UUID
    user_id: uuid.UUID
    messages: list[ConversationMessageResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    items: list[ConversationResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)
