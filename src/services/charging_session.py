import logging
import uuid
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.connectors import ConnectorType, normalize_connector
from src.db.models.catalog import VehicleModel
from src.db.models.charger import Charger, ChargerConnector, ChargerStatus, ConnectorStatus
from src.db.models.charging_request import ChargingRequest, ChargingRequestStatus
from src.db.models.charging_schedule import ChargingScheduleStatus
from src.db.models.charging_session import ChargingSession, ChargingSessionStatus
from src.db.models.notification import NotificationType
from src.db.models.pricing import DEFAULT_IDLE_FEE_TIERS, PricingPolicy
from src.db.models.user import User, UserRole
from src.db.models.vehicle import Vehicle
from src.repositories.charger import ChargerRepository
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.repositories.charging_session import ChargingSessionRepository
from src.repositories.station import ConnectorRepository
from src.repositories.vehicle import VehicleRepository
from src.schemas.charging_session import (
    ChargingSessionUpdate,
    PlugInRequest,
    SessionTickRequest,
    UnplugRequest,
)
from src.schemas.notification import NotificationCreate
from src.services.base import (
    BusinessRuleError,
    ConflictError,
    InvalidStateError,
    ResourceNotFoundError,
    transaction,
    utc_now,
)
from src.services.billing import BillingService
from src.services.notification import NotificationService
from src.services.notification_rendering import NotificationFactBundle

logger = logging.getLogger(__name__)


def estimate_full_charge_progress(
    *,
    current_soc: Decimal,
    delta_grid_kwh: Decimal,
    battery_capacity_kwh: Decimal,
    charging_efficiency: Decimal,
) -> tuple[Decimal, Decimal]:
    """Estimate SoC without treating the requested target as a physical stop."""

    required_grid = (
        battery_capacity_kwh
        * (Decimal("100") - current_soc)
        / Decimal("100")
        / charging_efficiency
    )
    accepted_grid = min(delta_grid_kwh, max(Decimal("0"), required_grid))
    new_soc = min(
        Decimal("100"),
        current_soc
        + accepted_grid
        * charging_efficiency
        / battery_capacity_kwh
        * Decimal("100"),
    )
    return new_soc, accepted_grid


def scheduled_session_power(
    *,
    capacity: Decimal,
    requested_power: Decimal,
    scheduled_power: Decimal,
    current_soc: Decimal,
    target_soc: Decimal,
    measured_at: datetime,
    planned_end_time: datetime,
) -> Decimal:
    """Honor target slots, then keep the physically connected car charging."""

    if current_soc < target_soc and measured_at < planned_end_time:
        return min(capacity, scheduled_power)
    if requested_power <= 0:
        return capacity
    return min(capacity, requested_power)


def due_session_planned_power(schedule, moment: datetime) -> Decimal:
    """Return slot power, or catch-up power after a confirmed window was missed."""

    slot_power = sum(
        (
            slot.planned_power_kw
            for slot in schedule.slots
            if slot.start_time <= moment < slot.end_time
        ),
        start=Decimal("0"),
    )
    if slot_power > 0 or moment < schedule.planned_end_time:
        return slot_power
    return max(
        (slot.planned_power_kw for slot in schedule.slots),
        default=Decimal("0"),
    )


def activation_planned_power(
    schedule, moment: datetime, *, force_start: bool = False
) -> Decimal:
    """Use the due slot, or the schedule's safe power after a physical plug-in."""

    planned_power = due_session_planned_power(schedule, moment)
    if force_start and planned_power <= 0:
        return max(
            (slot.planned_power_kw for slot in schedule.slots),
            default=Decimal("0"),
        )
    return planned_power


class ChargingSessionService:
    """Physical plug-driven session lifecycle; operator approval is not required."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.sessions = ChargingSessionRepository(session)
        self.requests = ChargingRequestRepository(session)
        self.schedules = ChargingScheduleRepository(session)
        self.chargers = ChargerRepository(session)
        self.connectors = ConnectorRepository(session)
        self.vehicles = VehicleRepository(session)

    async def expire_missed_confirmed_schedules(self, moment: datetime) -> int:
        """Release elapsed holds without treating a durable session row as check-in."""

        schedules = await self.schedules.list_expired_holds(moment)
        for schedule in schedules:
            await self.schedules.update(
                schedule,
                {
                    "status": ChargingScheduleStatus.CANCELLED,
                    "released_at": moment,
                    "release_reason": "no_show",
                },
            )
            charging_session = await self.sessions.get_active_by_schedule(schedule.id)
            if charging_session is not None and charging_session.plugged_at is None:
                await self.sessions.update(
                    charging_session,
                    {
                        "status": ChargingSessionStatus.RELEASED,
                        "ended_at": moment,
                        "current_power_kw": Decimal("0"),
                    },
                )
            latest = await self.schedules.get_latest_for_request(schedule.request_id)
            if latest is not None and latest.id != schedule.id:
                continue
            request = await self.session.scalar(
                select(ChargingRequest)
                .where(ChargingRequest.id == schedule.request_id)
                .with_for_update()
            )
            if request is not None and request.status in {
                ChargingRequestStatus.PENDING,
                ChargingRequestStatus.SCHEDULED,
                ChargingRequestStatus.WAITING,
            }:
                await self.requests.update_status(request, ChargingRequestStatus.WAITING)
                await NotificationService(self.session).create_from_facts(
                    user_id=request.user_id,
                    bundle=NotificationFactBundle(
                        event="reservation_no_show",
                        entity_key="schedule_id",
                        entity_id=str(schedule.id),
                        notification_type=NotificationType.SCHEDULE_CHANGED,
                        title="Đã giải phóng lịch giữ chỗ",
                        fallback_content=(
                            "Bạn chưa check-in trước khi hết thời gian giữ chỗ. "
                            "Lịch đã được giải phóng; bạn có thể chủ động tìm phương án mới."
                        ),
                        facts={"release_reason": "no_show"},
                        evidence={"schedule_id": str(schedule.id)},
                    ),
                )
        return len(schedules)

    async def plug_in(
        self, connector_id: uuid.UUID, payload: PlugInRequest, actor: User
    ) -> ChargingSession:
        async with transaction(self.session):
            replay = await self.sessions.get_by_plug_event(payload.event_id)
            if replay is not None:
                if replay.vehicle_id != payload.vehicle_id:
                    raise ConflictError("Plug event already belongs to another vehicle")
                return replay
            vehicle = await self.vehicles.get_by_id_for_user(payload.vehicle_id, actor.id)
            if vehicle is None:
                raise ResourceNotFoundError("Vehicle not found")
            connector = await self.connectors.get_for_update(connector_id)
            if connector is None:
                raise ResourceNotFoundError("Connector not found")
            if connector.status != ConnectorStatus.AVAILABLE:
                raise ConflictError("Connector is already occupied")
            if await self.sessions.get_active_by_vehicle(vehicle.id):
                raise ConflictError("Vehicle already occupies a connector")
            charger = await self.session.get(Charger, connector.charger_id)
            if charger is None or not charger.is_enabled:
                raise ResourceNotFoundError("Enabled charger not found")
            start_soc = payload.start_soc if payload.start_soc is not None else vehicle.current_soc
            if start_soc is None:
                raise BusinessRuleError("start_soc is required when vehicle SoC is unknown")
            request = await self.requests.get_current_for_vehicle(vehicle.id)
            target_soc = payload.target_soc or (
                request.target_soc if request is not None else None
            )
            if target_soc is None:
                raise BusinessRuleError(
                    "target_soc is required when the vehicle has no active request"
                )
            if target_soc <= start_soc:
                raise BusinessRuleError("target_soc must be greater than start_soc")
            schedule = (
                await self.schedules.get_latest_for_request(request.id)
                if request is not None
                else None
            )
            policy = await self._active_pricing_policy(charger.station_id, payload.occurred_at)
            snapshot = {
                "policy_id": str(policy.id) if policy else None,
                "policy_version": policy.version if policy else 1,
                "energy_rate_vnd_per_kwh": str(
                    policy.energy_rate_vnd_per_kwh if policy else Decimal("3858")
                ),
                "idle_fee_tiers": policy.idle_fee_tiers if policy else DEFAULT_IDLE_FEE_TIERS,
                "idle_fee_enabled": not (
                    connector.connector_type is ConnectorType.TYPE_2
                    and connector.max_power_kw <= Decimal("11")
                ),
                "currency": policy.currency if policy else "VND",
            }
            charger_remaining, station_remaining = await self._remaining_power(
                charger, connector.id
            )
            actual_power = min(
                await self._vehicle_power_limit(vehicle, connector),
                connector.max_power_kw,
                charger_remaining,
                station_remaining,
            )
            if actual_power <= 0:
                raise BusinessRuleError("Station has no remaining charging power")
            charging_session = await self.sessions.create(
                {
                    "request_id": request.id if request else None,
                    "schedule_id": schedule.id if schedule else None,
                    "station_id": charger.station_id,
                    "charger_id": charger.id,
                    "connector_id": connector.id,
                    "vehicle_id": vehicle.id,
                    "status": ChargingSessionStatus.CHARGING,
                    "plugged_at": payload.occurred_at,
                    "started_at": payload.occurred_at,
                    "start_soc": start_soc,
                    "current_soc": start_soc,
                    "target_soc": target_soc,
                    "current_power_kw": actual_power,
                    "last_meter_value_kwh": Decimal("0"),
                    "last_meter_at": payload.occurred_at,
                    "pricing_snapshot": snapshot,
                    "plug_in_event_id": payload.event_id,
                    "session_source": payload.source,
                }
            )
            await self.connectors.update(
                connector,
                {
                    "status": ConnectorStatus.OCCUPIED,
                    "current_power_kw": actual_power,
                    "last_seen_at": payload.occurred_at,
                },
            )
            await self._refresh_charger_power(charger.id, payload.occurred_at)
            await self.vehicles.update(
                vehicle,
                {
                    "current_soc": start_soc,
                    "soc_observed_at": payload.occurred_at,
                    "soc_source": "charging_session",
                },
            )
            if request:
                await self.requests.update_status(request, ChargingRequestStatus.CHARGING)
            if schedule and schedule.status in {
                ChargingScheduleStatus.PROPOSED,
                ChargingScheduleStatus.CONFIRMED,
            }:
                await self.schedules.update_status(schedule, ChargingScheduleStatus.ACTIVE)
            await self._notify_charging_started(charging_session, vehicle.user_id)
            return charging_session

    async def create_from_schedule(
        self,
        schedule_id: uuid.UUID,
        actor: User,
        *,
        moment=None,
    ) -> ChargingSession:
        """Create a durable waiting execution row without claiming physical check-in."""

        moment = moment or utc_now()
        async with transaction(self.session):
            schedule = await self.schedules.get_with_slots(schedule_id)
            if schedule is None or schedule.status != ChargingScheduleStatus.CONFIRMED:
                raise InvalidStateError("Confirmed charging schedule not found")
            request = await self.requests.get_with_vehicle(schedule.request_id)
            if request is None or request.user_id != actor.id:
                raise ResourceNotFoundError("Charging schedule not found")
            existing = await self.sessions.get_active_by_schedule(schedule.id)
            if existing is not None:
                return existing
            connector = await self.connectors.get_for_update(schedule.connector_id)
            if connector is None or connector.status != ConnectorStatus.AVAILABLE:
                raise ConflictError("Scheduled connector is no longer available")
            charger = await self.chargers.get_by_id(schedule.charger_id)
            if charger is None or not charger.is_enabled:
                raise ResourceNotFoundError("Enabled charger not found")
            vehicle = request.vehicle
            policy = await self._active_pricing_policy(charger.station_id, moment)
            snapshot = {
                "policy_id": str(policy.id) if policy else None,
                "policy_version": policy.version if policy else 1,
                "energy_rate_vnd_per_kwh": str(
                    policy.energy_rate_vnd_per_kwh if policy else Decimal("3858")
                ),
                "idle_fee_tiers": policy.idle_fee_tiers if policy else DEFAULT_IDLE_FEE_TIERS,
                "idle_fee_enabled": not (
                    connector.connector_type is ConnectorType.TYPE_2
                    and connector.max_power_kw <= Decimal("11")
                ),
                "currency": policy.currency if policy else "VND",
            }
            charging_session = await self.sessions.create(
                {
                    "request_id": request.id,
                    "schedule_id": schedule.id,
                    "station_id": schedule.station_id,
                    "charger_id": schedule.charger_id,
                    "connector_id": schedule.connector_id,
                    "vehicle_id": vehicle.id,
                    "status": ChargingSessionStatus.STARTING,
                    "plugged_at": None,
                    "started_at": None,
                    "start_soc": request.current_soc,
                    "current_soc": request.current_soc,
                    "target_soc": schedule.expected_final_soc,
                    "current_power_kw": Decimal("0"),
                    "last_meter_value_kwh": Decimal("0"),
                    "last_meter_at": None,
                    "pricing_snapshot": snapshot,
                    "plug_in_event_id": f"reservation:{schedule.id}",
                    "session_source": "schedule_reservation",
                }
            )
            # The schedule reserves its time window in the optimizer. A session
            # row makes the accepted plan durable across reloads, but only an
            # explicit physical check-in may occupy the connector.
            await self.requests.update_status(request, ChargingRequestStatus.WAITING)
            return charging_session

    async def plug_scheduled_session(
        self, session_id: uuid.UUID, actor: User, *, moment=None
    ) -> ChargingSession:
        """Simulate the resident physically plugging a confirmed reservation."""

        moment = moment or utc_now()
        async with transaction(self.session):
            candidate = await self.sessions.get_by_id(session_id)
            if candidate is None:
                raise ResourceNotFoundError("Charging session not found")
            vehicle = await self.vehicles.get_by_id_for_user(
                candidate.vehicle_id, actor.id
            )
            if vehicle is None:
                raise ResourceNotFoundError("Charging session not found")
            if candidate.schedule_id is None:
                raise InvalidStateError("Scheduled charging session has no reservation")
            schedule = await self.schedules.get_for_update(candidate.schedule_id)
            if (
                schedule is None
                or schedule.status != ChargingScheduleStatus.CONFIRMED
                or schedule.released_at is not None
            ):
                raise InvalidStateError("Confirmed reservation is no longer available")
            if moment > schedule.hold_until:
                raise InvalidStateError(
                    "Reservation hold has expired",
                    detail_code="reservation_hold_expired",
                )
            charging_session = await self.sessions.get_for_update(session_id)
            if charging_session is None:
                raise ResourceNotFoundError("Charging session not found")
            if charging_session.plugged_at is not None:
                return charging_session
            if charging_session.status != ChargingSessionStatus.STARTING:
                raise InvalidStateError("Only a waiting scheduled session can be plugged in")
            connector = await self.connectors.get_for_update(
                charging_session.connector_id
            )
            if connector is None:
                raise ResourceNotFoundError("Connector not found")
            if connector.status != ConnectorStatus.AVAILABLE:
                raise ConflictError("Scheduled connector is already occupied")
            charging_session = await self.sessions.update(
                charging_session,
                {
                    "plugged_at": moment,
                    "plug_in_event_id": f"scheduled-checkin:{schedule.id}",
                },
            )
            await self.connectors.update(
                connector,
                {
                    "status": ConnectorStatus.PLUGGED,
                    "current_power_kw": Decimal("0"),
                    "last_seen_at": moment,
                },
            )
            await self._refresh_charger_power(connector.charger_id, moment)
            if schedule.planned_start_time <= moment:
                await self._activate_due_session(charging_session, moment)
            return charging_session

    async def activate_due_scheduled_sessions(self, moment=None) -> int:
        """Start only sessions that have a real check-in and whose slot is due."""

        moment = moment or utc_now()
        activated = 0
        async with transaction(self.session):
            for charging_session in await self.sessions.list_starting_due(moment):
                try:
                    async with self.session.begin_nested():
                        if await self._activate_due_session(charging_session, moment):
                            activated += 1
                except Exception:
                    logger.exception(
                        "Scheduled charging activation failed session_id=%s",
                        charging_session.id,
                    )
        return activated

    async def _activate_due_session(
        self,
        charging_session: ChargingSession,
        moment: datetime,
        *,
        force_start: bool = False,
    ) -> bool:
        connector = await self.connectors.get_for_update(
            charging_session.connector_id
        )
        charger = await self.chargers.get_by_id(charging_session.charger_id)
        vehicle = await self.session.get(Vehicle, charging_session.vehicle_id)
        if connector is None or charger is None or vehicle is None:
            return False
        already_plugged_here = (
            connector.status == ConnectorStatus.PLUGGED
            and charging_session.plugged_at is not None
        )
        if connector.status != ConnectorStatus.AVAILABLE and not already_plugged_here:
            logger.warning(
                "Scheduled connector is occupied; activation deferred session_id=%s",
                charging_session.id,
            )
            return False
        if charging_session.schedule_id is None:
            return False
        schedule = await self.schedules.get_with_slots(charging_session.schedule_id)
        if schedule is None or schedule.status != ChargingScheduleStatus.CONFIRMED:
            return False
        if charging_session.plugged_at is None:
            return False
        charger_remaining, station_remaining = await self._remaining_power(
            charger, connector.id
        )
        planned_power = activation_planned_power(
            schedule, moment, force_start=force_start
        )
        power = min(
            await self._vehicle_power_limit(vehicle, connector),
            connector.max_power_kw,
            charger_remaining,
            station_remaining,
            planned_power,
        )
        if power <= 0:
            return False
        await self.sessions.update(
            charging_session,
            {
                "status": ChargingSessionStatus.CHARGING,
                "started_at": moment,
                "plugged_at": charging_session.plugged_at,
                "last_meter_at": moment,
                "current_power_kw": power,
            },
        )
        await self.connectors.update(
            connector,
            {
                "status": ConnectorStatus.OCCUPIED,
                "current_power_kw": power,
                "last_seen_at": moment,
            },
        )
        if charging_session.request_id:
            request = await self.requests.get_by_id(charging_session.request_id)
            if request:
                await self.requests.update_status(
                    request, ChargingRequestStatus.CHARGING
                )
        await self.schedules.update_status(schedule, ChargingScheduleStatus.ACTIVE)
        await self.vehicles.update(
            vehicle,
            {
                "current_soc": charging_session.current_soc,
                "soc_observed_at": moment,
                "soc_source": "charging_session",
            },
        )
        await self._refresh_charger_power(charger.id, moment)
        await self._notify_charging_started(charging_session, vehicle.user_id)
        return True

    async def _notify_charging_started(
        self, charging_session: ChargingSession, user_id: uuid.UUID
    ) -> None:
        await NotificationService(self.session).create_from_facts(
            user_id=user_id,
            bundle=NotificationFactBundle(
                event="charging_started",
                entity_key="session_id",
                entity_id=str(charging_session.id),
                notification_type=NotificationType.CHARGING_STARTED,
                title="Xe đã bắt đầu sạc",
                fallback_content=(
                    f"Phiên sạc đã bắt đầu với mức pin {charging_session.current_soc}% "
                    f"và công suất {charging_session.current_power_kw} kW."
                ),
                facts={
                    "current_soc": str(charging_session.current_soc),
                    "current_power_kw": str(charging_session.current_power_kw),
                },
                evidence={"session_id": str(charging_session.id)},
            ),
        )

    async def tick(
        self, session_id: uuid.UUID, payload: SessionTickRequest, actor: User | None = None
    ) -> ChargingSession:
        async with transaction(self.session):
            charging_session = await self.sessions.get_for_update(session_id)
            if charging_session is None:
                raise ResourceNotFoundError("Charging session not found")
            if charging_session.status != ChargingSessionStatus.CHARGING:
                raise InvalidStateError("Only a charging session can receive energy telemetry")
            if charging_session.last_meter_at and payload.measured_at <= charging_session.last_meter_at:
                raise ConflictError("Telemetry timestamp must be newer than the last meter value")
            # Ownership was enforced when the physical session was opened.
            vehicle = await self.session.get(Vehicle, charging_session.vehicle_id)
            connector = await self.connectors.get_for_update(charging_session.connector_id)
            if vehicle is None or connector is None:
                raise ResourceNotFoundError("Session vehicle or connector not found")
            if actor is not None and vehicle.user_id != actor.id:
                raise ResourceNotFoundError("Charging session not found")
            elapsed = Decimal(str((payload.measured_at - charging_session.last_meter_at).total_seconds()))
            if elapsed > Decimal("300"):
                raise BusinessRuleError("Telemetry gap is too large to integrate safely")
            charger = await self.chargers.get_by_id(connector.charger_id)
            if charger is None:
                raise ResourceNotFoundError("Session charger not found")
            charger_remaining, station_remaining = await self._remaining_power(
                charger, connector.id
            )
            capacity = min(
                await self._vehicle_power_limit(vehicle, connector),
                connector.max_power_kw,
                charger_remaining,
                station_remaining,
            )
            requested_power = (
                payload.power_kw
                if payload.power_kw is not None
                else charging_session.current_power_kw
            )
            power = min(requested_power, capacity)
            current_soc = (
                charging_session.current_soc
                or charging_session.start_soc
                or Decimal("0")
            )
            if charging_session.schedule_id is not None:
                schedule = await self.schedules.get_with_slots(
                    charging_session.schedule_id
                )
                if schedule is not None:
                    starts_before_plan = (
                        charging_session.started_at is not None
                        and charging_session.started_at < schedule.planned_start_time
                    )
                    scheduled_power = self._scheduled_power(
                        schedule, payload.measured_at
                    )
                    if starts_before_plan and scheduled_power <= 0:
                        scheduled_power = max(
                            (slot.planned_power_kw for slot in schedule.slots),
                            default=Decimal("0"),
                        )
                    power = scheduled_session_power(
                        capacity=capacity,
                        requested_power=power,
                        scheduled_power=scheduled_power,
                        current_soc=current_soc,
                        target_soc=charging_session.target_soc,
                        measured_at=payload.measured_at,
                        planned_end_time=schedule.planned_end_time,
                    )
            if payload.meter_energy_kwh is not None:
                previous_meter = charging_session.last_meter_value_kwh or Decimal("0")
                if payload.meter_energy_kwh < previous_meter:
                    raise BusinessRuleError("Meter value cannot move backwards")
                delta_grid = payload.meter_energy_kwh - previous_meter
                meter_value = payload.meter_energy_kwh
                meter_supplied = True
            else:
                delta_grid = power * elapsed / Decimal("3600")
                meter_value = None
                meter_supplied = False
            if payload.measured_soc is not None:
                new_soc = payload.measured_soc
                soc_source = "measured"
            else:
                new_soc, soc_energy = estimate_full_charge_progress(
                    current_soc=current_soc,
                    delta_grid_kwh=delta_grid,
                    battery_capacity_kwh=vehicle.battery_capacity_kwh,
                    charging_efficiency=vehicle.charging_efficiency,
                )
                if not meter_supplied:
                    delta_grid = soc_energy
                soc_source = "estimated"
            if meter_value is None:
                meter_value = (
                    charging_session.last_meter_value_kwh or Decimal("0")
                ) + delta_grid
            delivered = charging_session.delivered_energy_kwh + delta_grid
            values = {
                "current_soc": new_soc.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                "delivered_energy_kwh": delivered.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
                "current_power_kw": power,
                "last_meter_value_kwh": meter_value,
                "last_meter_at": payload.measured_at,
                "soc_source": soc_source,
            }
            target_reached = (
                charging_session.target_reached_at is None
                and new_soc >= charging_session.target_soc
            )
            if target_reached:
                values["target_reached_at"] = payload.measured_at
            finished = new_soc >= Decimal("100")
            if finished:
                values.update(
                    status=ChargingSessionStatus.CHARGE_FINISHED,
                    charging_completed_at=payload.measured_at,
                    current_power_kw=Decimal("0"),
                    end_soc=values["current_soc"],
                )
            updated = await self.sessions.update(charging_session, values)
            energy_fee, idle_fee, total = BillingService.calculate(updated, payload.measured_at)
            updated = await self.sessions.update(
                updated, {"energy_fee": energy_fee, "idle_fee": idle_fee, "actual_cost": total}
            )
            await self.vehicles.update(
                vehicle,
                {
                    "current_soc": updated.current_soc,
                    "soc_observed_at": payload.measured_at,
                    "soc_source": "charging_session",
                },
            )
            if target_reached:
                await NotificationService(self.session).create_from_facts(
                    user_id=vehicle.user_id,
                    bundle=NotificationFactBundle(
                        event="target_soc_reached",
                        entity_key="session_id",
                        entity_id=str(updated.id),
                        notification_type=NotificationType.CHARGING_COMPLETED,
                        title="Xe đã đạt mức pin yêu cầu",
                        fallback_content=(
                            f"Xe đã đạt {updated.target_soc}% pin và vẫn tiếp tục sạc đến 100% "
                            "hoặc cho đến khi được rút khỏi trụ."
                        ),
                        facts={"target_soc": str(updated.target_soc), "current_soc": str(updated.current_soc)},
                        evidence={"session_id": str(updated.id)},
                    ),
                )
            if finished:
                await NotificationService(self.session).create_from_facts(
                    user_id=vehicle.user_id,
                    bundle=NotificationFactBundle(
                        event="battery_full",
                        entity_key="session_id",
                        entity_id=str(updated.id),
                        notification_type=NotificationType.CHARGING_COMPLETED,
                        title="Pin xe đã đầy 100%",
                        fallback_content=(
                            "Phiên sạc đã dừng cấp điện. Vui lòng rút đầu nối để trả trụ."
                        ),
                        facts={"current_soc": "100"},
                        evidence={"session_id": str(updated.id)},
                    ),
                )
            await self.connectors.update(
                connector,
                {
                    "status": ConnectorStatus.OCCUPIED,
                    "current_power_kw": Decimal("0") if finished else power,
                    "last_seen_at": payload.measured_at,
                },
            )
            await self._refresh_charger_power(connector.charger_id, payload.measured_at)
            return updated

    async def unplug(
        self,
        connector_id: uuid.UUID,
        payload: UnplugRequest,
        actor: User,
        *,
        expected_session_id: uuid.UUID | None = None,
    ) -> ChargingSession:
        async with transaction(self.session):
            replay = await self.sessions.get_by_unplug_event(payload.event_id)
            if replay is not None:
                return replay
            connector = await self.connectors.get_for_update(connector_id)
            if connector is None:
                raise ResourceNotFoundError("Connector not found")
            charging_session = await self.sessions.get_active_by_connector(connector_id)
            if charging_session is None:
                raise ResourceNotFoundError("Occupied charging session not found")
            if (
                expected_session_id is not None
                and charging_session.id != expected_session_id
            ):
                raise ConflictError("Connector is occupied by another session")
            vehicle = await self.vehicles.get_by_id_for_user(
                charging_session.vehicle_id, actor.id
            )
            if vehicle is None and actor.role in {UserRole.OPERATOR, UserRole.ADMIN}:
                vehicle = await self.vehicles.get_by_id(charging_session.vehicle_id)
            if vehicle is None:
                raise ResourceNotFoundError("Charging session not found")
            state_time = (
                charging_session.charging_completed_at
                or charging_session.started_at
                or charging_session.created_at
            )
            if payload.occurred_at < state_time:
                raise BusinessRuleError("Unplug timestamp is before the session state")
            energy_fee, idle_fee, total = BillingService.calculate(charging_session, payload.occurred_at)
            updated = await self.sessions.update(
                charging_session,
                {
                    "status": ChargingSessionStatus.UNPLUGGED,
                    "unplugged_at": payload.occurred_at,
                    "ended_at": payload.occurred_at,
                    "end_soc": charging_session.current_soc,
                    "current_power_kw": Decimal("0"),
                    "energy_fee": energy_fee,
                    "idle_fee": idle_fee,
                    "total_amount": total,
                    "actual_cost": total,
                    "unplug_event_id": payload.event_id,
                },
            )
            await self.connectors.update(
                connector,
                {
                    "status": ConnectorStatus.AVAILABLE,
                    "current_power_kw": Decimal("0"),
                    "last_seen_at": payload.occurred_at,
                },
            )
            await self._refresh_charger_power(connector.charger_id, payload.occurred_at)
            completed_normally = (
                charging_session.status == ChargingSessionStatus.CHARGE_FINISHED
                or (
                    charging_session.current_soc is not None
                    and charging_session.current_soc >= charging_session.target_soc
                )
            )
            terminal_request_status = (
                ChargingRequestStatus.COMPLETED
                if completed_normally
                else ChargingRequestStatus.CANCELLED
            )
            terminal_schedule_status = (
                ChargingScheduleStatus.COMPLETED
                if completed_normally
                else ChargingScheduleStatus.CANCELLED
            )
            if charging_session.request_id:
                request = await self.requests.get_by_id(charging_session.request_id)
                if request and request.status not in {
                    ChargingRequestStatus.COMPLETED,
                    ChargingRequestStatus.CANCELLED,
                    ChargingRequestStatus.INFEASIBLE,
                }:
                    await self.requests.update_status(request, terminal_request_status)
            if charging_session.schedule_id:
                schedule = await self.schedules.get_by_id(charging_session.schedule_id)
                if schedule and schedule.status in {
                    ChargingScheduleStatus.PROPOSED,
                    ChargingScheduleStatus.CONFIRMED,
                    ChargingScheduleStatus.ACTIVE,
                }:
                    await self.schedules.update_status(schedule, terminal_schedule_status)
            return updated

    async def unplug_session(
        self, session_id: uuid.UUID, payload: UnplugRequest, actor: User
    ) -> ChargingSession:
        charging_session = await self.get(session_id)
        return await self.unplug(
            charging_session.connector_id,
            payload,
            actor,
            expected_session_id=session_id,
        )

    async def get(self, session_id: uuid.UUID) -> ChargingSession:
        charging_session = await self.sessions.get_by_id(session_id)
        if charging_session is None:
            raise ResourceNotFoundError("Charging session not found")
        return charging_session

    async def list_active(self) -> list[ChargingSession]:
        return await self.sessions.list_active()

    async def list_history_for_user(
        self,
        user_id: uuid.UUID,
        *,
        offset: int = 0,
        limit: int = 100,
    ) -> list[ChargingSession]:
        return await self.sessions.list_history_for_user(
            user_id,
            offset=offset,
            limit=limit,
        )

    async def update(
        self,
        session_id: uuid.UUID,
        payload: ChargingSessionUpdate,
        *,
        actor_source: str = "operator",
    ) -> ChargingSession:
        """Remote control only; it never releases the physical connector."""
        async with transaction(self.session):
            charging_session = await self.sessions.get_for_update(session_id)
            if charging_session is None:
                raise ResourceNotFoundError("Charging session not found")
            target = payload.status
            allowed = {
                ChargingSessionStatus.CHARGING: {
                    ChargingSessionStatus.PAUSED,
                    ChargingSessionStatus.STOPPED,
                    ChargingSessionStatus.FAILED,
                },
                ChargingSessionStatus.PAUSED: {
                    ChargingSessionStatus.CHARGING,
                    ChargingSessionStatus.STOPPED,
                },
            }
            if target and target != charging_session.status:
                if target not in allowed.get(charging_session.status, set()):
                    raise InvalidStateError("Invalid remote session transition")
            values = payload.model_dump(exclude_unset=True)
            if target in {ChargingSessionStatus.PAUSED, ChargingSessionStatus.STOPPED, ChargingSessionStatus.FAILED}:
                values["current_power_kw"] = Decimal("0")
            connector = await self.connectors.get_for_update(charging_session.connector_id)
            vehicle = await self.session.get(Vehicle, charging_session.vehicle_id)
            charger = await self.chargers.get_by_id(charging_session.charger_id)
            if connector is None or vehicle is None or charger is None:
                raise ResourceNotFoundError("Session infrastructure not found")
            if target == ChargingSessionStatus.CHARGING and charging_session.current_power_kw == 0:
                charger_remaining, station_remaining = await self._remaining_power(
                    charger, connector.id
                )
                values["current_power_kw"] = min(
                    await self._vehicle_power_limit(vehicle, connector),
                    connector.max_power_kw,
                    charger_remaining,
                    station_remaining,
                )
            requested_power = values.get("current_power_kw", charging_session.current_power_kw)
            charger_remaining, station_remaining = await self._remaining_power(
                charger, connector.id
            )
            if requested_power > min(
                await self._vehicle_power_limit(vehicle, connector),
                connector.max_power_kw,
                charger_remaining,
                station_remaining,
            ):
                raise BusinessRuleError("Requested power exceeds current allocation limits")
            updated = await self.sessions.update(charging_session, values)
            await self.connectors.update(
                connector,
                {
                    "status": ConnectorStatus.OCCUPIED,
                    "current_power_kw": updated.current_power_kw,
                    "last_seen_at": utc_now(),
                },
            )
            await self._refresh_charger_power(charger.id, utc_now())
            if target in {
                ChargingSessionStatus.PAUSED,
                ChargingSessionStatus.STOPPED,
            }:
                event = f"{actor_source}_{target.value}"
                await NotificationService(self.session).create_once(
                    NotificationCreate(
                        user_id=vehicle.user_id,
                        notification_type=NotificationType.SYSTEM,
                        title=(
                            "Phiên sạc đã được tạm dừng"
                            if target == ChargingSessionStatus.PAUSED
                            else "Phiên sạc đã được dừng"
                        ),
                        content=(
                            f"{actor_source.capitalize()} đã thay đổi trạng thái phiên "
                            "vì lý do vận hành. "
                            "Bạn có thể hỏi Agent để xem chi tiết."
                        ),
                        payload={
                            "event": event,
                            "session_id": str(updated.id),
                            "actor_source": actor_source,
                        },
                    ),
                    event=event,
                    entity_key="session_id",
                    entity_id=str(updated.id),
                )
            if target in {
                ChargingSessionStatus.STOPPED,
                ChargingSessionStatus.FAILED,
            }:
                if charging_session.request_id:
                    request = await self.requests.get_by_id(
                        charging_session.request_id
                    )
                    if request and request.status not in {
                        ChargingRequestStatus.COMPLETED,
                        ChargingRequestStatus.CANCELLED,
                        ChargingRequestStatus.INFEASIBLE,
                    }:
                        await self.requests.update_status(
                            request, ChargingRequestStatus.CANCELLED
                        )
                if charging_session.schedule_id:
                    schedule = await self.schedules.get_by_id(
                        charging_session.schedule_id
                    )
                    if schedule and schedule.status in {
                        ChargingScheduleStatus.PROPOSED,
                        ChargingScheduleStatus.CONFIRMED,
                        ChargingScheduleStatus.ACTIVE,
                    }:
                        await self.schedules.update_status(
                            schedule, ChargingScheduleStatus.CANCELLED
                        )
            return updated

    async def live_total(self, session_id: uuid.UUID):
        charging_session = await self.get(session_id)
        return BillingService.calculate(charging_session, utc_now())

    async def _active_pricing_policy(self, station_id: uuid.UUID, moment):
        return await self.session.scalar(
            select(PricingPolicy)
            .where(
                PricingPolicy.is_active.is_(True),
                PricingPolicy.effective_from <= moment,
                (PricingPolicy.effective_to.is_(None) | (PricingPolicy.effective_to > moment)),
                (PricingPolicy.station_id == station_id) | PricingPolicy.station_id.is_(None),
            )
            .order_by(PricingPolicy.station_id.desc().nulls_last(), PricingPolicy.version.desc())
            .limit(1)
        )

    async def _vehicle_power_limit(
        self, vehicle: Vehicle, connector: ChargerConnector
    ) -> Decimal:
        """Return the immutable catalog AC/DC limit for this physical port."""

        model = await self.session.get(VehicleModel, vehicle.vehicle_model_id)
        if model is None:
            return vehicle.max_charging_power_kw
        connector_type = normalize_connector(connector.connector_type)
        model_connectors = {
            normalize_connector(item) for item in model.connector_types or []
        }
        if connector_type not in model_connectors:
            return Decimal("0")
        if connector_type is ConnectorType.TYPE_2:
            return Decimal(model.max_ac_power_kw or 0)
        return Decimal(model.max_dc_power_kw or 0)

    async def _refresh_charger_power(self, charger_id: uuid.UUID, measured_at) -> None:
        charger = await self.chargers.get_by_id(charger_id)
        if charger is None:
            return
        connectors = (
            await self.session.scalars(
                select(ChargerConnector).where(ChargerConnector.charger_id == charger_id)
            )
        ).all()
        power = sum((item.current_power_kw for item in connectors), start=Decimal("0"))
        occupied = any(
            item.status in {ConnectorStatus.PLUGGED, ConnectorStatus.OCCUPIED}
            for item in connectors
        )
        status = ChargerStatus.CHARGING if power > 0 else (
            ChargerStatus.RESERVED if occupied else ChargerStatus.AVAILABLE
        )
        await self.chargers.update_operational_status(
            charger, status=status, current_power_kw=min(power, charger.max_power_kw), last_seen_at=measured_at
        )

    async def _remaining_power(
        self, charger: Charger, excluded_connector_id: uuid.UUID
    ) -> tuple[Decimal, Decimal]:
        charger_used = await self.session.scalar(
            select(func.coalesce(func.sum(ChargerConnector.current_power_kw), 0)).where(
                ChargerConnector.charger_id == charger.id,
                ChargerConnector.id != excluded_connector_id,
            )
        )
        charger_remaining = max(
            Decimal("0"), charger.max_power_kw - Decimal(charger_used or 0)
        )
        return (
            charger_remaining,
            charger_remaining,
        )

    @staticmethod
    def _scheduled_power(schedule, moment) -> Decimal:
        return sum(
            (
                slot.planned_power_kw
                for slot in schedule.slots
                if slot.start_time <= moment < slot.end_time
            ),
            start=Decimal("0"),
        )
