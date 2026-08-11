import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, ROUND_UP, Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models.charger import ChargerStatus
from src.db.models.charging_schedule import ChargingSchedule
from src.db.models.electricity_tariff import ElectricityTariff
from src.db.models.schedule_slot import ScheduleSlot
from src.models.schemas.charging_schedule import ChargingScheduleCreate
from src.models.schemas.schedule_slot import ScheduleSlotCreate
from src.optimization.exceptions import InvalidOptimizationInputError
from src.optimization.models import (
    ChargerCandidate,
    GridLoadWindow,
    OptimizationRequest,
    OptimizationResult,
    TariffWindow,
    TimeWindow,
)
from src.optimization.optimizer import SmartChargingOptimizer
from src.repositories.charger import ChargerRepository
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.repositories.electricity_tariff import ElectricityTariffRepository
from src.repositories.grid import GridConfigRepository
from src.repositories.schedule_slot import ScheduleSlotRepository
from src.repositories.telemetry import GridTelemetryRepository
from src.services.base import ResourceNotFoundError, transaction
from src.services.charging_schedule import ChargingScheduleService

POWER_QUANTUM = Decimal("0.01")
ENERGY_QUANTUM = Decimal("0.001")
SOC_QUANTUM = Decimal("0.01")
PRICE_QUANTUM = Decimal("0.0001")
COST_QUANTUM = Decimal("0.01")
OPTIMIZATION_LOCK_KEY = 360036


@dataclass(frozen=True)
class PersistedOptimization:
    schedule: ChargingSchedule
    replayed: bool


class PostgreSQLOptimizationAdapter:
    """Đọc PostgreSQL, gọi optimizer và persist lịch trong một transaction."""

    def __init__(
        self,
        session: AsyncSession,
        optimizer: SmartChargingOptimizer | None = None,
    ) -> None:
        self.session = session
        self.optimizer = optimizer or SmartChargingOptimizer()
        self.requests = ChargingRequestRepository(session)
        self.chargers = ChargerRepository(session)
        self.schedules = ChargingScheduleRepository(session)
        self.slots = ScheduleSlotRepository(session)
        self.grid_configs = GridConfigRepository(session)
        self.grid_telemetry = GridTelemetryRepository(session)
        self.tariffs = ElectricityTariffRepository(session)

    async def optimize_and_persist(
        self,
        request_id: uuid.UUID,
        *,
        idempotency_key: str | None = None,
    ) -> ChargingSchedule:
        persisted = await self.optimize_and_persist_with_status(
            request_id, idempotency_key=idempotency_key
        )
        return persisted.schedule

    async def optimize_and_persist_with_status(
        self,
        request_id: uuid.UUID,
        *,
        idempotency_key: str | None = None,
    ) -> PersistedOptimization:
        async with transaction(self.session):
            await self._acquire_transaction_lock()
            if idempotency_key:
                existing = await self.schedules.get_by_idempotency_key(
                    request_id, idempotency_key, with_slots=True
                )
                if existing is not None:
                    return PersistedOptimization(existing, replayed=True)
            optimization_request = await self.build_optimization_request(
                request_id,
            )
            result = self.optimizer.optimize(optimization_request)
            payload = optimization_result_to_schedule_create(result)
            payload.idempotency_key = idempotency_key
            schedule = await ChargingScheduleService(self.session).create(payload)
            return PersistedOptimization(schedule, replayed=False)

    async def build_optimization_request(
        self,
        request_id: uuid.UUID,
    ) -> OptimizationRequest:
        charging_request = await self.requests.get_with_vehicle(request_id)
        if charging_request is None:
            raise ResourceNotFoundError("Charging request not found")
        grid_config = await self.grid_configs.get_active()
        if grid_config is None:
            raise InvalidOptimizationInputError("Active grid configuration is required")

        charger_models = await self.chargers.list_enabled()
        charger_candidates: list[ChargerCandidate] = []
        for charger in charger_models:
            unavailable_schedules = (
                await self.schedules.list_overlapping_for_charger(
                    charger.id,
                    charging_request.earliest_start_time,
                    charging_request.departure_time,
                    exclude_request_id=charging_request.id,
                )
            )
            charger_candidates.append(
                ChargerCandidate(
                    id=charger.id,
                    max_power_kw=charger.max_power_kw,
                    connector_type=charger.connector_type.value,
                    is_enabled=charger.is_enabled,
                    is_available=charger.status
                    in {ChargerStatus.AVAILABLE, ChargerStatus.RESERVED},
                    unavailable_windows=tuple(
                        TimeWindow(
                            schedule.planned_start_time,
                            schedule.planned_end_time,
                        )
                        for schedule in unavailable_schedules
                    ),
                )
            )

        committed_slots = await self.slots.list_committed_in_window(
            charging_request.earliest_start_time,
            charging_request.departure_time,
            exclude_request_id=charging_request.id,
        )
        latest_grid = await self.grid_telemetry.get_latest()
        base_load_kw = latest_grid.base_load_kw if latest_grid else Decimal("0")
        site_limit = grid_config.site_power_limit_kw
        if latest_grid:
            site_limit = min(site_limit, latest_grid.power_limit_kw)
        grid_windows = _build_grid_windows(
            charging_request.earliest_start_time,
            charging_request.departure_time,
            base_load_kw,
            committed_slots,
        )
        tariff_models = await self.tariffs.list_active()
        tariff_windows = _expand_tariffs(
            tariff_models,
            charging_request.earliest_start_time,
            charging_request.departure_time,
        )

        vehicle = charging_request.vehicle
        return OptimizationRequest(
            request_id=charging_request.id,
            battery_capacity_kwh=vehicle.battery_capacity_kwh,
            current_soc=charging_request.current_soc,
            target_soc=charging_request.target_soc,
            charging_efficiency=vehicle.charging_efficiency,
            vehicle_max_power_kw=vehicle.max_charging_power_kw,
            earliest_start_time=charging_request.earliest_start_time,
            departure_time=charging_request.departure_time,
            site_power_limit_kw=site_limit,
            reserved_power_kw=grid_config.reserved_power_kw,
            required_connector_types=frozenset({vehicle.connector_type.value}),
            chargers=tuple(charger_candidates),
            grid_load_windows=grid_windows,
            tariff_windows=tariff_windows,
        )

    async def _acquire_transaction_lock(self) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": OPTIMIZATION_LOCK_KEY},
        )


def optimization_result_to_schedule_create(
    result: OptimizationResult,
) -> ChargingScheduleCreate:
    ordered_slots = sorted(result.slots, key=lambda slot: slot.start)
    slots = [
        ScheduleSlotCreate(
            start_time=slot.start,
            end_time=slot.end,
            planned_power_kw=slot.planned_power_kw.quantize(
                POWER_QUANTUM, rounding=ROUND_UP
            ),
            planned_energy_kwh=slot.planned_energy_kwh.quantize(
                ENERGY_QUANTUM, rounding=ROUND_HALF_UP
            ),
            electricity_price=slot.electricity_price.quantize(
                PRICE_QUANTUM, rounding=ROUND_HALF_UP
            ),
            estimated_cost=slot.estimated_cost.quantize(
                COST_QUANTUM, rounding=ROUND_HALF_UP
            ),
            sequence_number=index,
        )
        for index, slot in enumerate(ordered_slots, start=1)
    ]
    return ChargingScheduleCreate(
        request_id=result.request_id,
        charger_id=result.charger_id,
        planned_start_time=result.planned_start_time,
        planned_end_time=result.planned_end_time,
        expected_energy_kwh=result.allocated_grid_energy_kwh.quantize(
            ENERGY_QUANTUM, rounding=ROUND_HALF_UP
        ),
        expected_final_soc=result.expected_final_soc.quantize(
            SOC_QUANTUM, rounding=ROUND_HALF_UP
        ),
        expected_cost=result.expected_cost.quantize(
            COST_QUANTUM, rounding=ROUND_HALF_UP
        ),
        optimization_method=result.method,
        optimization_reason={
            "required_grid_energy_kwh": str(result.required_grid_energy_kwh),
            "allocated_grid_energy_kwh": str(result.allocated_grid_energy_kwh),
            "slot_count": len(slots),
        },
        slots=slots,
    )


def _build_grid_windows(
    start: datetime,
    end: datetime,
    base_load_kw: Decimal,
    committed_slots: list[ScheduleSlot],
) -> tuple[GridLoadWindow, ...]:
    boundaries = {start, end}
    for slot in committed_slots:
        boundaries.add(max(start, slot.start_time))
        boundaries.add(min(end, slot.end_time))
    ordered = sorted(boundary for boundary in boundaries if start <= boundary <= end)
    windows: list[GridLoadWindow] = []
    for window_start, window_end in zip(ordered, ordered[1:]):
        committed_power = sum(
            (
                slot.planned_power_kw
                for slot in committed_slots
                if slot.start_time < window_end and slot.end_time > window_start
            ),
            start=Decimal("0"),
        )
        windows.append(
            GridLoadWindow(
                start=window_start,
                end=window_end,
                base_load_kw=base_load_kw,
                committed_ev_load_kw=committed_power,
            )
        )
    return tuple(windows)


def _expand_tariffs(
    tariffs: list[ElectricityTariff],
    start: datetime,
    end: datetime,
) -> tuple[TariffWindow, ...]:
    timezone = start.tzinfo
    if timezone is None:
        raise InvalidOptimizationInputError("Charging window must be timezone-aware")
    windows: list[TariffWindow] = []
    # Include the previous date because an overnight tariff beginning there
    # may still cover the first part of the requested window.
    current_date = start.date() - timedelta(days=1)
    while current_date <= end.date():
        for tariff in tariffs:
            if tariff.day_of_week != current_date.weekday():
                continue
            nominal_start = datetime.combine(
                current_date, tariff.start_time, tzinfo=timezone
            )
            nominal_end = datetime.combine(
                current_date, tariff.end_time, tzinfo=timezone
            )
            # Equal start/end represents a full 24-hour tariff. An earlier
            # end time represents a tariff that crosses midnight.
            if tariff.end_time <= tariff.start_time:
                nominal_end += timedelta(days=1)
            clipped_start = max(start, nominal_start, tariff.effective_from)
            clipped_end = min(
                value
                for value in (end, nominal_end, tariff.effective_to)
                if value is not None
            )
            if clipped_end > clipped_start:
                windows.append(
                    TariffWindow(
                        start=clipped_start,
                        end=clipped_end,
                        price_per_kwh=tariff.price_per_kwh,
                    )
                )
        current_date += timedelta(days=1)
    return tuple(sorted(windows, key=lambda window: window.start))
