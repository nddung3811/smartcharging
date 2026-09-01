"""Immutable internal contracts for M3.3.1 station-offer evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from src.verified_charging.domain.charging import ConnectorType
from src.verified_charging.optimization.contracts import (
    ChargingPriority,
    ChargingSlice,
    OptimizationStatus,
    SessionAssignment,
    VerificationStatus,
)
from src.verified_charging.runtime.models import StationRuntimeState


class NetworkOfferInputError(ValueError):
    """Malformed whole-request input; no partial station result is publishable."""


class NetworkPolicy(StrEnum):
    EARLIEST_COMPLETION = "EARLIEST_COMPLETION"
    SHORTEST_TRAVEL = "SHORTEST_TRAVEL"
    PREFERRED_STATION = "PREFERRED_STATION"


class OfferStatus(StrEnum):
    VERIFIED_FEASIBLE = "VERIFIED_FEASIBLE"
    PROVEN_INFEASIBLE = "PROVEN_INFEASIBLE"
    UNRESOLVED = "UNRESOLVED"


class OfferReason(StrEnum):
    ARRIVAL_NOT_BEFORE_DEADLINE = "ARRIVAL_NOT_BEFORE_DEADLINE"
    CANDIDATE_PROVEN_INFEASIBLE = "CANDIDATE_PROVEN_INFEASIBLE"
    EXISTING_OBLIGATIONS_INFEASIBLE = "EXISTING_OBLIGATIONS_INFEASIBLE"
    TIME_LIMIT_UNRESOLVED = "TIME_LIMIT_UNRESOLVED"
    SOLVER_ERROR = "SOLVER_ERROR"
    INVALID_SOLVER_RESULT = "INVALID_SOLVER_RESULT"
    NO_ELIGIBLE_TARGET_STATION = "NO_ELIGIBLE_TARGET_STATION"


class NetworkResultReason(StrEnum):
    NO_ELIGIBLE_TARGET_STATION = "NO_ELIGIBLE_TARGET_STATION"


class OfferProofStage(StrEnum):
    PROTECTED_FEASIBILITY = "PROTECTED_FEASIBILITY"
    CANDIDATE_SERVICE = "CANDIDATE_SERVICE"
    CANDIDATE_COMPLETION = "CANDIDATE_COMPLETION"
    EXISTING_COMPLETION = "EXISTING_COMPLETION"
    ASSIGNMENT_CHURN = "ASSIGNMENT_CHURN"
    ACTIVITY_CHURN = "ACTIVITY_CHURN"
    CANONICAL_ASSIGNMENT = "CANONICAL_ASSIGNMENT"
    CANONICAL_SOLUTION = "CANONICAL_SOLUTION"


@dataclass(frozen=True, slots=True)
class StationTravelTime:
    station_id: str
    travel_minutes: int


@dataclass(frozen=True, slots=True)
class NetworkSnapshotInput:
    current_minute: int
    stations: tuple[StationRuntimeState, ...]


@dataclass(frozen=True, slots=True)
class VehicleConnectorCapability:
    connector_type: ConnectorType
    max_power_kw: float


@dataclass(frozen=True, slots=True)
class InitialNetworkRequest:
    request_id: str
    request_minute: int
    origin_id: str
    connector_type: ConnectorType
    required_energy_kwh: float
    max_power_kw: float
    energy_deadline_minute: int
    allowed_station_ids: tuple[str, ...] | None
    preferred_station_id: str | None
    policy: NetworkPolicy
    travel_times: tuple[StationTravelTime, ...]
    per_station_solve_limit_seconds: float
    connector_capabilities: tuple[VehicleConnectorCapability, ...] = ()
    # Tài xế coi trọng xong sớm hay trả ít tiền. Xem ChargingPriority.
    priority: ChargingPriority = ChargingPriority.TIME
    # Giá điện theo từng phút tuyệt đối. Để trống thì bỏ qua mục tiêu chi phí và
    # giữ đúng hành vi cũ — không có bảng giá thì mọi con số tiền đều là bịa.
    energy_price_per_kwh_by_minute: tuple[tuple[int, float], ...] = ()

    def price_at(self, minute: int) -> float | None:
        """Giá điện áp dụng tại một phút; None khi bảng giá không phủ tới."""

        applicable: float | None = None
        for boundary, price in self.energy_price_per_kwh_by_minute:
            if boundary <= minute:
                applicable = price
            else:
                break
        return applicable


@dataclass(frozen=True, slots=True)
class RerouteNetworkRequest:
    """Caller-owned reroute policy/travel input without duplicated session demand."""

    request_id: str
    source_station_id: str
    allowed_station_ids: tuple[str, ...] | None
    preferred_station_id: str | None
    policy: NetworkPolicy
    travel_times: tuple[StationTravelTime, ...]
    per_station_solve_limit_seconds: float


@dataclass(frozen=True, slots=True)
class EligibleStation:
    state: StationRuntimeState
    travel_minutes: int
    arrival_minute: int


@dataclass(frozen=True, slots=True)
class OfferSolverMetadata:
    termination_reason: str
    highest_proven_stage: OfferProofStage | None
    backend_solve_count: int
    backend_budget_seconds: float


@dataclass(frozen=True, slots=True)
class StationOffer:
    station_id: str
    status: OfferStatus
    reason_code: OfferReason | None
    travel_minutes: int
    arrival_minute: int
    candidate_assignment: SessionAssignment | None
    candidate_charging_slices: tuple[ChargingSlice, ...]
    planned_charger_id: str | None
    charging_start_minute: int | None
    completion_minute: int | None
    optimization_status: OptimizationStatus
    verification_status: VerificationStatus
    highest_proven_stage: OfferProofStage | None
    solver_metadata: OfferSolverMetadata


@dataclass(frozen=True, slots=True)
class StationDiagnostic:
    station_id: str
    status: OfferStatus
    reason_code: OfferReason | None
    optimization_status: OptimizationStatus
    verification_status: VerificationStatus
    highest_proven_stage: OfferProofStage | None


@dataclass(frozen=True, slots=True)
class NetworkRecommendationResult:
    offers: tuple[StationOffer, ...]
    diagnostics: tuple[StationDiagnostic, ...]
    result_reason: NetworkResultReason | None
