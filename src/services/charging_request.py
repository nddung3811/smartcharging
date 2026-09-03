import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.vehicle_capabilities import serialize_connector_capabilities
from src.db.models.charging_request import ChargingRequest, ChargingRequestStatus
from src.db.models.charging_schedule import ChargingScheduleStatus
from src.db.models.charging_session import ChargingSessionStatus
from src.db.models.station import ChargingStation, StationStatus
from src.integrations.connectors import build_verified_capability_snapshot
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.repositories.charging_session import ChargingSessionRepository
from src.repositories.vehicle import VehicleRepository
from src.schemas.charging_request import (
    ChargingRequestCreate,
    ChargingRequestUpdate,
)
from src.services.base import (
    BusinessRuleError,
    ConflictError,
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
        self.schedules = ChargingScheduleRepository(session)
        self.sessions = ChargingSessionRepository(session)

    async def create(
        self,
        user_id: uuid.UUID,
        payload: ChargingRequestCreate,
        *,
        idempotency_key: str | None = None,
    ) -> ChargingRequest:
        async with transaction(self.session):
            if idempotency_key:
                replay = await self.requests.get_by_idempotency_key(
                    user_id,
                    idempotency_key,
                )
                if replay is not None:
                    return replay
            vehicle = await self.vehicles.get_by_id_for_user_for_update(
                payload.vehicle_id, user_id
            )
            if vehicle is None or not vehicle.is_active:
                raise ResourceNotFoundError("Active vehicle not found")
            # A concurrent request with the same key may have committed while
            # this transaction was waiting for the per-vehicle lock.
            if idempotency_key:
                replay = await self.requests.get_by_idempotency_key(
                    user_id,
                    idempotency_key,
                )
                if replay is not None:
                    return replay
            departure_time = payload.departure_time
            if payload.charge_immediately and departure_time is None:
                departure_time = utc_now() + timedelta(hours=24)
            if departure_time is None or departure_time <= utc_now():
                raise BusinessRuleError(
                    "departure_time must be in the future",
                    detail_code="departure_time_not_future",
                )
            if payload.preferred_station_id is not None:
                station = await self.session.get(
                    ChargingStation, payload.preferred_station_id
                )
                if station is None or station.status != StationStatus.ACTIVE:
                    raise ResourceNotFoundError("Preferred active station not found")

            soc_delta = (payload.target_soc - payload.current_soc) / Decimal("100")
            required_energy = (
                soc_delta * vehicle.battery_capacity_kwh / vehicle.charging_efficiency
            ).quantize(Decimal("0.001"))
            values = payload.model_dump()
            values.update(
                user_id=user_id,
                required_energy_kwh=required_energy,
                connector_capabilities=serialize_connector_capabilities(
                    build_verified_capability_snapshot(
                        vehicle.vehicle_model.connector_types,
                        max_ac_power_kw=vehicle.vehicle_model.max_ac_power_kw,
                        max_dc_power_kw=vehicle.vehicle_model.max_dc_power_kw,
                    )
                ),
                departure_time=departure_time,
                idempotency_key=idempotency_key,
            )
            # Lock drafts before checking real reservations. If an optimizer is
            # concurrently promoting a draft, either its transition becomes
            # visible to the blocking query or it waits and observes CANCELLED.
            pending_requests = await self.requests.list_pending_for_vehicle(
                vehicle.id
            )
            blocking_request = await self.requests.get_blocking_for_new_request(
                vehicle.id
            )
            if blocking_request is not None:
                raise ConflictError(
                    "Xe này đã có một yêu cầu sạc đang hoạt động. "
                    "Hãy cập nhật hoặc hủy yêu cầu hiện tại trước khi tạo yêu cầu mới."
                )
            # PENDING only means the request has not produced a reservation.
            # A new create supersedes every such draft for this vehicle. Keep
            # the rows as CANCELLED for audit/history instead of hard-deleting
            # them, then create the replacement in the same transaction.
            for pending_request in pending_requests:
                await self.requests.update_status(
                    pending_request,
                    ChargingRequestStatus.CANCELLED,
                )
            return await self.requests.create(values)

    async def get_for_user(
        self,
        request_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> ChargingRequest:
        request = await self.requests.get_by_id_for_user(request_id, user_id)
        if request is None:
            raise ResourceNotFoundError(
                "Charging request not found",
                detail_code="charging_request_not_found",
            )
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
        *,
        approval_granted: bool = False,
    ) -> ChargingRequest:
        async with transaction(self.session):
            request = await self.requests.get_by_id_for_user(request_id, user_id)
            if request is None:
                raise ResourceNotFoundError(
                    "Charging request not found",
                    detail_code="charging_request_not_found",
                )
            editable_statuses = {
                ChargingRequestStatus.PENDING,
                ChargingRequestStatus.SCHEDULED,
                ChargingRequestStatus.WAITING,
            }
            if approval_granted:
                editable_statuses.add(ChargingRequestStatus.CHARGING)
            if request.status not in editable_statuses:
                raise InvalidStateError(
                    "Charging request can no longer be edited",
                    detail_code="charging_request_not_editable",
                )

            values = payload.model_dump(exclude_unset=True)
            if not values:
                raise BusinessRuleError("At least one request field must be updated")
            target_soc = values.get("target_soc", request.target_soc)
            start_time = values.get("earliest_start_time", request.earliest_start_time)
            departure_time = values.get("departure_time", request.departure_time)
            if target_soc <= request.current_soc:
                raise BusinessRuleError(
                    "target_soc must exceed current_soc",
                    detail_code="target_soc_not_above_current",
                )
            if departure_time <= start_time:
                raise BusinessRuleError(
                    "Invalid charging window",
                    detail_code="charging_window_invalid",
                )
            if departure_time <= utc_now():
                raise BusinessRuleError(
                    "departure_time must be in the future",
                    detail_code="departure_time_not_future",
                )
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
            latest = await self.schedules.get_latest_for_request(request.id)
            if latest is not None and latest.status in {
                ChargingScheduleStatus.PROPOSED,
                ChargingScheduleStatus.CONFIRMED,
            }:
                active_session = await self.sessions.get_active_by_schedule(latest.id)
                if active_session is not None and not approval_granted:
                    raise InvalidStateError(
                        "Confirmed request requires approval before it can be updated"
                    )
                await self.schedules.update_status(
                    latest, ChargingScheduleStatus.SUPERSEDED
                )
            if request.status in {
                ChargingRequestStatus.SCHEDULED,
                ChargingRequestStatus.WAITING,
            }:
                values["status"] = ChargingRequestStatus.WAITING
            return await self.requests.update(request, values)

    async def transition(
        self,
        request_id: uuid.UUID,
        target: ChargingRequestStatus,
    ) -> ChargingRequest:
        async with transaction(self.session):
            request = await self.requests.get_by_id(request_id)
            if request is None:
                raise ResourceNotFoundError(
                    "Charging request not found",
                    detail_code="charging_request_not_found",
                )
            allowed = REQUEST_TRANSITIONS.get(request.status, set())
            if target not in allowed:
                raise InvalidStateError(
                    f"Cannot transition request from {request.status.value} to {target.value}"
                )
            return await self.requests.update_status(request, target)

    async def cancel(
        self,
        request_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> ChargingRequest:
        """Cancel one request and retire its non-physical reservation atomically."""

        async with transaction(self.session):
            request = await self.requests.get_by_id_for_user(request_id, user_id)
            if request is None:
                raise ResourceNotFoundError(
                    "Charging request not found",
                    detail_code="charging_request_not_found",
                )
            if request.status in {
                ChargingRequestStatus.COMPLETED,
                ChargingRequestStatus.CANCELLED,
                ChargingRequestStatus.INFEASIBLE,
            }:
                raise InvalidStateError(
                    "Charging request can no longer be cancelled",
                    detail_code="charging_request_not_cancellable",
                )

            active_session = await self.sessions.get_active_by_request(request.id)
            if (
                active_session is not None
                and active_session.status != ChargingSessionStatus.STARTING
            ):
                raise InvalidStateError(
                    "An active physical session requires approval before cancellation"
                )

            now = utc_now()
            if active_session is not None:
                await self.sessions.update(
                    active_session,
                    {
                        "status": ChargingSessionStatus.UNPLUGGED,
                        "current_power_kw": Decimal("0"),
                        "ended_at": now,
                        "unplugged_at": now,
                        "unplug_event_id": f"cancel:{request.id}",
                    },
                )

            latest = await self.schedules.get_latest_for_request(request.id)
            if latest is not None and latest.status in {
                ChargingScheduleStatus.PROPOSED,
                ChargingScheduleStatus.CONFIRMED,
                ChargingScheduleStatus.ACTIVE,
            }:
                await self.schedules.update_status(
                    latest, ChargingScheduleStatus.CANCELLED
                )
            return await self.requests.update_status(
                request, ChargingRequestStatus.CANCELLED
            )
