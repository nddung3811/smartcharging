import uuid
from datetime import datetime

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    field_validator,
)

from src.db.models.user import UserRole
from src.models.schemas.common import ORMModel


class UserBase(BaseModel):
    """Các trường user dùng chung."""

    email: EmailStr

    full_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )


class UserRegister(UserBase):
    """Dữ liệu cư dân tự đăng ký."""

    password: str = Field(
        min_length=8,
        max_length=128,
    )

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if value.isspace():
            raise ValueError(
                "Password cannot contain only whitespace"
            )

        return value


class UserCreate(UserRegister):
    """Dữ liệu admin dùng để tạo tài khoản."""

    role: UserRole = UserRole.RESIDENT


class UserUpdate(BaseModel):
    """Các trường cư dân được tự cập nhật."""

    full_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )


class UserAdminUpdate(BaseModel):
    """Các trường chỉ admin được cập nhật."""

    full_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )

    role: UserRole | None = None
    is_active: bool | None = None


class UserResponse(ORMModel):
    """Thông tin user an toàn để trả về client."""

    id: uuid.UUID
    email: EmailStr
    full_name: str | None
    role: UserRole
    is_active: bool
    created_at: datetime
    updated_at: datetime


class UserListResponse(BaseModel):
    """Danh sách user có phân trang."""

    items: list[UserResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)
