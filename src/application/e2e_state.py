"""In-process authoritative network-state composition for the E2E MVP.

The owner is deliberately application infrastructure: M4 receives only the
read-only ``AuthoritativeNetworkStateProvider`` port, while typed M3.2 runtime
results are applied by the application boundary.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, replace

from src.agents.m4.authoritative_state import AgentStateError, AuthoritativeNetworkState
from src.network_offers.contracts import NetworkSnapshotInput, StationTravelTime
from src.runtime.models import StationRuntimeState
from src.runtime.transitions import RuntimeTransitionResult


@dataclass(frozen=True, slots=True)
class RuntimeTransitionPreparation:
    """Opaque, non-mutating proof that a network-wide runtime update can commit."""

    source_station_id: str
    target_minute: int
    aligned_idle_station_ids: tuple[str, ...]
    _source_state: StationRuntimeState
    _authority: object


class InMemoryAuthoritativeNetworkState:
    """Minimal process-local owner of the latest typed station runtime states."""

    def __init__(
        self,
        station_states: tuple[StationRuntimeState, ...],
        travel_minutes_by_origin: Mapping[str, Mapping[str, int]],
    ) -> None:
        if not station_states:
            raise AgentStateError("authoritative state owner requires at least one station")
        station_ids = [state.station.id for state in station_states]
        if len(station_ids) != len(set(station_ids)):
            raise AgentStateError("authoritative state owner requires unique stations")
        for state in station_states:
            state.validate()
        minutes = {state.current_minute for state in station_states}
        if len(minutes) != 1:
            raise AgentStateError("authoritative station states must share one current minute")
        self._states = {state.station.id: deepcopy(state) for state in station_states}
        self._travel = {
            origin_id: dict(minutes_by_station) for origin_id, minutes_by_station in travel_minutes_by_origin.items()
        }
        self._read_count = 0
        self._runtime_update_authority = object()

    @property
    def read_count(self) -> int:
        return self._read_count

    @property
    def station_states(self) -> tuple[StationRuntimeState, ...]:
        return tuple(deepcopy(self._states[station_id]) for station_id in sorted(self._states))

    def station_state(self, station_id: str) -> StationRuntimeState:
        try:
            return deepcopy(self._states[station_id])
        except KeyError as error:
            raise AgentStateError("unknown authoritative station") from error

    def latest_network_state(self, origin_id: str) -> AuthoritativeNetworkState:
        """Return one coherent immutable M3 snapshot for the requested origin."""
        states = self.station_states
        minutes = {state.current_minute for state in states}
        if len(minutes) != 1:
            raise AgentStateError("authoritative station states do not share one current minute")
        try:
            travel = self._travel[origin_id]
        except KeyError as error:
            raise AgentStateError("authoritative travel data lacks the requested origin") from error
        missing = set(self._states) - set(travel)
        if missing:
            raise AgentStateError("authoritative travel data does not cover every station")
        self._read_count += 1
        current_minute = next(iter(minutes))
        return AuthoritativeNetworkState(
            NetworkSnapshotInput(current_minute, states),
            tuple(StationTravelTime(station_id, travel[station_id]) for station_id in sorted(self._states)),
        )

    def prepare_runtime_transition(
        self,
        source_station_id: str,
        target_minute: int,
    ) -> RuntimeTransitionPreparation:
        """Prove network-time coherence and compute legal idle alignment without mutation."""
        if source_station_id not in self._states:
            raise AgentStateError("runtime transition source station is unknown")
        if target_minute < self._states[source_station_id].current_minute:
            raise AgentStateError("runtime transition cannot move authoritative time backwards")
        aligned: list[str] = []
        for station_id, state in self._states.items():
            if station_id == source_station_id or state.current_minute == target_minute:
                continue
            if state.sessions or state.reference_plan.assignments or state.reference_plan.charging_slices:
                raise AgentStateError("active station time may advance only through an authoritative runtime event")
            if state.current_minute > target_minute:
                raise AgentStateError("authoritative station time cannot move backwards")
            aligned.append(station_id)
        return RuntimeTransitionPreparation(
            source_station_id,
            target_minute,
            tuple(sorted(aligned)),
            deepcopy(self._states[source_station_id]),
            self._runtime_update_authority,
        )

    def commit_runtime_transition(
        self,
        result: RuntimeTransitionResult,
        preparation: RuntimeTransitionPreparation,
    ) -> None:
        """Atomically install one applied M3.2 result plus its prevalidated idle alignment."""
        if not isinstance(result, RuntimeTransitionResult) or not result.applied:
            raise AgentStateError("runtime commit requires an applied typed transition result")
        if not isinstance(preparation, RuntimeTransitionPreparation):
            raise AgentStateError("runtime commit requires a typed transition preparation")
        if preparation._authority is not self._runtime_update_authority:
            raise AgentStateError("runtime transition preparation belongs to another state owner")
        source = result.state.station.id
        if source != preparation.source_station_id or result.state.current_minute != preparation.target_minute:
            raise AgentStateError("runtime transition result does not match its network preparation")
        authoritative_source = self._states.get(source)
        if authoritative_source is None or authoritative_source != preparation._source_state:
            raise AgentStateError("runtime transition preparation is stale for its authoritative source state")
        if (
            result.state.last_event_sequence != preparation._source_state.last_event_sequence + 1
            or result.prior_reference != preparation._source_state.reference_plan
        ):
            raise AgentStateError("runtime transition result was not derived from its prepared source state")
        result.state.validate()
        candidate = {station_id: deepcopy(state) for station_id, state in self._states.items()}
        candidate[source] = deepcopy(result.state)
        for station_id in preparation.aligned_idle_station_ids:
            prior = self._states.get(station_id)
            if (
                prior is None
                or prior.sessions
                or prior.reference_plan.assignments
                or prior.reference_plan.charging_slices
            ):
                raise AgentStateError("prepared idle alignment no longer matches authoritative state")
            if prior.current_minute > preparation.target_minute:
                raise AgentStateError("prepared idle alignment would move authoritative time backwards")
            candidate[station_id] = replace(deepcopy(prior), current_minute=preparation.target_minute)
        if {state.current_minute for state in candidate.values()} != {preparation.target_minute}:
            raise AgentStateError("runtime transition would leave an incoherent network minute")
        for state in candidate.values():
            state.validate()
        self._states = candidate
