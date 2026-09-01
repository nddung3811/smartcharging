"""Immutable M3.1 optimization contracts, independent of HTTP and M1 state."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum

from src.verified_charging.domain.charging import ConnectorType, Station

POWER_TOLERANCE_KW = 1e-6
ENERGY_TOLERANCE_KWH = 1e-6
NORMALIZATION_DECIMALS = 6


class SessionPhase(StrEnum):
    WAITING = "WAITING"
    CONNECTED_CHARGING = "CONNECTED_CHARGING"
    CONNECTED_COMPLETE = "CONNECTED_COMPLETE"


class ChargingPriority(StrEnum):
    """Điều tài xế coi trọng hơn: xong sớm, hay trả ít tiền.

    Bộ giải xếp lịch theo nhiều mục tiêu ưu tiên có thứ tự, và thứ tự đó quyết
    định kết quả. Ưu tiên thời gian thì xe sạc ngay khi có chỗ — trúng giờ cao
    điểm cũng chấp nhận. Ưu tiên chi phí thì xe chờ tới khung giờ rẻ, miễn vẫn
    đầy trước hạn: giá cao điểm gấp hơn ba lần thấp điểm nên khoản chênh là
    đáng kể với một lần sạc đầy.

    Hạn hoàn thành là ràng buộc cứng ở cả hai chế độ, nên ưu tiên chi phí không
    thể trì hoãn quá thời điểm tài xế cần xe.
    """

    TIME = "TIME"
    COST = "COST"


class OptimizationStatus(StrEnum):
    OPTIMAL = "OPTIMAL"
    FEASIBLE = "FEASIBLE"
    INFEASIBLE = "INFEASIBLE"
    TIME_LIMIT = "TIME_LIMIT"
    ERROR = "ERROR"
    INVALID_RESULT = "INVALID_RESULT"


class VerificationStatus(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    NOT_RUN = "NOT_RUN"


class ProvenStage(StrEnum):
    PROTECTED_FEASIBILITY = "PROTECTED_FEASIBILITY"
    CANDIDATE_SERVICE = "CANDIDATE_SERVICE"
    CANDIDATE_COMPLETION = "CANDIDATE_COMPLETION"
    EXISTING_COMPLETION = "EXISTING_COMPLETION"
    CANONICAL_SOLUTION = "CANONICAL_SOLUTION"


@dataclass(frozen=True, slots=True)
class CandidateRequest:
    request_id: str
    station_id: str
    connector_type: ConnectorType
    earliest_start_minute: int
    energy_deadline_minute: int
    required_energy_kwh: float
    max_power_kw: float


@dataclass(frozen=True, slots=True)
class FlexibleSession:
    request_id: str
    station_id: str
    connector_type: ConnectorType
    earliest_start_minute: int
    energy_deadline_minute: int
    expected_departure_minute: int | None
    remaining_energy_kwh: float
    max_power_kw: float
    phase: SessionPhase
    charger_id: str | None


@dataclass(frozen=True, slots=True)
class StationOptimizationInput:
    current_minute: int
    horizon_end_minute: int
    slot_minutes: int
    station: Station
    existing_sessions: tuple[FlexibleSession, ...]
    candidate_request: CandidateRequest | None = None
    priority: ChargingPriority = ChargingPriority.TIME
    # Giá điện theo từng phút tuyệt đối, dùng để tính chi phí năng lượng của một
    # phương án. Để trống thì bộ giải bỏ qua mục tiêu chi phí và giữ nguyên hành
    # vi cũ — không có bảng giá thì mọi con số chi phí đều là bịa.
    energy_price_per_kwh_by_minute: tuple[tuple[int, float], ...] = ()

    def __post_init__(self) -> None:
        if self.current_minute < 0:
            raise ValueError("current_minute must not be negative")
        if self.horizon_end_minute <= self.current_minute:
            raise ValueError("horizon_end_minute must be after current_minute")
        if self.slot_minutes not in (5, 10, 15):
            raise ValueError("slot_minutes must be one of 5, 10, or 15")
        if any(price < 0 for _, price in self.energy_price_per_kwh_by_minute):
            raise ValueError("energy price must not be negative")
        if self.priority is ChargingPriority.COST and not self.energy_price_per_kwh_by_minute:
            raise ValueError("cost priority requires an energy price series")
        _validate_sessions(self)

    def price_at(self, minute: int) -> float | None:
        """Giá điện áp dụng tại một phút; None khi không có bảng giá phủ tới."""

        applicable: float | None = None
        for boundary, price in self.energy_price_per_kwh_by_minute:
            if boundary <= minute:
                applicable = price
            else:
                break
        return applicable


@dataclass(frozen=True, slots=True)
class ChargingSlice:
    request_id: str
    station_id: str
    charger_id: str
    start_minute: int
    end_minute: int
    allocated_power_kw: float


@dataclass(frozen=True, slots=True)
class SessionAssignment:
    request_id: str
    station_id: str
    charger_id: str
    occupancy_start_minute: int


@dataclass(frozen=True, slots=True)
class SolverMetadata:
    termination_reason: str
    highest_proven_stage: ProvenStage | None


@dataclass(frozen=True, slots=True)
class StationOptimizationResult:
    status: OptimizationStatus
    candidate_served: bool
    candidate_completion_minute: int | None
    assignments: tuple[SessionAssignment, ...]
    charging_slices: tuple[ChargingSlice, ...]
    verification_status: VerificationStatus
    solver_metadata: SolverMetadata


def _validate_sessions(optimization_input: StationOptimizationInput) -> None:
    station = optimization_input.station
    chargers = {charger.id: charger for charger in station.chargers}
    sessions = optimization_input.existing_sessions
    request_ids = [session.request_id for session in sessions]
    if len(request_ids) != len(set(request_ids)):
        raise ValueError("existing session request_ids must be unique")
    connected_chargers: list[str] = []
    for session in sessions:
        _non_empty(session.request_id, "session request_id")
        if session.station_id != station.id:
            raise ValueError("existing session station_id must match optimized station")
        if (
            isinstance(session.max_power_kw, bool)
            or not isinstance(session.max_power_kw, int | float)
            or not math.isfinite(session.max_power_kw)
            or session.max_power_kw <= 0
        ):
            raise ValueError("session max_power_kw must be positive")
        if (
            isinstance(session.remaining_energy_kwh, bool)
            or not isinstance(session.remaining_energy_kwh, int | float)
            or not math.isfinite(session.remaining_energy_kwh)
            or session.remaining_energy_kwh < 0
        ):
            raise ValueError("session remaining_energy_kwh must not be negative")
        if (
            session.expected_departure_minute is not None
            and session.expected_departure_minute < session.energy_deadline_minute
        ):
            raise ValueError("expected_departure_minute must not be before energy_deadline_minute")
        if session.phase is SessionPhase.WAITING:
            if session.charger_id is not None:
                raise ValueError("waiting session must not have a charger assignment")
            if session.earliest_start_minute < optimization_input.current_minute:
                raise ValueError("waiting session earliest_start_minute must not be in the past")
        else:
            if session.charger_id is None or session.charger_id not in chargers:
                raise ValueError("connected session charger_id must resolve at the station")
            if chargers[session.charger_id].connector_type is not session.connector_type:
                raise ValueError("connected session charger connector must be compatible")
            connected_chargers.append(session.charger_id)
            if session.phase is SessionPhase.CONNECTED_CHARGING:
                if session.earliest_start_minute != optimization_input.current_minute:
                    raise ValueError("connected charging session must begin at current_minute")
                if session.remaining_energy_kwh <= ENERGY_TOLERANCE_KWH:
                    raise ValueError("connected charging session must be incomplete")
            elif session.remaining_energy_kwh > ENERGY_TOLERANCE_KWH:
                raise ValueError("connected complete session must have no remaining energy")
        if session.phase is not SessionPhase.CONNECTED_COMPLETE:
            if not (
                optimization_input.current_minute
                < session.energy_deadline_minute
                <= optimization_input.horizon_end_minute
            ):
                raise ValueError("incomplete session deadline must be inside the future horizon")
    if len(connected_chargers) != len(set(connected_chargers)):
        raise ValueError("no two connected sessions may occupy the same charger")
    candidate = optimization_input.candidate_request
    if candidate is None:
        return
    _non_empty(candidate.request_id, "candidate request_id")
    if candidate.request_id in request_ids:
        raise ValueError("candidate request_id must be unique against existing sessions")
    if candidate.station_id != station.id:
        raise ValueError("candidate station_id must match optimized station")
    if candidate.earliest_start_minute < optimization_input.current_minute:
        raise ValueError("candidate earliest_start_minute must not be in the past")
    if not (
        candidate.energy_deadline_minute > candidate.earliest_start_minute
        and candidate.energy_deadline_minute <= optimization_input.horizon_end_minute
    ):
        raise ValueError("candidate deadline must be after start and inside the horizon")
    if (
        isinstance(candidate.required_energy_kwh, bool)
        or isinstance(candidate.max_power_kw, bool)
        or not isinstance(candidate.required_energy_kwh, int | float)
        or not isinstance(candidate.max_power_kw, int | float)
        or not math.isfinite(candidate.required_energy_kwh)
        or not math.isfinite(candidate.max_power_kw)
        or candidate.required_energy_kwh <= 0
        or candidate.max_power_kw <= 0
    ):
        raise ValueError("candidate energy and max_power_kw must be positive")


def _non_empty(value: str, field_name: str) -> None:
    if not value:
        raise ValueError(f"{field_name} must not be empty")
