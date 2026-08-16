import uuid
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.charging_request import ChargingRequest, ChargingRequestStatus
from src.models.schemas.charging_request import (
    ChargingRequestCreate,
    ChargingRequestUpdate,
)
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.vehicle import VehicleRepository
from src.services.base import (
    BusinessRuleError,
    InvalidStateError,
    ResourceNotFoundError,
    transaction,
    utc_now,
)

REQUEST_TRANSITIONS = {
    ChargingRequestStatus.PENDING: {
        ChargingRequestStatus.SCHEDULED,
        ChargingRequestStatus.WAITING,
        ChargingRequestStatus.CANCELLED,
        ChargingRequestStatus.INFEASIBLE,
    },
    ChargingRequestStatus.SCHEDULED: {
        ChargingRequestStatus.WAITING,
        ChargingRequestStatus.CHARGING,
        ChargingRequestStatus.CANCELLED,
        ChargingRequestStatus.INFEASIBLE,
    },
    ChargingRequestStatus.WAITING: {
        ChargingRequestStatus.SCHEDULED,
        ChargingRequestStatus.CHARGING,
        ChargingRequestStatus.CANCELLED,
        ChargingRequestStatus.INFEASIBLE,
    },
    ChargingRequestStatus.CHARGING: {
        ChargingRequestStatus.COMPLETED,
        ChargingRequestStatus.CANCELLED,
    },
}


class ChargingRequestService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.requests = ChargingRequestRepository(session)
        self.vehicles = VehicleRepository(session)

    async def create(
        self,
        user_id: uuid.UUID,
        payload: ChargingRequestCreate,
    ) -> ChargingRequest:
        async with transaction(self.session):
            vehicle = await self.vehicles.get_by_id_for_user(payload.vehicle_id, user_id)
            if vehicle is None or not vehicle.is_active:
                raise ResourceNotFoundError("Active vehicle not found")
            if payload.departure_time <= utc_now():
                raise BusinessRuleError("departure_time must be in the future")

            soc_delta = (payload.target_soc - payload.current_soc) / Decimal("100")
            required_energy = (
                soc_delta * vehicle.battery_capacity_kwh / vehicle.charging_efficiency
            ).quantize(Decimal("0.001"))
            values = payload.model_dump()
            values.update(
                user_id=user_id,
                required_energy_kwh=required_energy,
            )
            return await self.requests.create(values)

    async def get_for_user(
        self,
        request_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> ChargingRequest:
        request = await self.requests.get_by_id_for_user(request_id, user_id)
        if request is None:
            raise ResourceNotFoundError("Charging request not found")
        return request

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        *,
        offset: int = 0,
        limit: int = 100,
    ) -> list[ChargingRequest]:
        return await self.requests.list_by_user(
            user_id, offset=offset, limit=limit
        )

    async def update(
        self,
        request_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: ChargingRequestUpdate,
    ) -> ChargingRequest:
        async with transaction(self.session):
            request = await self.requests.get_by_id_for_user(request_id, user_id)
            if request is None:
                raise ResourceNotFoundError("Charging request not found")
            if request.status not in {
                ChargingRequestStatus.PENDING,
                ChargingRequestStatus.WAITING,
            }:
                raise InvalidStateError("Charging request can no longer be edited")

            values = payload.model_dump(exclude_unset=True)
            target_soc = values.get("target_soc", request.target_soc)
            start_time = values.get("earliest_start_time", request.earliest_start_time)
            departure_time = values.get("departure_time", request.departure_time)
            if target_soc <= request.current_soc:
                raise BusinessRuleError("target_soc must exceed current_soc")
            if departure_time <= start_time:
                raise BusinessRuleError("Invalid charging window")
            if "target_soc" in values:
                vehicle = await self.vehicles.get_by_id(request.vehicle_id)
                if vehicle is None:
                    raise ResourceNotFoundError("Vehicle not found")
                values["required_energy_kwh"] = (
                    (target_soc - request.current_soc)
                    / Decimal("100")
                    * vehicle.battery_capacity_kwh
                    / vehicle.charging_efficiency
                ).quantize(Decimal("0.001"))
            return await self.requests.update(request, values)

    async def transition(
        self,
        request_id: uuid.UUID,
        target: ChargingRequestStatus,
    ) -> ChargingRequest:
        async with transaction(self.session):
            request = await self.requests.get_by_id(request_id)
            if request is None:
                raise ResourceNotFoundError("Charging request not found")
            allowed = REQUEST_TRANSITIONS.get(request.status, set())
            if target not in allowed:
                raise InvalidStateError(
                    f"Cannot transition request from {request.status.value} to {target.value}"
                )
            return await self.requests.update_status(request, target)
