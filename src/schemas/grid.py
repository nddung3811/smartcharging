import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from src.schemas.common import ORMModel


class GridTelemetryCreate(BaseModel):
    station_id: uuid.UUID
    measured_at: datetime
    base_load_kw: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    ev_load_kw: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    total_load_kw: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    power_limit_kw: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    source: str = Field(default="simulator", min_length=1, max_length=50)
    raw_payload: dict[str, Any] | None = None


class GridTelemetryResponse(GridTelemetryCreate, ORMModel):
    id: int
