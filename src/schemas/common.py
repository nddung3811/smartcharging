from pydantic import BaseModel, ConfigDict


class ORMModel(BaseModel):
    """Base schema có thể đọc dữ liệu từ SQLAlchemy ORM objects."""

    model_config = ConfigDict(
        from_attributes=True,
    )


class MessageResponse(BaseModel):
    """Response đơn giản cho các thao tác không trả về resource."""

    message: str
