import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    field_validator,
    model_validator,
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
    preferred_station_id: uuid.UUID | None = None
    max_search_radius_km: Decimal | None = Field(default=None, gt=0, le=10)
    current_password: str | None = Field(default=None, min_length=8, max_length=128)
    new_password: str | None = Field(default=None, min_length=8, max_length=128)

    @model_validator(mode="after")
    def validate_password_change(self) -> "UserUpdate":
        if (self.current_password is None) != (self.new_password is None):
            raise ValueError(
                "current_password and new_password must be provided together"
            )
        if (
            self.current_password is not None
            and self.current_password == self.new_password
        ):
            raise ValueError("new_password must be different from current_password")
        return self


class UserAdminUpdate(BaseModel):
    """Các trường chỉ admin được cập nhật."""

    full_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )

    role: UserRole | None = None
    is_active: bool | None = None
    preferred_station_id: uuid.UUID | None = None
    max_search_radius_km: Decimal | None = Field(default=None, gt=0, le=10)


class UserResponse(ORMModel):
    """Thông tin user an toàn để trả về client."""

    id: uuid.UUID
    email: EmailStr
    full_name: str | None
    role: UserRole
    is_active: bool
    preferred_station_id: uuid.UUID | None
    max_search_radius_km: Decimal
    created_at: datetime
    updated_at: datetime


class UserListResponse(BaseModel):
    """Danh sách user có phân trang."""

    items: list[UserResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)
