"""Canonical M3.1 time partition construction."""

from __future__ import annotations

from dataclasses import dataclass

from src.verified_charging.optimization.contracts import StationOptimizationInput


@dataclass(frozen=True, slots=True)
class CanonicalSegment:
    start_minute: int
    end_minute: int

    @property
    def duration_minutes(self) -> int:
        return self.end_minute - self.start_minute


def canonical_breakpoints(optimization_input: StationOptimizationInput) -> tuple[int, ...]:
    points = {optimization_input.current_minute, optimization_input.horizon_end_minute}
    point = optimization_input.current_minute
    while point < optimization_input.horizon_end_minute:
        points.add(point)
        point += optimization_input.slot_minutes
    for session in optimization_input.existing_sessions:
        # CONNECTED_COMPLETE metadata is contextual only. Every breakpoint must
        # remain inside the optimization horizon regardless of its history.
        for minute in (session.earliest_start_minute, session.energy_deadline_minute):
            if optimization_input.current_minute <= minute <= optimization_input.horizon_end_minute:
                points.add(minute)
    if optimization_input.candidate_request is not None:
        points.add(optimization_input.candidate_request.earliest_start_minute)
        points.add(optimization_input.candidate_request.energy_deadline_minute)
    # Mốc đổi giá điện cũng là điểm cắt. Thiếu chúng thì một đoạn có thể vắt qua
    # hai mức giá, và mọi phép tính tiền trên đoạn đó đều sai — sai theo hướng
    # nguy hiểm, vì phần đắt bị tính bằng giá rẻ.
    for boundary, _ in optimization_input.energy_price_per_kwh_by_minute:
        if optimization_input.current_minute < boundary < optimization_input.horizon_end_minute:
            points.add(boundary)
    return tuple(sorted(points))


def canonical_segments(optimization_input: StationOptimizationInput) -> tuple[CanonicalSegment, ...]:
    points = canonical_breakpoints(optimization_input)
    return tuple(CanonicalSegment(start, end) for start, end in zip(points, points[1:]))
