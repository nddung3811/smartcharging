import uuid

from pydantic import BaseModel


class FleetOptimizationItem(BaseModel):
    request_id: uuid.UUID
    schedule_id: uuid.UUID | None = None
    status: str
    message: str | None = None


class FleetOptimizationResponse(BaseModel):
    batch_id: uuid.UUID
    considered: int
    scheduled: int
    infeasible: int
    results: list[FleetOptimizationItem]
