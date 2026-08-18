from datetime import timedelta
from decimal import Decimal

from src.optimization.constraints import (
    ENERGY_TOLERANCE_KWH,
    compatible_chargers,
    effective_charging_power_kw,
    electricity_price,
    remaining_grid_power_kw,
    validate_optimization_request,
    validate_optimization_result,
)
from src.optimization.energy import (
    battery_energy_kwh,
    duration_hours,
    final_soc,
    required_grid_energy_kwh,
    slot_grid_energy_kwh,
)
from src.optimization.exceptions import InfeasibleScheduleError
from src.optimization.models import (
    CandidateSlot,
    ChargerCandidate,
    OptimizationRequest,
    OptimizationResult,
    PlannedSlot,
)


class HeuristicScheduler:
    """MVP scheduler: chọn slot rẻ nhất, ưu tiên slot sớm khi đồng giá."""

    def optimize(self, request: OptimizationRequest) -> OptimizationResult:
        validate_optimization_request(request)
        required_energy = required_grid_energy_kwh(
            battery_energy_kwh(
                request.battery_capacity_kwh,
                request.current_soc,
                request.target_soc,
            ),
            request.charging_efficiency,
        )
        candidates = compatible_chargers(request)
        if not candidates:
            raise InfeasibleScheduleError("No compatible charger is available")

        feasible_results: list[OptimizationResult] = []
        for charger in candidates:
            result = self._schedule_charger(request, charger, required_energy)
            if result is not None:
                validate_optimization_result(request, result)
                feasible_results.append(result)
        if not feasible_results:
            raise InfeasibleScheduleError(
                "Available chargers and grid capacity cannot meet the requested energy"
            )
        return min(
            feasible_results,
            key=lambda result: (
                0 if next(c for c in candidates if c.id == result.connector_id).preferred_station else 1,
                result.expected_cost,
                result.route_duration_minutes or Decimal("0"),
                result.planned_end_time,
                str(result.connector_id),
            ),
        )

    def _schedule_charger(
        self,
        request: OptimizationRequest,
        charger: ChargerCandidate,
        required_energy: Decimal,
    ) -> OptimizationResult | None:
        maximum_power = effective_charging_power_kw(request, charger)
        candidate_slots = [
            slot
            for slot in self._build_candidate_slots(request, charger)
            if charger.is_available_for(slot.start, slot.end)
            and (charger.earliest_arrival_time is None or slot.start >= charger.earliest_arrival_time)
            and slot.available_grid_power_kw > 0
        ]
        candidate_slots.sort(
            key=(
                (lambda slot: slot.start)
                if request.charge_immediately
                else (
                    lambda slot: (
                        slot.electricity_price,
                        -slot.start.timestamp(),
                    )
                )
            )
        )

        remaining_energy = required_energy
        planned_slots: list[PlannedSlot] = []
        for slot in candidate_slots:
            if remaining_energy <= ENERGY_TOLERANCE_KWH:
                remaining_energy = Decimal("0")
                break
            slot_power_limit = min(maximum_power, slot.available_grid_power_kw)
            hours = duration_hours(slot.start, slot.end)
            maximum_slot_energy = slot_power_limit * hours
            allocated_energy = min(remaining_energy, maximum_slot_energy)
            if allocated_energy <= 0:
                continue
            planned_start = slot.start
            planned_end = slot.end
            planned_power = slot_power_limit
            if allocated_energy < maximum_slot_energy:
                allocated_seconds = float(
                    allocated_energy / slot_power_limit * Decimal("3600")
                )
                if request.charge_immediately:
                    planned_end = slot.start + timedelta(seconds=allocated_seconds)
                else:
                    # Với yêu cầu có hạn nhận xe, nén slot lẻ sát cuối
                    # khoảng giá rẻ để xe bắt đầu sạc muộn nhất có thể.
                    planned_start = slot.end - timedelta(seconds=allocated_seconds)
            actual_energy = slot_grid_energy_kwh(
                planned_power, planned_start, planned_end
            )
            cost = actual_energy * slot.electricity_price
            planned_slots.append(
                PlannedSlot(
                    start=planned_start,
                    end=planned_end,
                    planned_power_kw=planned_power,
                    planned_energy_kwh=actual_energy,
                    electricity_price=slot.electricity_price,
                    estimated_cost=cost,
                )
            )
            remaining_energy -= actual_energy
            if abs(remaining_energy) <= ENERGY_TOLERANCE_KWH:
                remaining_energy = Decimal("0")

        if remaining_energy > ENERGY_TOLERANCE_KWH:
            return None

        planned_slots.sort(key=lambda slot: slot.start)
        allocated_energy = sum(
            (slot.planned_energy_kwh for slot in planned_slots),
            start=Decimal("0"),
        )
        expected_cost = sum(
            (slot.estimated_cost for slot in planned_slots),
            start=Decimal("0"),
        )
        return OptimizationResult(
            request_id=request.request_id,
            charger_id=charger.charger_id,
            station_id=charger.station_id,
            connector_id=charger.id,
            planned_start_time=planned_slots[0].start,
            planned_end_time=planned_slots[-1].end,
            required_grid_energy_kwh=required_energy,
            allocated_grid_energy_kwh=allocated_energy,
            expected_final_soc=final_soc(
                request.battery_capacity_kwh,
                request.current_soc,
                allocated_energy,
                request.charging_efficiency,
            ),
            expected_cost=expected_cost,
            slots=tuple(planned_slots),
            route_distance_km=charger.route_distance_km,
            route_duration_minutes=charger.route_duration_minutes,
            route_source=charger.route_source,
        )

    @staticmethod
    def _build_candidate_slots(
        request: OptimizationRequest,
        charger: ChargerCandidate,
    ) -> list[CandidateSlot]:
        slots: list[CandidateSlot] = []
        slot_delta = timedelta(minutes=request.slot_minutes)
        boundaries = sorted(
            {
                boundary
                for window in (
                    *request.grid_load_windows,
                    *request.charger_load_windows,
                    *request.tariff_windows,
                )
                for boundary in (window.start, window.end)
                if request.earliest_start_time < boundary < request.departure_time
            }
        )
        start = request.earliest_start_time
        while start < request.departure_time:
            end = min(start + slot_delta, request.departure_time)
            next_boundary = next(
                (boundary for boundary in boundaries if start < boundary < end),
                None,
            )
            if next_boundary is not None:
                end = next_boundary
            slots.append(
                CandidateSlot(
                    start=start,
                    end=end,
                    available_grid_power_kw=remaining_grid_power_kw(
                        request, charger, start, end
                    ),
                    electricity_price=electricity_price(request, start, end),
                )
            )
            start = end
        return slots
