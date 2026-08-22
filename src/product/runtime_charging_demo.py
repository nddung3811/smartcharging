"""Thin Product-side adapter for the canonical runtime charging lifecycle.

This adapter accepts only authoritative request constraints and timestamped
runtime observations. It contains no vehicle, battery, timer, or scheduling
semantics of its own.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from src.agents.m4.contracts import ActionProposal
from src.domain.charging import EVRequest
from src.optimization.contracts import SessionAssignment
from src.runtime.models import (
    RuntimeFailureCode,
    RuntimeObservation,
    RuntimePhase,
    RuntimeSession,
    ServiceStatus,
    StationRuntimeState,
)
from src.runtime.transitions import (
    ChargerFaulted,
    RuntimeObserved,
    RuntimeTransitionResult,
    SessionAdmitted,
    VehicleConnected,
    VehicleDeparted,
    apply_message,
)


class ChargingLifecycleDemoError(ValueError):
    """An external Product event lacks authoritative runtime inputs."""


@dataclass
class RuntimeChargingDemo:
    """Product integration seam over authoritative M3.2 state.

    Each operational event requires an observation recorded at exactly its
    event minute. Agent workflows never receive these runtime-write methods.
    """

    state: StationRuntimeState

    def admit_from_action_proposal(
        self,
        proposal: ActionProposal,
        request: EVRequest,
        occurred_minute: int,
        source_sequence_or_version: str,
        observation: RuntimeObservation,
    ) -> RuntimeTransitionResult:
        """Admit a request only while its exact network source is still current."""
        if proposal.is_stale(occurred_minute, source_sequence_or_version):
            return self._rejected()
        try:
            session = _session_from_proposal(proposal, request, self.state, occurred_minute)
        except ChargingLifecycleDemoError:
            return self._rejected()
        return self._apply(SessionAdmitted(occurred_minute, self._next_sequence(), observation, session))

    def connect(
        self,
        request_id: str,
        charger_id: str,
        occurred_minute: int,
        observation: RuntimeObservation,
    ) -> RuntimeTransitionResult:
        return self._apply(
            VehicleConnected(occurred_minute, self._next_sequence(), observation, request_id, charger_id)
        )

    def observe(self, observation: RuntimeObservation) -> RuntimeTransitionResult:
        """Advance runtime solely from a complete authoritative observation."""
        return self._apply(RuntimeObserved(observation.observed_minute, self._next_sequence(), observation))

    def fault(
        self,
        charger_id: str,
        occurred_minute: int,
        observation: RuntimeObservation,
    ) -> RuntimeTransitionResult:
        return self._apply(
            ChargerFaulted(
                occurred_minute,
                self._next_sequence(),
                observation,
                self.state.station.id,
                charger_id,
            )
        )

    def depart(
        self,
        request_id: str,
        occurred_minute: int,
        observation: RuntimeObservation,
    ) -> RuntimeTransitionResult:
        return self._apply(VehicleDeparted(occurred_minute, self._next_sequence(), observation, request_id))

    def _next_sequence(self) -> int:
        return self.state.last_event_sequence + 1

    def _rejected(self) -> RuntimeTransitionResult:
        return RuntimeTransitionResult(False, RuntimeFailureCode.INVALID_SESSION_DATA, self.state)

    def _apply(self, message: RuntimeObserved) -> RuntimeTransitionResult:
        if not _valid_observation(message.observation):
            return self._rejected()
        result = apply_message(self.state, message)
        if result.applied:
            self.state = result.state
        return result


def _session_from_proposal(
    proposal: ActionProposal,
    request: EVRequest,
    state: StationRuntimeState,
    occurred_minute: int,
) -> RuntimeSession:
    if proposal.request_id != request.id or proposal.offer_identity.station_id != state.station.id:
        raise ChargingLifecycleDemoError("ActionProposal does not match the authoritative request and station")
    if not _valid_remaining_energy(request.required_energy_kwh):
        raise ChargingLifecycleDemoError("authoritative request energy is not valid runtime remaining energy")
    assignment = _assignment_from_proposal(proposal, request, state, occurred_minute)
    return RuntimeSession(
        request.id,
        state.station.id,
        request.required_connector_type,
        assignment.occupancy_start_minute,
        request.deadline_minute,
        None,
        request.required_energy_kwh,
        request.max_charge_power_kw,
        RuntimePhase.WAITING,
        ServiceStatus.PROTECTED,
        None,
    )


def _assignment_from_proposal(
    proposal: ActionProposal,
    request: EVRequest,
    state: StationRuntimeState,
    occurred_minute: int,
) -> SessionAssignment:
    assignments = tuple(
        item for item in proposal.exact_verified_allocation.assignments if item.request_id == proposal.request_id
    )
    if len(assignments) != 1:
        raise ChargingLifecycleDemoError("ActionProposal must contain one assigned charging session")
    assignment = assignments[0]
    charger = next((item for item in state.station.chargers if item.id == assignment.charger_id), None)
    if (
        assignment.station_id != state.station.id
        or charger is None
        or charger.connector_type is not request.required_connector_type
        or assignment.occupancy_start_minute < occurred_minute
    ):
        raise ChargingLifecycleDemoError("ActionProposal assignment is not admissible by this runtime station")
    return assignment


def _valid_observation(observation: RuntimeObservation) -> bool:
    if observation.observed_minute < 0:
        return False
    for remaining in observation.remaining_energy_kwh_by_request.values():
        if not _valid_remaining_energy(remaining):
            return False
    return True


def _valid_remaining_energy(remaining: object) -> bool:
    return (
        not isinstance(remaining, bool)
        and isinstance(remaining, int | float)
        and math.isfinite(remaining)
        and remaining >= 0
    )
