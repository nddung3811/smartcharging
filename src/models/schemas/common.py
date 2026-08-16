from datetime import datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    """Base schema có thể đọc dữ liệu từ SQLAlchemy ORM objects."""

    model_config = ConfigDict(
        from_attributes=True,
    )


class MessageResponse(BaseModel):
    """Response đơn giản cho các thao tác không trả về resource."""

    message: str


DataT = TypeVar("DataT")


class PaginatedResponse(BaseModel, Generic[DataT]):
    """Cấu trúc response phân trang dùng chung."""

    items: list[DataT]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)


class TimestampSchema(ORMModel):
    """Schema cho resource có thời gian tạo và cập nhật."""

    created_at: datetime
    updated_at: datetime
