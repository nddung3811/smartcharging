"""M4.2 read/recommend tool surface over the authoritative M3.3 network coordinator.

M4 owns no recommendation logic: it maps a validated grounded intent plus authoritative
state onto the frozen `InitialNetworkRequest` contract and calls the M3.3 coordinator.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from src.verified_charging.agents.m4.authoritative_state import (
    AgentStateError,
    AuthoritativeNetworkState,
    AuthoritativeNetworkStateProvider,
)
from src.verified_charging.agents.m4.contracts import (
    AgentFoundationError,
    GroundedConstraint,
    ToolArgument,
    WorkflowStage,
)
from src.verified_charging.agents.m4.grounding import AgentGroundingError, GroundedIntent, is_safe_request_id
from src.verified_charging.agents.m4.policy import ToolDefinition, ToolPolicy
from src.verified_charging.domain.charging import ConnectorType
from src.verified_charging.network_offers.contracts import (
    InitialNetworkRequest,
    NetworkPolicy,
    NetworkRecommendationResult,
    NetworkSnapshotInput,
    OfferStatus,
    StationOffer,
)
from src.verified_charging.network_offers.coordinator import recommend_initial_network
from src.verified_charging.optimization.contracts import ENERGY_TOLERANCE_KWH, ChargingSlice
from src.verified_charging.runtime.models import StationRuntimeState

READ_STATE_TOOL: Final = "read_authoritative_network_state"
RECOMMEND_TOOL: Final = "recommend_network_offers"
RECOMMEND_ARGUMENT_NAMES: Final = frozenset(
    {
        "allowed_station_ids",
        "connector_type",
        "energy_deadline_minute",
        "max_power_kw",
        "origin_id",
        "preferred_station_id",
        "request_id",
        "request_minute",
        "required_energy_kwh",
    }
)

NetworkRecommender = Callable[[NetworkSnapshotInput, InitialNetworkRequest, int], NetworkRecommendationResult]


class AgentSettingsError(AgentFoundationError):
    """Orchestration settings must be supplied explicitly; M4 invents no operational value."""


class ResultCoherenceError(AgentFoundationError):
    """A typed M3 result does not belong to this exact request/snapshot invocation."""


@dataclass(frozen=True, slots=True)
class RecommendationSettings:
    """Explicitly injected agent-side orchestration budget.

    Neither value has an authoritative M3 default and neither is an operational measurement,
    so M4 refuses to own one: live composition (and every test) must state both. Both are
    validated here, at the typed boundary, before any M3 call can use them.
    """

    top_k: int
    per_station_solve_limit_seconds: float

    def __post_init__(self) -> None:
        if isinstance(self.top_k, bool) or not isinstance(self.top_k, int) or self.top_k <= 0:
            raise AgentSettingsError("composition must supply top_k as a positive integer")
        limit = self.per_station_solve_limit_seconds
        if isinstance(limit, bool) or not isinstance(limit, int | float):
            raise AgentSettingsError("composition must supply a numeric per-station solve limit")
        if not math.isfinite(float(limit)) or limit <= 0:
            raise AgentSettingsError("per-station solve limit must be finite and positive")


@dataclass(frozen=True, slots=True)
class RecommendationToolResult:
    """Exact authoritative inputs and the exact M3 result they produced."""

    state: AuthoritativeNetworkState
    request: InitialNetworkRequest
    result: NetworkRecommendationResult


class RecommendationToolset:
    """Per-turn tool surface; the recommend tool cannot precede the authoritative read."""

    def __init__(
        self,
        state_provider: AuthoritativeNetworkStateProvider,
        settings: RecommendationSettings,
        recommender: NetworkRecommender = recommend_initial_network,
    ) -> None:
        self._state_provider = state_provider
        self._settings = settings
        self._recommender = recommender
        self._state: AuthoritativeNetworkState | None = None
        self.policy = ToolPolicy(
            (
                ToolDefinition(
                    READ_STATE_TOOL,
                    frozenset({WorkflowStage.OBSERVE}),
                    _validate_read_arguments,
                    self._read_state,
                ),
                ToolDefinition(
                    RECOMMEND_TOOL,
                    frozenset({WorkflowStage.PROPOSE}),
                    _validate_recommend_arguments,
                    self._recommend,
                ),
            )
        )

    @property
    def observed_state(self) -> AuthoritativeNetworkState | None:
        """Return the authoritative state observed in this turn, if any."""
        return self._state

    def _read_state(self, arguments: tuple[ToolArgument, ...]) -> AuthoritativeNetworkState:
        origin_id = _as_text(arguments[0].value)
        state = self._state_provider.latest_network_state(origin_id)
        if not isinstance(state, AuthoritativeNetworkState):
            raise AgentStateError("authoritative state provider returned an untyped state")
        self._state = state
        return state

    def _recommend(self, arguments: tuple[ToolArgument, ...]) -> RecommendationToolResult:
        state = self._state
        if state is None:
            raise AgentStateError("recommendation requires an authoritative state read first")
        request = build_initial_network_request(arguments, state, self._settings)
        result = self._recommender(state.snapshot, request, self._settings.top_k)
        if not isinstance(result, NetworkRecommendationResult):
            raise AgentStateError("network recommendation returned an untyped result")
        return RecommendationToolResult(state, request, result)


def validate_result_coherence(
    trusted_request_id: str,
    request: InitialNetworkRequest,
    state: AuthoritativeNetworkState,
    result: NetworkRecommendationResult,
) -> None:
    """Fail closed unless an M3 result belongs to this exact tool invocation.

    This is deliberately an ownership/coherence gate, not a second optimizer verifier.
    """
    if not isinstance(result, NetworkRecommendationResult):
        raise ResultCoherenceError("M3 result coherence requires a typed result")
    if trusted_request_id != request.request_id:
        raise ResultCoherenceError("trusted request identity does not match the M3 request")
    snapshot_stations = {station.station.id: station for station in state.snapshot.stations}
    candidate_stations = set(request.allowed_station_ids or tuple(snapshot_stations))
    candidate_stations.intersection_update(snapshot_stations)
    diagnostics_by_station = {diagnostic.station_id: diagnostic for diagnostic in result.diagnostics}
    diagnostic_stations = set(diagnostics_by_station)
    if len(diagnostic_stations) != len(result.diagnostics) or not diagnostic_stations <= candidate_stations:
        raise ResultCoherenceError("M3 diagnostics name a station outside this request snapshot")
    offer_stations = {offer.station_id for offer in result.offers}
    if len(offer_stations) != len(result.offers) or not offer_stations <= diagnostic_stations:
        raise ResultCoherenceError("M3 offers must have one coherent station diagnostic")
    travel_by_station = {item.station_id: item.travel_minutes for item in request.travel_times}
    for offer in result.offers:
        if diagnostics_by_station[offer.station_id].status is not offer.status:
            raise ResultCoherenceError("M3 offer and diagnostic status do not match")
        _validate_offer_coherence(
            offer, trusted_request_id, candidate_stations, snapshot_stations, request, travel_by_station
        )


def _validate_offer_coherence(
    offer: object,
    request_id: str,
    candidate_stations: set[str],
    snapshot_stations: dict[str, StationRuntimeState],
    request: InitialNetworkRequest,
    travel_by_station: dict[str, int],
) -> None:
    if not isinstance(offer, StationOffer) or offer.station_id not in candidate_stations:
        raise ResultCoherenceError("M3 offer names a station outside this request snapshot")
    if offer.status is not OfferStatus.VERIFIED_FEASIBLE:
        raise ResultCoherenceError("M3 ranked offers must be verified feasible")
    assignment = offer.candidate_assignment
    slices = offer.candidate_charging_slices
    if assignment is None or not slices:
        raise ResultCoherenceError("verified M3 offer lacks an exact allocation")
    station = snapshot_stations[offer.station_id]
    charger_ids = {charger.id for charger in station.station.chargers}
    if assignment.request_id != request_id or assignment.station_id != offer.station_id:
        raise ResultCoherenceError("M3 offer assignment does not match this request and station")
    if assignment.charger_id not in charger_ids or offer.planned_charger_id != assignment.charger_id:
        raise ResultCoherenceError("M3 offer charger is not authoritative for this station")
    if offer.travel_minutes != travel_by_station.get(offer.station_id):
        raise ResultCoherenceError("M3 offer travel does not match this exact request")
    if offer.arrival_minute != request.request_minute + offer.travel_minutes:
        raise ResultCoherenceError("M3 offer arrival does not match this exact request")
    if offer.charging_start_minute != assignment.occupancy_start_minute:
        raise ResultCoherenceError("M3 offer charging start does not match the exact assignment")
    for slice_ in slices:
        if slice_.request_id != request_id or slice_.station_id != offer.station_id:
            raise ResultCoherenceError("M3 offer charging slices do not match this request and station")
        if slice_.charger_id != assignment.charger_id or slice_.charger_id not in charger_ids:
            raise ResultCoherenceError("M3 offer charging slices do not match the assigned charger")
    derived_completion = _completion_from_exact_slices(slices, request.required_energy_kwh)
    if offer.completion_minute != derived_completion:
        raise ResultCoherenceError("M3 offer completion does not match the exact charging slices")


def _completion_from_exact_slices(slices: tuple[ChargingSlice, ...], required_energy_kwh: float) -> int | None:
    delivered = 0.0
    for slice_ in sorted(slices, key=lambda item: (item.end_minute, item.start_minute, item.charger_id)):
        delivered += slice_.allocated_power_kw * (slice_.end_minute - slice_.start_minute) / 60.0
        if delivered >= required_energy_kwh - ENERGY_TOLERANCE_KWH:
            return slice_.end_minute
    return None


def encode_recommendation_arguments(
    intent: GroundedIntent, state: AuthoritativeNetworkState
) -> tuple[ToolArgument, ...]:
    """Encode the canonical recommendation call; the minute always comes from authoritative state."""
    return (
        ToolArgument("request_id", intent.request_id),
        ToolArgument("origin_id", _required_text(intent, "origin_id")),
        ToolArgument("connector_type", _required_text(intent, "connector_type")),
        ToolArgument("required_energy_kwh", _required_number(intent, "required_energy_kwh")),
        ToolArgument("max_power_kw", _required_number(intent, "max_power_kw")),
        ToolArgument("energy_deadline_minute", _required_minute(intent, "energy_deadline_minute")),
        ToolArgument("request_minute", state.current_minute),
        ToolArgument("allowed_station_ids", _station_ids(intent.constraint("allowed_station_ids"))),
        ToolArgument("preferred_station_id", _optional_text(intent.constraint("preferred_station_id"))),
    )


def build_initial_network_request(
    arguments: tuple[ToolArgument, ...],
    state: AuthoritativeNetworkState,
    settings: RecommendationSettings,
) -> InitialNetworkRequest:
    """Decode validated tool arguments into the frozen M3.3 initial-request contract."""
    values = {item.name: item.value for item in arguments}
    request_minute = _as_minute(values["request_minute"])
    if request_minute != state.current_minute:
        raise AgentStateError("request minute must equal the authoritative snapshot minute")
    allowed = _as_station_ids(values["allowed_station_ids"])
    if allowed is not None and set(allowed) - set(state.station_ids):
        raise AgentStateError("hard station restriction names a station outside authoritative state")
    preferred = _as_text(values["preferred_station_id"]) or None
    if preferred is not None and preferred not in state.station_ids:
        raise AgentStateError("preferred station is not present in authoritative state")
    return InitialNetworkRequest(
        request_id=_as_text(values["request_id"]),
        request_minute=request_minute,
        origin_id=_as_text(values["origin_id"]),
        connector_type=ConnectorType(_as_text(values["connector_type"])),
        required_energy_kwh=_as_number(values["required_energy_kwh"]),
        max_power_kw=_as_number(values["max_power_kw"]),
        energy_deadline_minute=_as_minute(values["energy_deadline_minute"]),
        allowed_station_ids=allowed,
        preferred_station_id=preferred,
        policy=NetworkPolicy.PREFERRED_STATION if preferred is not None else NetworkPolicy.EARLIEST_COMPLETION,
        travel_times=state.travel_times,
        per_station_solve_limit_seconds=settings.per_station_solve_limit_seconds,
    )


def _validate_read_arguments(arguments: tuple[ToolArgument, ...]) -> bool:
    if len(arguments) != 1 or arguments[0].name != "origin_id":
        return False
    return _is_identity(arguments[0].value)


def _validate_recommend_arguments(arguments: tuple[ToolArgument, ...]) -> bool:
    values = {item.name: item.value for item in arguments}
    if set(values) != set(RECOMMEND_ARGUMENT_NAMES):
        return False
    identities = is_safe_request_id(values["request_id"]) and _is_identity(values["origin_id"])
    demand = _is_connector(values["connector_type"]) and _is_positive_number(values["required_energy_kwh"])
    power = _is_positive_number(values["max_power_kw"])
    minutes = _is_minute(values["energy_deadline_minute"]) and _is_minute(values["request_minute"])
    stations = _is_station_tuple(values["allowed_station_ids"]) and isinstance(values["preferred_station_id"], str)
    return identities and demand and power and minutes and stations


def _is_identity(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_connector(value: object) -> bool:
    return isinstance(value, str) and value in {item.value for item in ConnectorType}


def _is_positive_number(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    return math.isfinite(float(value)) and float(value) > 0


def _is_minute(value: object) -> bool:
    return not isinstance(value, bool) and isinstance(value, int) and value >= 0


def _is_station_tuple(value: object) -> bool:
    if not isinstance(value, tuple):
        return False
    if any(not _is_identity(item) for item in value):
        return False
    return len(set(value)) == len(value)


def _as_text(value: object) -> str:
    if not isinstance(value, str):
        raise AgentStateError("tool argument must be text")
    return value


def _as_number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise AgentStateError("tool argument must be a number")
    return float(value)


def _as_minute(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise AgentStateError("tool argument must be an integer minute")
    return value


def _as_station_ids(value: object) -> tuple[str, ...] | None:
    if not isinstance(value, tuple):
        raise AgentStateError("station restriction must be a tuple")
    if not value:
        return None
    return tuple(_as_text(item) for item in value)


def _required_text(intent: GroundedIntent, name: str) -> str:
    value = _required_constraint(intent, name).value
    if not isinstance(value, str):
        raise AgentGroundingError(f"{name} must be grounded as text")
    return value


def _required_number(intent: GroundedIntent, name: str) -> float:
    value = _required_constraint(intent, name).value
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise AgentGroundingError(f"{name} must be grounded as a number")
    return float(value)


def _required_minute(intent: GroundedIntent, name: str) -> int:
    value = _required_constraint(intent, name).value
    if isinstance(value, bool) or not isinstance(value, int):
        raise AgentGroundingError(f"{name} must be grounded as an integer minute")
    return value


def _required_constraint(intent: GroundedIntent, name: str) -> GroundedConstraint:
    constraint = intent.constraint(name)
    if constraint is None:
        raise AgentGroundingError(f"{name} was not grounded")
    return constraint


def _station_ids(constraint: GroundedConstraint | None) -> tuple[str, ...]:
    """Encode the hard station restriction; an empty tuple means no restriction."""
    if constraint is None:
        return ()
    if not isinstance(constraint.value, tuple):
        raise AgentGroundingError("allowed_station_ids must be grounded as a tuple")
    return constraint.value


def _optional_text(constraint: GroundedConstraint | None) -> str:
    """Encode an optional preference; empty text means no preference."""
    if constraint is None:
        return ""
    if not isinstance(constraint.value, str):
        raise AgentGroundingError("preferred_station_id must be grounded as text")
    return constraint.value
