"""Common public response schemas for the M2 API foundation."""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Explicit response schema for the local liveness endpoint."""

    status: Literal["ok"]
