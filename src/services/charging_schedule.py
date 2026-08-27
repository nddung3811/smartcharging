import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingSchedule, ChargingScheduleStatus
from src.models.schemas.charging_schedule import ChargingScheduleCreate
from src.repositories.charger import ChargerRepository
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.repositories.grid import GridConfigRepository
from src.repositories.schedule_slot import ScheduleSlotRepository
from src.repositories.station import ConnectorRepository, StationRepository
from src.repositories.vehicle import VehicleRepository
from src.services.base import (
    BusinessRuleError,
    ConflictError,
    InvalidStateError,
    ResourceNotFoundError,
    transaction,
)

SCHEDULE_TRANSITIONS = {
    ChargingScheduleStatus.PROPOSED: {
        ChargingScheduleStatus.CONFIRMED,
        ChargingScheduleStatus.SUPERSEDED,
        ChargingScheduleStatus.CANCELLED,
    },
    ChargingScheduleStatus.CONFIRMED: {
        ChargingScheduleStatus.ACTIVE,
        ChargingScheduleStatus.SUPERSEDED,
        ChargingScheduleStatus.CANCELLED,
    },
    ChargingScheduleStatus.ACTIVE: {
        ChargingScheduleStatus.COMPLETED,
        ChargingScheduleStatus.CANCELLED,
    },
}


class ChargingScheduleService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.schedules = ChargingScheduleRepository(session)
        self.slots = ScheduleSlotRepository(session)
        self.requests = ChargingRequestRepository(session)
        self.chargers = ChargerRepository(session)
        self.vehicles = VehicleRepository(session)
        self.grid_configs = GridConfigRepository(session)
        self.connectors = ConnectorRepository(session)
        self.stations = StationRepository(session)

    async def create(self, payload: ChargingScheduleCreate) -> ChargingSchedule:
        async with transaction(self.session):
            request = await self.requests.get_with_vehicle(payload.request_id)
            if request is None:
                raise ResourceNotFoundError(
                    "Charging request not found",
                    detail_code="charging_request_not_found",
                )
            if request.status in {
                ChargingRequestStatus.COMPLETED,
                ChargingRequestStatus.CANCELLED,
                ChargingRequestStatus.CHARGING,
            }:
                raise InvalidStateError("Charging request cannot be scheduled")

            charger = await self.chargers.get_by_id(payload.charger_id)
            if charger is None or not charger.is_enabled:
                raise ResourceNotFoundError("Enabled charger not found")
            connector = await self.connectors.get_by_id(payload.connector_id)
            if connector is None or connector.charger_id != charger.id:
                raise ResourceNotFoundError("Connector not found")
            if charger.station_id != payload.station_id:
                raise BusinessRuleError("Station does not match charger")
            if payload.planned_start_time < request.earliest_start_time:
                raise BusinessRuleError("Schedule starts before the requested window")
            if payload.planned_end_time > request.departure_time:
                raise BusinessRuleError("Schedule ends after departure time")
            if payload.expected_final_soc > request.target_soc:
                raise BusinessRuleError("Expected SOC exceeds requested target")

            latest = await self.schedules.get_latest_for_request(payload.request_id)
            overlaps = await self.schedules.list_overlapping_for_connector(
                payload.connector_id,
                payload.planned_start_time,
                payload.planned_end_time,
                exclude_schedule_id=latest.id if latest else None,
            )
            if overlaps:
                raise ConflictError("Charger already has an overlapping schedule")

            vehicle = request.vehicle
            for slot in payload.slots:
                if slot.planned_power_kw > charger.max_power_kw:
                    raise BusinessRuleError("Slot power exceeds charger limit")
                if slot.planned_power_kw > vehicle.max_charging_power_kw:
                    raise BusinessRuleError("Slot power exceeds vehicle limit")
                if slot.planned_power_kw > connector.max_power_kw:
                    raise BusinessRuleError("Slot power exceeds connector limit")

            version = await self.schedules.get_next_version(payload.request_id)
            values = payload.model_dump(exclude={"slots", "version"})
            values["version"] = version
            schedule = await self.schedules.create(values)
            for slot in payload.slots:
                await self.slots.create(
                    {"schedule_id": schedule.id, **slot.model_dump()}
                )
            if latest and latest.status in {
                ChargingScheduleStatus.PROPOSED,
                ChargingScheduleStatus.CONFIRMED,
            }:
                await self.schedules.update_status(
                    latest, ChargingScheduleStatus.SUPERSEDED
                )
            if request.status != ChargingRequestStatus.SCHEDULED:
                await self.requests.update_status(
                    request, ChargingRequestStatus.SCHEDULED
                )
            loaded = await self.schedules.get_with_slots(schedule.id)
            if loaded is None:
                raise ResourceNotFoundError("Created schedule not found")
            return loaded

    async def get(self, schedule_id: uuid.UUID) -> ChargingSchedule:
        schedule = await self.schedules.get_with_slots(schedule_id)
        if schedule is None:
            raise ResourceNotFoundError("Charging schedule not found")
        return schedule

    async def list_queue(self) -> list[ChargingSchedule]:
        await self.expire_proposals()
        return await self.schedules.list_by_statuses(
            [
                ChargingScheduleStatus.PROPOSED,
                ChargingScheduleStatus.CONFIRMED,
                ChargingScheduleStatus.ACTIVE,
            ]
        )

    async def expire_proposals(self, moment: datetime | None = None) -> int:
        """Cancel unconfirmed proposals after the configured three-minute TTL.

        The request is cancelled as well so a stale proposal cannot keep its
        vehicle unavailable for a new charging request.
        """

        from src.services.base import utc_now

        moment = moment or utc_now()
        expired = 0
        async with transaction(self.session):
            proposals = await self.schedules.list_expired_proposals(
                moment,
                ttl_seconds=settings.proposal_ttl_seconds,
            )
            for proposal in proposals:
                await self.schedules.update_status(
                    proposal, ChargingScheduleStatus.CANCELLED
                )
                request = await self.requests.get_by_id(proposal.request_id)
                if request is not None and request.status in {
                    ChargingRequestStatus.SCHEDULED,
                    ChargingRequestStatus.WAITING,
                }:
                    await self.requests.update_status(
                        request, ChargingRequestStatus.CANCELLED
                    )
                expired += 1
        return expired

    async def expire_orphaned_requests(self, moment: datetime | None = None) -> int:
        """Release expired requests that never received a usable schedule."""

        from src.services.base import utc_now

        moment = moment or utc_now()
        expired = 0
        async with transaction(self.session):
            requests = await self.requests.list_expired_without_live_schedule(moment)
            for request in requests:
                await self.requests.update_status(
                    request, ChargingRequestStatus.CANCELLED
                )
                expired += 1
        return expired

    async def transition(
        self,
        schedule_id: uuid.UUID,
        target: ChargingScheduleStatus,
    ) -> ChargingSchedule:
        async with transaction(self.session):
            schedule = await self.schedules.get_by_id(schedule_id)
            if schedule is None:
                raise ResourceNotFoundError("Charging schedule not found")
            if target not in SCHEDULE_TRANSITIONS.get(schedule.status, set()):
                raise InvalidStateError(
                    f"Cannot transition schedule from {schedule.status.value} to {target.value}"
                )
            await self.schedules.update_status(schedule, target)
            loaded = await self.schedules.get_with_slots(schedule_id)
            if loaded is None:
                raise ResourceNotFoundError("Charging schedule not found")
            return loaded
