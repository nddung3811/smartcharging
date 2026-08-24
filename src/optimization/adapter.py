import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, ROUND_UP, Decimal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.db.models.charger import Charger, ChargerConnector, ChargerStatus, ConnectorStatus
from src.db.models.charging_schedule import ChargingSchedule, ChargingScheduleStatus
from src.db.models.schedule_slot import ScheduleSlot
from src.db.models.station import ChargingStation, StationStatus
from src.models.schemas.charging_schedule import ChargingScheduleCreate
from src.models.schemas.schedule_slot import ScheduleSlotCreate
from src.optimization.exceptions import OptimizationError
from src.optimization.factory import build_optimizer
from src.optimization.models import (
    ChargerCandidate,
    ChargerLoadWindow,
    GridLoadWindow,
    OptimizationRequest,
    OptimizationResult,
    StationCapacity,
    StationOccupancy,
    TimeWindow,
)
from src.optimization.optimizer import SmartChargingOptimizer
from src.optimization.tariffs import PEAK_RATE, USER_ENERGY_RATE, business_tariff_windows
from src.repositories.charger import ChargerRepository
from src.repositories.charging_request import ChargingRequestRepository
from src.repositories.charging_schedule import ChargingScheduleRepository
from src.repositories.schedule_slot import ScheduleSlotRepository
from src.services.base import ResourceNotFoundError, transaction, utc_now
from src.services.charging_schedule import ChargingScheduleService
from src.services.routing import RoutingService, haversine_km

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
        self.optimizer = optimizer or build_optimizer()
        self.requests = ChargingRequestRepository(session)
        self.chargers = ChargerRepository(session)
        self.schedules = ChargingScheduleRepository(session)
        self.slots = ScheduleSlotRepository(session)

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
        station_id: uuid.UUID | None = None,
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
                request_id, station_id=station_id,
            )
            result = self.optimizer.optimize(optimization_request)
            recommendations = self._recommendations(optimization_request)
            station_names = {
                item.id: item.name
                for item in (
                    candidate.charger.station
                    for candidate in await self._connector_models()
                )
            }
            payload = optimization_result_to_schedule_create(
                result,
                recommendations=recommendations,
                station_names=station_names,
                charge_immediately=optimization_request.charge_immediately,
            )
            payload.idempotency_key = idempotency_key
            schedule = await ChargingScheduleService(self.session).create(payload)
            return PersistedOptimization(schedule, replayed=False)

    async def build_optimization_request(
        self,
        request_id: uuid.UUID,
        *,
        station_id: uuid.UUID | None = None,
    ) -> OptimizationRequest:
        charging_request = await self.requests.get_with_vehicle(request_id)
        if charging_request is None:
            raise ResourceNotFoundError("Charging request not found")
        planning_start = max(charging_request.earliest_start_time, utc_now())
        connector_models = await self._connector_models()
        if station_id is not None:
            connector_models = [
                item for item in connector_models if item.charger.station_id == station_id
            ]
        stations = {item.charger.station_id: item.charger.station for item in connector_models}
        route_by_station: dict[uuid.UUID, object] = {}
        if (
            charging_request.origin_latitude is not None
            and charging_request.origin_longitude is not None
        ):
            origin = (charging_request.origin_latitude, charging_request.origin_longitude)
            eligible_stations = [
                station
                for station in stations.values()
                if haversine_km(
                    origin[0], origin[1], station.latitude, station.longitude
                ) <= charging_request.max_search_radius_km
            ]
            routes = await RoutingService().matrix(
                origin, [(item.latitude, item.longitude) for item in eligible_stations]
            )
            route_by_station = {
                station.id: route
                for station, route in zip(eligible_stations, routes, strict=True)
            }
            connector_models = [
                item for item in connector_models if item.charger.station_id in route_by_station
            ]
        charger_candidates: list[ChargerCandidate] = []
        for connector in connector_models:
            charger = connector.charger
            station = charger.station
            unavailable_schedules = (
                await self.schedules.list_overlapping_for_connector(
                    connector.id,
                    planning_start,
                    charging_request.departure_time,
                    exclude_request_id=charging_request.id,
                )
            )
            charger_candidates.append(
                ChargerCandidate(
                    id=connector.id,
                    charger_id=charger.id,
                    station_id=station.id,
                    max_power_kw=min(connector.max_power_kw, charger.max_power_kw),
                    connector_type=connector.connector_type.value,
                    is_enabled=charger.is_enabled,
                    is_available=connector.status == ConnectorStatus.AVAILABLE
                    and charger.status in {ChargerStatus.AVAILABLE, ChargerStatus.RESERVED},
                    unavailable_windows=tuple(
                        TimeWindow(
                            schedule.planned_start_time,
                            schedule.planned_end_time,
                        )
                        for schedule in unavailable_schedules
                    ),
                    # Station grid/reserved limits are intentionally disabled in
                    # this phase. Charger/connector/vehicle limits still apply.
                    station_power_limit_kw=charger.max_power_kw,
                    station_reserved_power_kw=Decimal("0"),
                    charger_power_limit_kw=charger.max_power_kw,
                    route_distance_km=(route_by_station.get(station.id).distance_km if station.id in route_by_station else None),
                    route_duration_minutes=(route_by_station.get(station.id).duration_minutes if station.id in route_by_station else None),
                    route_source=(route_by_station.get(station.id).source if station.id in route_by_station else None),
                    preferred_station=charging_request.preferred_station_id == station.id,
                    earliest_arrival_time=(
                        None
                        if charging_request.charge_immediately
                        else planning_start
                        + timedelta(
                            minutes=float(
                                route_by_station[station.id].duration_minutes
                            )
                        )
                        if station.id in route_by_station
                        else None
                    ),
                )
            )

        charger_windows_list: list[ChargerLoadWindow] = []
        for charger_id in {candidate.charger_id for candidate in charger_candidates}:
            committed_slots = await self.slots.list_committed_in_window(
                planning_start,
                charging_request.departure_time,
                exclude_request_id=charging_request.id,
                charger_id=charger_id,
            )
            charger_windows_list.extend(
                _build_charger_windows(
                    planning_start,
                    charging_request.departure_time,
                    charger_id,
                    committed_slots,
                )
            )
        site_limit = max(
            (candidate.station_power_limit_kw for candidate in charger_candidates),
            default=Decimal("1"),
        )

        connector_index = {
            connector.id: connector for connector in connector_models
        }
        station_ids = {candidate.station_id for candidate in charger_candidates}
        station_capacities = tuple(
            StationCapacity(
                station_id=station.id,
                site_power_cap_kw=station.grid_power_limit_kw,
                reserved_power_kw=station.reserved_power_kw,
            )
            for station_id, station in stations.items()
            if station_id in station_ids
        )
        station_occupancy = await self._station_occupancy(
            planning_start,
            charging_request.departure_time,
            station_ids=station_ids,
            exclude_request_id=charging_request.id,
            connector_index=connector_index,
        )

        vehicle = charging_request.vehicle
        return OptimizationRequest(
            request_id=charging_request.id,
            battery_capacity_kwh=vehicle.battery_capacity_kwh,
            current_soc=charging_request.current_soc,
            target_soc=charging_request.target_soc,
            charging_efficiency=vehicle.charging_efficiency,
            vehicle_max_power_kw=vehicle.max_charging_power_kw,
            earliest_start_time=planning_start,
            departure_time=charging_request.departure_time,
            site_power_limit_kw=site_limit,
            reserved_power_kw=Decimal("0"),
            required_connector_types=frozenset({vehicle.connector_type.value}),
            chargers=tuple(charger_candidates),
            grid_load_windows=(),
            charger_load_windows=tuple(charger_windows_list),
            tariff_windows=business_tariff_windows(
                planning_start,
                charging_request.departure_time,
            ),
            default_price_per_kwh=None,
            charge_immediately=charging_request.charge_immediately,
            station_capacities=station_capacities,
            station_occupancy=station_occupancy,
        )

    async def _station_occupancy(
        self,
        window_start: datetime,
        window_end: datetime,
        *,
        station_ids: set[uuid.UUID],
        exclude_request_id: uuid.UUID,
        connector_index: dict[uuid.UUID, ChargerConnector],
    ) -> tuple[StationOccupancy, ...]:
        """Gom lịch đã cam kết tại các trạm ứng viên thành phiên chiếm chỗ.

        Chỉ lấy lịch ``confirmed``/``active`` chồng lấn cửa sổ quy hoạch. Năng
        lượng còn lại được cộng từ các slot nằm trong cửa sổ, nên phần đã sạc
        xong trước ``window_start`` không bị tính hai lần.
        """

        if not station_ids:
            return ()
        result = await self.session.scalars(
            select(ChargingSchedule)
            .where(
                ChargingSchedule.station_id.in_(station_ids),
                ChargingSchedule.request_id != exclude_request_id,
                ChargingSchedule.status.in_(
                    [ChargingScheduleStatus.CONFIRMED, ChargingScheduleStatus.ACTIVE]
                ),
                ChargingSchedule.planned_start_time < window_end,
                ChargingSchedule.planned_end_time > window_start,
            )
            .options(selectinload(ChargingSchedule.slots))
        )
        occupancy: list[StationOccupancy] = []
        for schedule in result.all():
            connector = connector_index.get(schedule.connector_id)
            if connector is None:
                continue
            relevant = [
                slot
                for slot in schedule.slots
                if slot.start_time < window_end and slot.end_time > window_start
            ]
            if not relevant:
                continue
            remaining = sum(
                (slot.planned_energy_kwh for slot in relevant), Decimal("0")
            )
            if remaining <= 0:
                continue
            peak = max(slot.planned_power_kw for slot in relevant)
            if peak <= 0:
                continue
            occupancy.append(
                StationOccupancy(
                    request_id=schedule.request_id,
                    station_id=schedule.station_id,
                    charger_id=schedule.charger_id,
                    connector_id=schedule.connector_id,
                    connector_type=connector.connector_type.value,
                    start=max(min(slot.start_time for slot in relevant), window_start),
                    end=max(slot.end_time for slot in relevant),
                    remaining_energy_kwh=remaining,
                    max_power_kw=min(peak, connector.max_power_kw),
                    is_charging_now=(
                        schedule.status == ChargingScheduleStatus.ACTIVE
                        and schedule.planned_start_time <= window_start
                    ),
                )
            )
        return tuple(occupancy)

    async def _connector_models(self) -> list[ChargerConnector]:
        result = await self.session.scalars(
            select(ChargerConnector)
            .join(Charger, Charger.id == ChargerConnector.charger_id)
            .join(ChargingStation, ChargingStation.id == Charger.station_id)
            .where(
                Charger.is_enabled.is_(True),
                ChargingStation.status == StationStatus.ACTIVE,
            )
            .options(
                selectinload(ChargerConnector.charger).selectinload(Charger.station)
            )
        )
        return list(result.all())

    def _recommendations(self, request: OptimizationRequest) -> list[OptimizationResult]:
        results: list[OptimizationResult] = []
        preferred_station_ids = {
            candidate.station_id for candidate in request.chargers if candidate.preferred_station
        }
        station_ids = dict.fromkeys(candidate.station_id for candidate in request.chargers)
        for candidate_station_id in station_ids:
            station_request = replace(
                request,
                chargers=tuple(
                    item
                    for item in request.chargers
                    if item.station_id == candidate_station_id
                ),
            )
            try:
                results.append(self.optimizer.optimize(station_request))
            except OptimizationError:
                continue
        ordered = sorted(
            results,
            key=lambda item: (
                0 if item.station_id in preferred_station_ids else 1,
                item.route_duration_minutes
                if item.route_duration_minutes is not None
                else Decimal("Infinity"),
                item.route_distance_km
                if item.route_distance_km is not None
                else Decimal("Infinity"),
                item.planned_end_time,
                item.expected_cost,
                -max(slot.planned_power_kw for slot in item.slots),
            ),
        )
        # A station explicitly selected in chat or saved as the resident's
        # preference is the only recommendation when it can satisfy the
        # request. Fall back to alternatives only when it is not feasible.
        preferred_results = [
            item for item in ordered if item.station_id in preferred_station_ids
        ]
        return preferred_results or ordered

    async def _acquire_transaction_lock(self) -> None:
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": OPTIMIZATION_LOCK_KEY},
        )


def optimization_result_to_schedule_create(
    result: OptimizationResult,
    *,
    recommendations: list[OptimizationResult] | None = None,
    station_names: dict[uuid.UUID, str] | None = None,
    charge_immediately: bool = False,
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
        station_id=result.station_id,
        connector_id=result.connector_id,
        route_distance_km=result.route_distance_km,
        route_duration_minutes=result.route_duration_minutes,
        route_source=result.route_source,
        planned_start_time=result.planned_start_time,
        planned_end_time=result.planned_end_time,
        expected_energy_kwh=result.allocated_grid_energy_kwh.quantize(
            ENERGY_QUANTUM, rounding=ROUND_HALF_UP
        ),
        expected_final_soc=result.expected_final_soc.quantize(
            SOC_QUANTUM, rounding=ROUND_HALF_UP
        ),
        expected_cost=(result.allocated_grid_energy_kwh * USER_ENERGY_RATE).quantize(
            COST_QUANTUM, rounding=ROUND_HALF_UP
        ),
        optimization_method=result.method,
        optimization_reason={
            "required_grid_energy_kwh": str(result.required_grid_energy_kwh),
            "allocated_grid_energy_kwh": str(result.allocated_grid_energy_kwh),
            "slot_count": len(slots),
            "operator_energy_cost": str(result.expected_cost.quantize(COST_QUANTUM)),
            "user_energy_fee": str(
                (result.allocated_grid_energy_kwh * USER_ENERGY_RATE).quantize(COST_QUANTUM)
            ),
            "operator_savings_vs_peak": str(
                (
                    result.allocated_grid_energy_kwh * PEAK_RATE - result.expected_cost
                ).quantize(COST_QUANTUM)
            ),
            "tariff_strategy": "immediate" if charge_immediately else "cheapest_feasible_slots",
            "station_recommendations": [
                {
                    "suitability_rank": rank,
                    "station_id": str(item.station_id),
                    "station_name": (station_names or {}).get(item.station_id, "Trạm sạc"),
                    "connector_id": str(item.connector_id),
                    "route_distance_km": str(item.route_distance_km) if item.route_distance_km is not None else None,
                    "route_duration_minutes": str(item.route_duration_minutes) if item.route_duration_minutes is not None else None,
                    "planned_start_time": item.planned_start_time.isoformat(),
                    "planned_end_time": item.planned_end_time.isoformat(),
                    "operator_energy_cost": str(item.expected_cost.quantize(COST_QUANTUM)),
                    "max_planned_power_kw": str(
                        max(slot.planned_power_kw for slot in item.slots).quantize(POWER_QUANTUM)
                    ),
                    "user_energy_fee": str(
                        (item.allocated_grid_energy_kwh * USER_ENERGY_RATE).quantize(COST_QUANTUM)
                    ),
                }
                for rank, item in enumerate((recommendations or []), start=1)
            ],
        },
        slots=slots,
    )


def _build_grid_windows(
    start: datetime,
    end: datetime,
    base_load_kw: Decimal,
    committed_slots: list[ScheduleSlot],
    station_id: uuid.UUID | None = None,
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
                station_id=station_id,
            )
        )
    return tuple(windows)


def _build_charger_windows(
    start: datetime,
    end: datetime,
    charger_id: uuid.UUID,
    committed_slots: list[ScheduleSlot],
) -> tuple[ChargerLoadWindow, ...]:
    boundaries = {start, end}
    for slot in committed_slots:
        boundaries.add(max(start, slot.start_time))
        boundaries.add(min(end, slot.end_time))
    ordered = sorted(boundary for boundary in boundaries if start <= boundary <= end)
    return tuple(
        ChargerLoadWindow(
            start=window_start,
            end=window_end,
            charger_id=charger_id,
            committed_power_kw=sum(
                (
                    slot.planned_power_kw
                    for slot in committed_slots
                    if slot.start_time < window_end and slot.end_time > window_start
                ),
                start=Decimal("0"),
            ),
        )
        for window_start, window_end in zip(ordered, ordered[1:])
    )
