import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from src.db.models.charger import ConnectorType
from src.models.schemas.common import ORMModel


class VehicleBase(BaseModel):
    """Các trường thông tin cơ bản của xe điện."""

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )

    license_plate: str | None = Field(
        default=None,
        min_length=1,
        max_length=30,
    )

    battery_capacity_kwh: Decimal = Field(
        gt=0,
        max_digits=8,
        decimal_places=2,
    )

    max_charging_power_kw: Decimal = Field(
        gt=0,
        max_digits=8,
        decimal_places=2,
    )

    connector_type: ConnectorType = ConnectorType.TYPE_2

    default_target_soc: Decimal = Field(
        default=Decimal("80.00"),
        gt=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )

    charging_efficiency: Decimal = Field(
        default=Decimal("0.9000"),
        gt=0,
        le=1,
        max_digits=5,
        decimal_places=4,
    )

    @field_validator("license_plate", mode="before")
    @classmethod
    def normalize_license_plate(
        cls,
        value: str | None,
    ) -> str | None:
        return _normalize_license_plate(value)


class VehicleCreate(VehicleBase):
    """Dữ liệu cư dân dùng để khai báo xe điện."""


class VehicleUpdate(BaseModel):
    """Các trường có thể cập nhật của xe điện."""

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )

    license_plate: str | None = Field(
        default=None,
        min_length=1,
        max_length=30,
    )

    battery_capacity_kwh: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=8,
        decimal_places=2,
    )

    max_charging_power_kw: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=8,
        decimal_places=2,
    )

    connector_type: ConnectorType | None = None

    default_target_soc: Decimal | None = Field(
        default=None,
        gt=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )

    charging_efficiency: Decimal | None = Field(
        default=None,
        gt=0,
        le=1,
        max_digits=5,
        decimal_places=4,
    )

    is_active: bool | None = None

    @field_validator("license_plate", mode="before")
    @classmethod
    def normalize_license_plate(
        cls,
        value: str | None,
    ) -> str | None:
        return _normalize_license_plate(value)


class VehicleResponse(VehicleBase, ORMModel):
    """Thông tin xe điện trả về client."""

    id: uuid.UUID
    user_id: uuid.UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime


class VehicleListResponse(BaseModel):
    """Danh sách xe điện có phân trang."""

    items: list[VehicleResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)


def _normalize_license_plate(value: str | None) -> str | None:
    """Chuẩn hóa biển số trước khi validation độ dài."""

    if value is None:
        return None

    normalized_value = " ".join(value.strip().upper().split())

    return normalized_value or None
