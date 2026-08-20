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
    CandidateInterval,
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
                "Available chargers cannot deliver any energy before the deadline"
            )

        candidate_by_connector = {candidate.id: candidate for candidate in candidates}
        if request.deadline_urgent:
            # A nominally faster port may have no usable time before arrival.
            # Select the highest power among ports that can actually deliver
            # energy, then compare completion within that power tier.
            highest_feasible_power = max(
                effective_charging_power_kw(
                    request, candidate_by_connector[result.connector_id]
                )
                for result in feasible_results
            )
            feasible_results = [
                result
                for result in feasible_results
                if effective_charging_power_kw(
                    request, candidate_by_connector[result.connector_id]
                )
                == highest_feasible_power
            ]

        full_results = [
            result for result in feasible_results if not result.is_partial_fulfillment
        ]
        selectable = full_results or feasible_results

        if request.deadline_urgent or not full_results:
            # When the target is impossible, maximize useful energy first. A
            # nearby/cheap but slower port must never beat a higher final SoC.
            return min(
                selectable,
                key=lambda result: (
                    -result.allocated_grid_energy_kwh,
                    -effective_charging_power_kw(
                        request, candidate_by_connector[result.connector_id]
                    ),
                    result.route_duration_minutes or Decimal("Infinity"),
                    result.expected_cost,
                    str(result.connector_id),
                ),
            )

        return min(
            selectable,
            key=lambda result: (
                0
                if candidate_by_connector[result.connector_id].preferred_station
                else 1,
                result.expected_cost,
                result.route_duration_minutes or Decimal("Infinity"),
                # Flexible requests deliberately prefer the smallest port that
                # still meets the commitment, preserving fast chargers.
                effective_charging_power_kw(
                    request, candidate_by_connector[result.connector_id]
                ),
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
        candidate_intervals: list[CandidateInterval] = []
        for interval in self._build_candidate_intervals(request, charger):
            # A resident can arrive between two operational boundaries. Keep
            # the usable tail so charging begins at the actual arrival time.
            usable_start = max(
                interval.start,
                charger.earliest_arrival_time or interval.start,
            )
            if usable_start >= interval.end:
                continue
            usable_interval = CandidateInterval(
                start=usable_start,
                end=interval.end,
                available_grid_power_kw=interval.available_grid_power_kw,
                electricity_price=interval.electricity_price,
            )
            if (
                charger.is_available_for(usable_interval.start, usable_interval.end)
                and usable_interval.available_grid_power_kw > 0
            ):
                candidate_intervals.append(usable_interval)

        starts_as_soon_as_possible = (
            request.charge_immediately or request.deadline_urgent
        )
        candidate_intervals.sort(
            key=(
                (lambda interval: interval.start)
                if starts_as_soon_as_possible
                else (
                    lambda interval: (
                        interval.electricity_price,
                        -interval.start.timestamp(),
                    )
                )
            )
        )

        remaining_energy = required_energy
        planned_slots: list[PlannedSlot] = []
        for interval in candidate_intervals:
            if remaining_energy <= ENERGY_TOLERANCE_KWH:
                remaining_energy = Decimal("0")
                break
            interval_power_limit = min(
                maximum_power, interval.available_grid_power_kw
            )
            hours = duration_hours(interval.start, interval.end)
            maximum_interval_energy = interval_power_limit * hours
            allocated_energy = min(remaining_energy, maximum_interval_energy)
            if allocated_energy <= 0:
                continue
            planned_start = interval.start
            planned_end = interval.end
            planned_power = interval_power_limit
            if allocated_energy < maximum_interval_energy:
                allocated_seconds = float(
                    allocated_energy / interval_power_limit * Decimal("3600")
                )
                if starts_as_soon_as_possible:
                    planned_end = interval.start + timedelta(
                        seconds=allocated_seconds
                    )
                else:
                    # Với yêu cầu linh hoạt, dùng phần cuối khoảng giá rẻ để
                    # xe bắt đầu sạc muộn nhất mà vẫn đáp ứng deadline.
                    planned_start = interval.end - timedelta(
                        seconds=allocated_seconds
                    )
            actual_energy = slot_grid_energy_kwh(
                planned_power, planned_start, planned_end
            )
            cost = actual_energy * interval.electricity_price
            planned_slots.append(
                PlannedSlot(
                    start=planned_start,
                    end=planned_end,
                    planned_power_kw=planned_power,
                    planned_energy_kwh=actual_energy,
                    electricity_price=interval.electricity_price,
                    estimated_cost=cost,
                )
            )
            remaining_energy -= actual_energy
            if abs(remaining_energy) <= ENERGY_TOLERANCE_KWH:
                remaining_energy = Decimal("0")

        if not planned_slots:
            return None

        is_partial = remaining_energy > ENERGY_TOLERANCE_KWH
        if is_partial and not request.allow_partial_fulfillment:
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
            # For deadline-based reservations this is the resident's pickup
            # commitment. Energy slots may finish earlier, but the reservation
            # and user-facing schedule end exactly at the requested deadline.
            planned_end_time=(
                planned_slots[-1].end
                if request.charge_immediately
                else request.departure_time
            ),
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
            is_partial_fulfillment=is_partial,
        )

    @staticmethod
    def _build_candidate_intervals(
        request: OptimizationRequest,
        charger: ChargerCandidate,
    ) -> list[CandidateInterval]:
        # Split only where an input affecting feasibility, power or price
        # changes. There is no fixed time step.
        boundaries = {
            request.earliest_start_time,
            request.departure_time,
        }
        for window in (
            *request.grid_load_windows,
            *request.charger_load_windows,
            *request.tariff_windows,
            *charger.unavailable_windows,
        ):
            for boundary in (window.start, window.end):
                if request.earliest_start_time < boundary < request.departure_time:
                    boundaries.add(boundary)
        if (
            charger.earliest_arrival_time is not None
            and request.earliest_start_time
            < charger.earliest_arrival_time
            < request.departure_time
        ):
            boundaries.add(charger.earliest_arrival_time)

        ordered_boundaries = sorted(boundaries)
        intervals: list[CandidateInterval] = []
        for start, end in zip(ordered_boundaries, ordered_boundaries[1:]):
            intervals.append(
                CandidateInterval(
                    start=start,
                    end=end,
                    available_grid_power_kw=remaining_grid_power_kw(
                        request, charger, start, end
                    ),
                    electricity_price=electricity_price(request, start, end),
                )
            )
        return intervals
