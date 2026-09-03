from enum import StrEnum
from typing import Literal

from pydantic import BaseModel


class RootResponse(BaseModel):
    """Thông tin cơ bản tại root endpoint."""

    name: str
    version: str
    environment: str
    docs_url: str | None


class HealthResponse(BaseModel):
    """Kết quả kiểm tra process API."""

    status: Literal["ok"]
    service: str
    version: str
    environment: str


class ReadinessReason(StrEnum):
    DATABASE_UNAVAILABLE = "database_unavailable"
    NO_OPERATIONAL_STATION = "no_operational_station"
    NO_CONNECTOR = "no_connector"
    NO_VERIFIED_ENGINE_SUPPORTED_CONNECTOR = "no_verified_engine_supported_connector"
    READY = "ready"


class ReadinessResponse(BaseModel):
    """Business capability status; independent from process liveness."""

    status: Literal["ready", "not_ready"]
    reason_code: ReadinessReason
    message: str
    operational_station_count: int = 0
    connector_count: int = 0
    verified_supported_connector_count: int = 0
