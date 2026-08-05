import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from src.db.models.charger import ChargerStatus, ConnectorType
from src.models.schemas.common import ORMModel


class ChargerBase(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    connector_type: ConnectorType = ConnectorType.TYPE_2
    max_power_kw: Decimal = Field(gt=0, max_digits=8, decimal_places=2)
    location: str | None = Field(default=None, min_length=1, max_length=255)

    @model_validator(mode="before")
    @classmethod
    def normalize_code(cls, data: object) -> object:
        if isinstance(data, dict) and isinstance(data.get("code"), str):
            data = {**data, "code": data["code"].strip().upper()}
        return data


class ChargerCreate(ChargerBase):
    pass


class ChargerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    connector_type: ConnectorType | None = None
    max_power_kw: Decimal | None = Field(
        default=None, gt=0, max_digits=8, decimal_places=2
    )
    location: str | None = Field(default=None, min_length=1, max_length=255)
    is_enabled: bool | None = None


class ChargerStatusUpdate(BaseModel):
    status: ChargerStatus
    current_power_kw: Decimal = Field(
        default=Decimal("0.00"), ge=0, max_digits=8, decimal_places=2
    )
    last_seen_at: datetime | None = None


class ChargerResponse(ChargerBase, ORMModel):
    id: uuid.UUID
    status: ChargerStatus
    current_power_kw: Decimal
    is_enabled: bool
    last_seen_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ChargerListResponse(BaseModel):
    items: list[ChargerResponse]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)
