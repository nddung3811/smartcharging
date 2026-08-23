"""Deterministic, read-only scenarios exercising the real P-036 solvers.

Only scenario inputs and external events are fixtures. Published schedules,
power, completion, feasibility, and economics come from the canonical M3/M5
optimizer and evaluator.
"""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from typing import Any

from src.domain.charging import Charger, ConnectorType, Station
from src.economics import (
    EconomicInputProvenance,
    TariffSchedule,
    TariffWindow,
    evaluate_operating_cost,
    reoptimize_runtime_cost_aware,
)
from src.optimization import (
    CandidateRequest,
    ChargingSlice,
    FlexibleSession,
    SessionPhase,
    StationOptimizationInput,
    StationOptimizationResult,
    optimize_station,
)
from src.runtime.adapter import build_rolling_view
from src.runtime.models import (
    GuaranteeStatus,
    PlanSource,
    ReferencePlan,
    RollingOptimizationConfig,
    RuntimePhase,
    RuntimeSession,
    ServiceStatus,
    StationRuntimeState,
)
from src.runtime.rolling_solver import optimize_rolling_view

SCENARIO_CATALOG = (
    {
        "id": "urgent-deadline",
        "icon": "⚡",
        "title": "Deadline gấp",
        "subtitle": "Deadline thắng chi phí",
        "objective_tags": ("Nhận biết deadline", "Điều phối nhiều trạm"),
    },
    {
        "id": "off-peak-cost",
        "icon": "☾",
        "title": "Chờ giờ thấp điểm",
        "subtitle": "Tối ưu chi phí theo thời gian",
        "objective_tags": ("Biểu giá theo giờ", "Chờ theo kế hoạch"),
    },
    {
        "id": "site-power",
        "icon": "⌁",
        "title": "Chia công suất",
        "subtitle": "Giữ giới hạn công suất trạm",
        "objective_tags": ("Phân bổ công suất động", "Bảo vệ deadline"),
    },
    {
        "id": "wait-or-reroute",
        "icon": "↗",
        "title": "Chờ hay chuyển trạm",
        "subtitle": "Hàng chờ và điều phối nhiều trạm",
        "objective_tags": ("Chiếm dụng vật lý", "So sánh thời gian hoàn tất"),
    },
)


def scenario_catalog() -> dict[str, Any]:
    return {"scenarios": [dict(item) for item in SCENARIO_CATALOG]}


def scenario_snapshot(scenario_id: str, step: int = 0) -> dict[str, Any]:
    builders = {
        "urgent-deadline": _urgent_deadline,
        "off-peak-cost": _off_peak_cost,
        "site-power": _site_power,
        "wait-or-reroute": _wait_or_reroute,
    }
    try:
        steps = builders[scenario_id]()
    except KeyError as error:
        raise KeyError(f"unknown scenario: {scenario_id}") from error
    index = max(0, min(step, len(steps) - 1))
    payload = dict(steps[index])
    meta = next(item for item in SCENARIO_CATALOG if item["id"] == scenario_id)
    payload.update(
        {
            "id": scenario_id,
            "icon": meta["icon"],
            "title": meta["title"],
            "subtitle": meta["subtitle"],
            "objective_tags": list(meta["objective_tags"]),
            "step_index": index,
            "max_step": len(steps) - 1,
        }
    )
    return payload


@lru_cache(maxsize=1)
def _urgent_deadline() -> tuple[dict[str, Any], ...]:
    current, horizon = 19 * 60, 19 * 60 + 45
    station_a = _station("station-a", 100, (60, 60, 60))
    station_b = _station("station-b", 60, (60,))
    occupied = (
        _session("EV-D", station_a.id, current, horizon, 10, 60, SessionPhase.CONNECTED_CHARGING, "station-a-01"),
        _session("EV-E", station_a.id, current, horizon, 10, 60, SessionPhase.CONNECTED_CHARGING, "station-a-02"),
        _session("EV-F", station_a.id, current, horizon, 0, 60, SessionPhase.CONNECTED_COMPLETE, "station-a-03"),
    )
    urgent_a = CandidateRequest("EV-C", station_a.id, ConnectorType.CCS2, current + 3, current + 45, 18, 60)
    urgent_b = CandidateRequest("EV-C", station_b.id, ConnectorType.CCS2, current + 6, current + 45, 18, 60)
    result_a = optimize_station(StationOptimizationInput(current, horizon, 15, station_a, occupied, urgent_a))
    result_b = optimize_station(StationOptimizationInput(current, horizon, 15, station_b, (), urgent_b))
    chosen_station, chosen = min(
        ((station_a, result_a), (station_b, result_b)),
        key=lambda item: item[1].candidate_completion_minute if item[1].candidate_served else 10**9,
    )
    tariff = _flat_tariff(current, horizon, "2300")
    cost = evaluate_operating_cost(_request_slices(chosen, "EV-C"), tariff=tariff)
    decision = _decision(
        "EV-C",
        "ƯU TIÊN CAO",
        f"Chuyển sang {_station_label(chosen_station.id)}",
        "Deadline còn 45 phút; Trạm A không còn vị trí vật lý, trong khi Trạm B có thể hoàn tất đúng hạn.",
        chosen,
        current + 45,
        cost_vnd=cost.total_cost,
    )
    return (
        _snapshot(
            current,
            "Ba yêu cầu mới đến; EV-C chỉ còn 45 phút trước hạn.",
            queue=(
                _queue("EV-A", "Chờ theo kế hoạch", 20, 30 * 60),
                _queue("EV-B", "Chờ theo kế hoạch", 40, 42 * 60),
                _queue("EV-C", "Cần xử lý ngay", 18, current + 45),
            ),
            stations=(
                _station_view(station_a, result_a, current, note="Đủ điện nhưng cả 3 cổng đang bị chiếm dụng"),
                _station_view(station_b, result_b, current, note="Có một cổng CCS2 sẵn sàng"),
            ),
            decisions=(decision,),
            timeline=((current, "EV-C gửi yêu cầu có deadline 19:45"), (current + 6, "EV-C dự kiến đến Trạm B"), (_completion(chosen, "EV-C"), "EV-C dự kiến sạc xong")),
            solver_results=(result_a, result_b),
        ),
    )


@lru_cache(maxsize=1)
def _off_peak_cost() -> tuple[dict[str, Any], ...]:
    current, horizon = 19 * 60 + 30, 30 * 60
    station = _station("station-a", 60, (60,))
    sessions = (
        _session("EV-A", station.id, current, 30 * 60, 20, 60),
    )
    tariff = TariffSchedule(
        "VND",
        (
            TariffWindow(current, 22 * 60, Decimal("3400")),
            TariffWindow(22 * 60, 29 * 60, Decimal("1600")),
            TariffWindow(29 * 60, horizon, Decimal("2300")),
        ),
        EconomicInputProvenance.PURE_SYNTHETIC,
    )
    runtime_sessions = tuple(
        RuntimeSession(
            item.request_id,
            item.station_id,
            item.connector_type,
            item.earliest_start_minute,
            item.energy_deadline_minute,
            None,
            item.remaining_energy_kwh,
            item.max_power_kw,
            RuntimePhase.WAITING,
            ServiceStatus.PROTECTED,
            None,
        )
        for item in sessions
    )
    state = StationRuntimeState(
        current,
        station,
        runtime_sessions,
        ReferencePlan.empty(),
        PlanSource.NONE,
        GuaranteeStatus.NONE,
        (),
        0,
        RollingOptimizationConfig(15, horizon - current),
    )
    optimized = reoptimize_runtime_cost_aware(
        state,
        tariff_schedule=tariff,
        expected_currency="VND",
    )
    result = optimized.rolling_result
    optimized_cost = optimized.economic_evaluation
    immediate_cost = Decimal("20") * Decimal("3400")
    decisions = (
        _decision(
            "EV-A",
            "CHỜ THEO KẾ HOẠCH",
            "Dời sang khung giờ thấp điểm",
            "Cổng đang trống nhưng yêu cầu còn đủ thời gian; lịch rẻ hơn vẫn hoàn tất trước deadline.",
            result,
            30 * 60,
            cost_vnd=_cost_for_request(result, tariff, "EV-A"),
        ),
    )
    savings = None
    if optimized_cost and optimized_cost.total_cost is not None:
        savings = immediate_cost - optimized_cost.total_cost
    decisions = (dict(decisions[0], comparison={"charge_now_vnd": _decimal(immediate_cost), "optimized_vnd": _decimal(optimized_cost.total_cost if optimized_cost else None), "saving_vnd": _decimal(savings)}),)
    return (
        _snapshot(
            current,
            "EV-A có thể sạc ngay nhưng vẫn còn nhiều thời gian trước deadline.",
            queue=(_queue("EV-A", "Chờ theo kế hoạch", 20, 30 * 60, _start(result, "EV-A")),),
            stations=(_station_view(station, result, current, note="Cổng trống; công suất được giữ cho lịch thấp điểm"),),
            decisions=decisions,
            timeline=((current, "Cổng sạc sẵn sàng"), (_start(result, "EV-A"), "EV-A bắt đầu theo lịch tối ưu"), (_completion(result, "EV-A"), "EV-A hoàn tất")),
            solver_results=(result,),
            economic_status=optimized.economic_proof_status.value,
        ),
    )


@lru_cache(maxsize=1)
def _site_power() -> tuple[dict[str, Any], ...]:
    station = _station("station-a", 100, (60, 60, 60))
    deadlines = {"EV-D": 21 * 60, "EV-E": 20 * 60 + 20, "EV-G": 20 * 60}
    remaining = {"EV-D": 30.0, "EV-E": 20.0, "EV-G": 12.0}
    chargers = {"EV-D": "station-a-01", "EV-E": "station-a-02", "EV-G": "station-a-03"}
    current = 19 * 60 + 35
    steps: list[dict[str, Any]] = []
    completed: set[str] = set()
    for index in range(3):
        sessions = tuple(
            RuntimeSession(
                request_id,
                station.id,
                ConnectorType.CCS2,
                current,
                deadlines[request_id],
                None,
                remaining[request_id],
                36 if request_id == "EV-G" else 60,
                RuntimePhase.CONNECTED_COMPLETE if request_id in completed else RuntimePhase.CONNECTED_CHARGING,
                ServiceStatus.PROTECTED,
                chargers[request_id],
            )
            for request_id in ("EV-D", "EV-E", "EV-G")
        )
        state = StationRuntimeState(
            current,
            station,
            sessions,
            ReferencePlan.empty(),
            PlanSource.NONE,
            GuaranteeStatus.NONE,
            (),
            0,
            RollingOptimizationConfig(15, 21 * 60 - current),
        )
        result = optimize_rolling_view(build_rolling_view(state, state.reference_plan))
        active = [request_id for request_id in remaining if request_id not in completed]
        completion_values = [
            value for request_id in active if (value := _completion(result, request_id)) is not None
        ]
        if not completion_values:
            raise RuntimeError(
                f"site-power scenario produced no verified schedule: {result.status.value} "
                f"({result.solver_metadata.termination_reason})"
            )
        next_completion = min(completion_values)
        newly_completed = [request_id for request_id in active if _completion(result, request_id) == next_completion]
        event_text = "Ba xe cùng chia giới hạn 100 kW" if index == 0 else f"{', '.join(sorted(completed))} đã hoàn tất; công suất được tái phân bổ"
        decisions = tuple(
            _decision(
                request_id,
                "ĐANG ĐƯỢC BẢO VỆ",
                f"Phân bổ {_power_at(result, request_id, current):g} kW",
                "Công suất được tính lại theo năng lượng còn lại và deadline, tổng trạm không vượt 100 kW.",
                result,
                deadlines[request_id],
            )
            for request_id in active
        )
        steps.append(
            _snapshot(
                current,
                event_text,
                queue=tuple(_queue(item, "Đang sạc", remaining[item], deadlines[item]) for item in active),
                stations=(_station_view(station, result, current, note="Phân bổ động trong giới hạn site power"),),
                decisions=decisions,
                timeline=((19 * 60 + 35, "Ba xe bắt đầu chia công suất"), (next_completion, f"{', '.join(newly_completed)} hoàn tất; chạy tối ưu lại")),
                solver_results=(result,),
            )
        )
        if index == 2 or not newly_completed:
            break
        for request_id in active:
            delivered = sum(
                item.allocated_power_kw * (min(item.end_minute, next_completion) - item.start_minute) / 60
                for item in _request_slices(result, request_id)
                if item.start_minute < next_completion
            )
            remaining[request_id] = max(0.0, remaining[request_id] - delivered)
        completed.update(newly_completed)
        current = next_completion
    return tuple(steps)


@lru_cache(maxsize=1)
def _wait_or_reroute() -> tuple[dict[str, Any], ...]:
    current, departure, horizon = 18 * 60 + 10, 18 * 60 + 35, 19 * 60
    station_a = _station("station-a", 120, (60, 60, 60))
    station_b = _station("station-b", 60, (60,))
    occupied_now = (
        _session("EV-D", station_a.id, current, horizon, 2.5, 30, SessionPhase.CONNECTED_CHARGING, "station-a-01"),
        _session("EV-E", station_a.id, current, horizon, 2.5, 30, SessionPhase.CONNECTED_CHARGING, "station-a-02"),
        _session("EV-F", station_a.id, current, horizon, 0, 60, SessionPhase.CONNECTED_COMPLETE, "station-a-03"),
    )
    request_a_now = CandidateRequest("EV-H", station_a.id, ConnectorType.CCS2, current + 3, 19 * 60, 15, 60)
    blocked_a = optimize_station(StationOptimizationInput(current, horizon, 15, station_a, occupied_now, request_a_now))
    after_departure = (
        _session("EV-D", station_a.id, departure, horizon, 1, 30, SessionPhase.CONNECTED_CHARGING, "station-a-01"),
        _session("EV-E", station_a.id, departure, horizon, 1, 30, SessionPhase.CONNECTED_CHARGING, "station-a-02"),
    )
    request_a_later = CandidateRequest("EV-H", station_a.id, ConnectorType.CCS2, departure, 19 * 60, 15, 60)
    option_a = optimize_station(StationOptimizationInput(departure, horizon, 15, station_a, after_departure, request_a_later))
    request_b = CandidateRequest("EV-H", station_b.id, ConnectorType.CCS2, current + 7, 19 * 60, 15, 60)
    option_b = optimize_station(StationOptimizationInput(current, horizon, 15, station_b, (), request_b))
    cost_a = evaluate_operating_cost(_request_slices(option_a, "EV-H"), tariff=_flat_tariff(departure, horizon, "1986"))
    cost_b = evaluate_operating_cost(_request_slices(option_b, "EV-H"), tariff=_flat_tariff(current, horizon, "2233"))
    alternatives = (
        _alternative("station-a", 3, departure - (current + 3), option_a, cost_a.total_cost),
        _alternative("station-b", 7, 0, option_b, cost_b.total_cost),
    )
    chosen = min((option_a, option_b), key=lambda item: _completion(item, "EV-H"))
    chosen_station = "station-a" if chosen is option_a else "station-b"
    decision = _decision(
        "EV-H",
        "ĐỀ XUẤT CHUYỂN TRẠM",
        f"Chọn {_station_label(chosen_station)}",
        f"Giảm thời gian hoàn tất {_completion(option_a, 'EV-H') - _completion(option_b, 'EV-H')} phút so với chờ cổng tại Trạm A.",
        chosen,
        19 * 60,
        cost_vnd=cost_b.total_cost if chosen_station == "station-b" else cost_a.total_cost,
        alternatives=alternatives,
    )
    first = _snapshot(
        current,
        "Trạm A còn dư điện nhưng không còn cổng vật lý; EV-F chưa rời trạm.",
        queue=(_queue("EV-H", "Chờ tài nguyên", 15, 19 * 60),),
        stations=(
            _station_view(station_a, blocked_a, current, note="60 kW tải hiện tại; 3/3 cổng bị chiếm dụng"),
            _station_view(station_b, option_b, current, note="Có thể bắt đầu khi xe đến"),
        ),
        decisions=(decision,),
        timeline=((current, "EV-H đến mạng lưới"), (departure, "EV-F rời Trạm A; A-03 chuyển sang sẵn sàng"), (_completion(option_b, "EV-H"), "EV-H hoàn tất nếu chuyển sang Trạm B")),
        solver_results=(blocked_a, option_a, option_b),
    )
    second = _snapshot(
        departure,
        "Sự kiện xe rời trạm đã giải phóng A-03; P-036 tính lại phương án tại Trạm A.",
        queue=(_queue("EV-H", "Có thể vào cổng", 15, 19 * 60, _start(option_a, "EV-H")),),
        stations=(_station_view(station_a, option_a, departure, note="A-03 đã sẵn sàng sau sự kiện rời trạm"),),
        decisions=(_decision("EV-H", "ĐÃ TÍNH LẠI", "Có thể sạc tại Trạm A", "Cổng vật lý chỉ được giải phóng sau VEHICLE_DEPARTED.", option_a, 19 * 60, cost_vnd=cost_a.total_cost),),
        timeline=((current, "EV-H đến mạng lưới"), (departure, "EV-F rời trạm; A-03 sẵn sàng"), (_completion(option_a, "EV-H"), "EV-H hoàn tất nếu vẫn ở Trạm A")),
        solver_results=(option_a,),
    )
    return first, second


def _station(station_id: str, cap_kw: float, charger_powers: tuple[float, ...]) -> Station:
    return Station(station_id, cap_kw, [Charger(f"{station_id}-{index:02d}", ConnectorType.CCS2, power) for index, power in enumerate(charger_powers, 1)])


def _session(request_id: str, station_id: str, start: int, deadline: int, energy: float, max_power: float, phase: SessionPhase = SessionPhase.WAITING, charger_id: str | None = None) -> FlexibleSession:
    return FlexibleSession(request_id, station_id, ConnectorType.CCS2, start, deadline, None, energy, max_power, phase, charger_id)


def _flat_tariff(start: int, end: int, price: str) -> TariffSchedule:
    return TariffSchedule("VND", (TariffWindow(start, end, Decimal(price)),), EconomicInputProvenance.PURE_SYNTHETIC)


def _request_slices(result: StationOptimizationResult, request_id: str) -> tuple[ChargingSlice, ...]:
    return tuple(item for item in result.charging_slices if item.request_id == request_id)


def _start(result: StationOptimizationResult, request_id: str) -> int | None:
    values = [item.start_minute for item in _request_slices(result, request_id) if item.allocated_power_kw > 1e-6]
    return min(values) if values else None


def _completion(result: StationOptimizationResult, request_id: str) -> int | None:
    values = [item.end_minute for item in _request_slices(result, request_id) if item.allocated_power_kw > 1e-6]
    return max(values) if values else None


def _power_at(result: StationOptimizationResult, request_id: str, minute: int) -> float:
    return round(sum(item.allocated_power_kw for item in _request_slices(result, request_id) if item.start_minute <= minute < item.end_minute), 1)


def _cost_for_request(result: StationOptimizationResult, tariff: TariffSchedule, request_id: str) -> Decimal | None:
    return evaluate_operating_cost(_request_slices(result, request_id), tariff=tariff).total_cost


def _decimal(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def _queue(request_id: str, state: str, energy: float, deadline: int, planned_start: int | None = None) -> dict[str, Any]:
    return {"request_id": request_id, "state": state, "required_energy_kwh": energy, "deadline_minute": deadline, "planned_start_minute": planned_start}


def _decision(request_id: str, priority: str, title: str, reason: str, result: StationOptimizationResult, deadline: int, *, cost_vnd: Decimal | None = None, alternatives: tuple[dict[str, Any], ...] = ()) -> dict[str, Any]:
    return {"request_id": request_id, "priority": priority, "title": title, "reason": reason, "station_id": next((item.station_id for item in result.assignments if item.request_id == request_id), None), "start_minute": _start(result, request_id), "completion_minute": _completion(result, request_id), "deadline_minute": deadline, "feasible": result.verification_status.value == "PASS" and _completion(result, request_id) is not None and _completion(result, request_id) <= deadline, "cost_vnd": _decimal(cost_vnd), "alternatives": list(alternatives)}


def _alternative(station_id: str, travel_minutes: int, wait_minutes: int, result: StationOptimizationResult, cost: Decimal | None) -> dict[str, Any]:
    return {"station_id": station_id, "travel_minutes": travel_minutes, "wait_minutes": wait_minutes, "start_minute": _start(result, "EV-H"), "completion_minute": _completion(result, "EV-H"), "cost_vnd": _decimal(cost)}


def _station_view(station: Station, result: StationOptimizationResult, minute: int, *, note: str) -> dict[str, Any]:
    allocations = []
    for request_id in sorted({item.request_id for item in result.assignments}):
        allocations.append({"request_id": request_id, "power_kw": _power_at(result, request_id, minute), "completion_minute": _completion(result, request_id)})
    return {"id": station.id, "label": _station_label(station.id), "capacity_kw": station.site_power_cap_kw, "load_kw": round(sum(item["power_kw"] for item in allocations), 1), "charger_count": len(station.chargers), "allocations": allocations, "note": note}


def _station_label(station_id: str) -> str:
    return {"station-a": "Trạm A", "station-b": "Trạm B"}.get(station_id, station_id)


def _snapshot(current: int, summary: str, *, queue: tuple[dict[str, Any], ...], stations: tuple[dict[str, Any], ...], decisions: tuple[dict[str, Any], ...], timeline: tuple[tuple[int | None, str], ...], solver_results: tuple[StationOptimizationResult, ...], economic_status: str | None = None) -> dict[str, Any]:
    active = sum(1 for station in stations for item in station["allocations"] if item["power_kw"] > 0)
    risk = sum(1 for item in decisions if not item["feasible"])
    return {"current_minute": current, "summary": summary, "kpis": {"charging_count": active, "waiting_count": len(queue), "load_kw": round(sum(station["load_kw"] for station in stations), 1), "deadline_risk_count": risk}, "queue": list(queue), "stations": list(stations), "decisions": list(decisions), "timeline": [{"minute": minute, "label": label} for minute, label in timeline if minute is not None], "evidence": {"verification_statuses": sorted({result.verification_status.value for result in solver_results}), "optimization_statuses": sorted({result.status.value for result in solver_results}), "economic_proof_status": economic_status}}
