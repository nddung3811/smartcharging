import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.charger import ChargerStatus
from src.db.models.charging_request import ChargingRequestStatus
from src.db.models.charging_schedule import ChargingScheduleStatus
from src.db.models.charging_session import ChargingSession, ChargingSessionStatus
from src.models.schemas.charging_session import (
    ChargingSessionCreate,
    ChargingSessionUpdate,
)
from src.repositories.charger import ChargerRepository
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.repositories.charging_session import ChargingSessionRepository
from src.services.base import (
    BusinessRuleError,
    ConflictError,
    InvalidStateError,
    ResourceNotFoundError,
    transaction,
    utc_now,
)

SESSION_TRANSITIONS = {
    ChargingSessionStatus.STARTING: {
        ChargingSessionStatus.CHARGING,
        ChargingSessionStatus.FAILED,
        ChargingSessionStatus.STOPPED,
    },
    ChargingSessionStatus.CHARGING: {
        ChargingSessionStatus.PAUSED,
        ChargingSessionStatus.COMPLETED,
        ChargingSessionStatus.STOPPED,
        ChargingSessionStatus.FAILED,
    },
    ChargingSessionStatus.PAUSED: {
        ChargingSessionStatus.CHARGING,
        ChargingSessionStatus.STOPPED,
        ChargingSessionStatus.FAILED,
    },
}


class ChargingSessionService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.sessions = ChargingSessionRepository(session)
        self.requests = ChargingRequestRepository(session)
        self.schedules = ChargingScheduleRepository(session)
        self.chargers = ChargerRepository(session)

    async def create(self, payload: ChargingSessionCreate) -> ChargingSession:
        async with transaction(self.session):
            request = await self.requests.get_by_id(payload.request_id)
            if request is None:
                raise ResourceNotFoundError("Charging request not found")
            if request.status not in {
                ChargingRequestStatus.SCHEDULED,
                ChargingRequestStatus.WAITING,
            }:
                raise InvalidStateError("Charging request is not ready to start")
            if request.vehicle_id != payload.vehicle_id:
                raise BusinessRuleError("Vehicle does not match charging request")
            charger = await self.chargers.get_by_id(payload.charger_id)
            if charger is None or not charger.is_enabled:
                raise ResourceNotFoundError("Enabled charger not found")
            if charger.status not in {ChargerStatus.AVAILABLE, ChargerStatus.RESERVED}:
                raise InvalidStateError("Charger is not ready to start a session")
            if await self.sessions.get_active_by_charger(payload.charger_id):
                raise ConflictError("Charger already has an active session")
            if await self.sessions.get_active_by_vehicle(payload.vehicle_id):
                raise ConflictError("Vehicle already has an active session")

            schedule = None
            if payload.schedule_id:
                schedule = await self.schedules.get_by_id(payload.schedule_id)
                if schedule is None:
                    raise ResourceNotFoundError("Charging schedule not found")
                if schedule.request_id != payload.request_id:
                    raise BusinessRuleError("Schedule does not match charging request")
                if schedule.charger_id != payload.charger_id:
                    raise BusinessRuleError("Schedule does not match charger")
                if schedule.status != ChargingScheduleStatus.CONFIRMED:
                    raise InvalidStateError("Schedule is not confirmed")

            session = await self.sessions.create(payload.model_dump())
            await self.chargers.update_operational_status(
                charger,
                status=ChargerStatus.RESERVED,
                current_power_kw=charger.current_power_kw,
                last_seen_at=charger.last_seen_at,
            )
            await self.requests.update_status(request, ChargingRequestStatus.WAITING)
            return session

    async def get(self, session_id: uuid.UUID) -> ChargingSession:
        charging_session = await self.sessions.get_by_id(session_id)
        if charging_session is None:
            raise ResourceNotFoundError("Charging session not found")
        return charging_session

    async def list_active(self) -> list[ChargingSession]:
        return await self.sessions.list_active()

    async def update(
        self,
        session_id: uuid.UUID,
        payload: ChargingSessionUpdate,
    ) -> ChargingSession:
        async with transaction(self.session):
            charging_session = await self.sessions.get_by_id(session_id)
            if charging_session is None:
                raise ResourceNotFoundError("Charging session not found")
            values = payload.model_dump(exclude_unset=True)
            target = values.get("status")
            if target and target != charging_session.status:
                allowed = SESSION_TRANSITIONS.get(charging_session.status, set())
                if target not in allowed:
                    raise InvalidStateError(
                        f"Cannot transition session from {charging_session.status.value} "
                        f"to {target.value}"
                    )
            started_at = values.get("started_at", charging_session.started_at)
            ended_at = values.get("ended_at", charging_session.ended_at)
            if ended_at and started_at and ended_at <= started_at:
                raise BusinessRuleError("ended_at must be after started_at")
            if target in {
                ChargingSessionStatus.COMPLETED,
                ChargingSessionStatus.STOPPED,
                ChargingSessionStatus.FAILED,
            } and not ended_at:
                values["ended_at"] = utc_now()
            updated = await self.sessions.update(charging_session, values)
            await self._synchronize_related_state(updated)
            return updated

    async def _synchronize_related_state(self, charging_session: ChargingSession) -> None:
        charger = await self.chargers.get_by_id(charging_session.charger_id)
        request = await self.requests.get_by_id(charging_session.request_id)
        schedule = (
            await self.schedules.get_by_id(charging_session.schedule_id)
            if charging_session.schedule_id
            else None
        )
        if charger and charging_session.current_power_kw > charger.max_power_kw:
            raise BusinessRuleError("Session power exceeds charger limit")
        if charging_session.status == ChargingSessionStatus.CHARGING:
            if charger:
                await self.chargers.update_operational_status(
                    charger,
                    status=ChargerStatus.CHARGING,
                    current_power_kw=charging_session.current_power_kw,
                    last_seen_at=charger.last_seen_at,
                )
            if request and request.status != ChargingRequestStatus.CHARGING:
                await self.requests.update_status(
                    request, ChargingRequestStatus.CHARGING
                )
            if schedule and schedule.status == ChargingScheduleStatus.CONFIRMED:
                await self.schedules.update_status(
                    schedule, ChargingScheduleStatus.ACTIVE
                )
            return
        if charging_session.status == ChargingSessionStatus.PAUSED:
            if charger:
                await self.chargers.update_operational_status(
                    charger,
                    status=ChargerStatus.RESERVED,
                    current_power_kw=charging_session.current_power_kw,
                    last_seen_at=charger.last_seen_at,
                )
            return
        if charging_session.status in {
            ChargingSessionStatus.COMPLETED,
            ChargingSessionStatus.STOPPED,
            ChargingSessionStatus.FAILED,
        }:
            if charger:
                await self.chargers.update_operational_status(
                    charger,
                    status=ChargerStatus.AVAILABLE,
                    current_power_kw=0,
                    last_seen_at=charger.last_seen_at,
                )
            if request:
                request_status = (
                    ChargingRequestStatus.COMPLETED
                    if charging_session.status == ChargingSessionStatus.COMPLETED
                    else ChargingRequestStatus.CANCELLED
                )
                await self.requests.update_status(request, request_status)
            if schedule:
                schedule_status = (
                    ChargingScheduleStatus.COMPLETED
                    if charging_session.status == ChargingSessionStatus.COMPLETED
                    else ChargingScheduleStatus.CANCELLED
                )
                await self.schedules.update_status(schedule, schedule_status)
