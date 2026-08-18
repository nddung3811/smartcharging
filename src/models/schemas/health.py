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
