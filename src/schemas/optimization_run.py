import uuid
from datetime import datetime
from typing import Any

from pydantic import Field

from src.schemas.common import ORMModel


class OptimizationRunResponse(ORMModel):
    id: uuid.UUID
    user_id: uuid.UUID
    request_id: uuid.UUID
    trigger_reason: str
    input_hash: str
    network_snapshot_version: str | None
    objective_version: str
    status: str
    duration_ms: int | None = Field(default=None, ge=0)
    error_code: str | None
    solver_metadata: dict[str, Any]
    result_summary: dict[str, Any]
    created_at: datetime
    completed_at: datetime | None


class OptimizationRunDetailResponse(OptimizationRunResponse):
    input_snapshot: dict[str, Any]
