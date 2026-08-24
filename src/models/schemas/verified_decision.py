"""Public contracts for solver-verified charging decisions."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from src.models.schemas.charging_schedule import ChargingScheduleResponse
from src.models.schemas.common import ORMModel


class VerifiedOfferResponse(ORMModel):
    id: uuid.UUID
    request_id: uuid.UUID
    station_id: uuid.UUID
    station_name: str
    station_address: str | None
    charger_id: uuid.UUID
    connector_id: uuid.UUID
    charger_code: str
    connector_number: int
    offer_identity: str
    source_version: str
    status: str
    routing_source: str
    route_distance_km: Decimal = Field(ge=0)
    travel_minutes: int = Field(ge=0)
    arrival_at: datetime
    charging_start_at: datetime
    completion_at: datetime
    connector_max_power_kw: Decimal | None = Field(default=None, gt=0)
    operator_energy_cost: Decimal | None = Field(default=None, ge=0)
    user_energy_fee: Decimal | None = Field(default=None, ge=0)
    economic_rank: int | None = Field(default=None, ge=1)
    currency: str = "VND"
    solver_payload: dict[str, Any]
    evidence_payload: dict[str, Any]
    expires_at: datetime
    accepted_at: datetime | None
    created_at: datetime


class VerifiedRecommendationResponse(BaseModel):
    request_id: uuid.UUID
    verdict: str
    grounded_message: str
    offers: list[VerifiedOfferResponse]


class VerifiedActionProposalResponse(ORMModel):
    id: uuid.UUID
    request_id: uuid.UUID
    offer_id: uuid.UUID
    source_version: str
    status: str
    non_binding: bool
    proposal_payload: dict[str, Any]
    created_at: datetime
    approved_at: datetime | None
    committed_at: datetime | None


class VerifiedAcceptanceResponse(BaseModel):
    offer: VerifiedOfferResponse
    action_proposal: VerifiedActionProposalResponse
    schedule: ChargingScheduleResponse


class VerifiedOfferAcceptanceRequest(BaseModel):
    conversation_id: uuid.UUID | None = None
