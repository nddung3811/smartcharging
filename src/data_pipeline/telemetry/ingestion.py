"""Application boundary from canonical telemetry into authoritative runtime state."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from src.application.e2e_state import InMemoryAuthoritativeNetworkState
from src.data_pipeline.telemetry.contracts import CanonicalTelemetryEvent, ChargerOperationalStatus, TelemetryEventType
from src.runtime.models import RuntimeObservation
from src.runtime.orchestration import process_runtime_message
from src.runtime.transitions import ChargerFaulted, ChargerRecovered, RuntimeObserved, RuntimeTransitionResult


class ReconciliationResult(StrEnum):
    APPLIED = "APPLIED"
    DUPLICATE = "DUPLICATE"
    STALE = "STALE"
    CONFLICT = "CONFLICT"
    UNKNOWN_RESOURCE = "UNKNOWN_RESOURCE"
    INVALID = "INVALID"
    IGNORED = "IGNORED"


@dataclass(frozen=True, slots=True)
class TelemetryIngestionOutcome:
    event_id: str
    result: ReconciliationResult
    reason: str | None = None
    transition: RuntimeTransitionResult | None = None
    runtime_message: RuntimeObserved | None = None


class TelemetryRuntimeIngestor:
    """Idempotently maps supported observations through existing runtime transitions.

    The ingestor has no transport, OCPP parser, or hardware command surface.
    It only accepts canonical events and commits typed runtime transition results.
    """

    def __init__(self, owner: InMemoryAuthoritativeNetworkState) -> None:
        self._owner = owner
        self._seen_event_ids: set[str] = set()
        self._latest_source_timestamp: dict[tuple[str, str], datetime] = {}
        self.quarantine: list[TelemetryIngestionOutcome] = []

    def ingest(self, event: CanonicalTelemetryEvent) -> TelemetryIngestionOutcome:
        if event.event_id in self._seen_event_ids:
            return TelemetryIngestionOutcome(event.event_id, ReconciliationResult.DUPLICATE)
        try:
            state = self._owner.station_state(event.station_id)
        except Exception:
            return self._quarantine(event, ReconciliationResult.UNKNOWN_RESOURCE, "unknown station")
        if event.charger_id not in {charger.id for charger in state.station.chargers}:
            return self._quarantine(event, ReconciliationResult.UNKNOWN_RESOURCE, "unknown charger")
        if event.runtime_minute is None:
            return self._quarantine(event, ReconciliationResult.INVALID, "runtime minute mapping is required")
        key = (event.station_id, event.charger_id)
        latest = self._latest_source_timestamp.get(key)
        if latest is not None and event.source_timestamp < latest:
            return self._quarantine(event, ReconciliationResult.STALE, "source event timestamp is older than applied state")
        if event.runtime_minute < state.current_minute:
            return self._quarantine(event, ReconciliationResult.STALE, "runtime minute precedes authoritative state")
        message = self._runtime_message(event, state)
        if message is None:
            self._seen_event_ids.add(event.event_id)
            self._latest_source_timestamp[key] = event.source_timestamp
            return TelemetryIngestionOutcome(event.event_id, ReconciliationResult.IGNORED, "event has no supported runtime transition")
        preparation = self._owner.prepare_runtime_transition(event.station_id, event.runtime_minute)
        transition = process_runtime_message(state, message)
        if not transition.applied:
            return self._quarantine(event, ReconciliationResult.CONFLICT, str(transition.code))
        self._owner.commit_runtime_transition(transition, preparation)
        self._seen_event_ids.add(event.event_id)
        self._latest_source_timestamp[key] = event.source_timestamp
        return TelemetryIngestionOutcome(
            event.event_id,
            ReconciliationResult.APPLIED,
            transition=transition,
            runtime_message=message,
        )

    def _runtime_message(self, event: CanonicalTelemetryEvent, state):
        observation = RuntimeObservation(
            event.runtime_minute or 0,
            {session.request_id: session.remaining_energy_kwh for session in state.sessions},
        )
        common = (event.runtime_minute or 0, state.last_event_sequence + 1, observation)
        fault = event.event_type is TelemetryEventType.FAULT_OBSERVED or (
            event.event_type is TelemetryEventType.CHARGER_STATUS and event.status is ChargerOperationalStatus.FAULTED
        )
        recovery = event.event_type is TelemetryEventType.RECOVERY_OBSERVED or (
            event.event_type is TelemetryEventType.CHARGER_STATUS and event.status is ChargerOperationalStatus.AVAILABLE
        )
        if fault:
            return ChargerFaulted(*common, station_id=event.station_id, charger_id=event.charger_id)
        if recovery:
            charger = next(item for item in state.station.chargers if item.id == event.charger_id)
            if charger.status.value == ChargerOperationalStatus.AVAILABLE.value:
                return None
            return ChargerRecovered(*common, station_id=event.station_id, charger_id=event.charger_id)
        return None

    def _quarantine(
        self, event: CanonicalTelemetryEvent, result: ReconciliationResult, reason: str
    ) -> TelemetryIngestionOutcome:
        outcome = TelemetryIngestionOutcome(event.event_id, result, reason)
        self.quarantine.append(outcome)
        return outcome

    def report(self) -> dict[str, int]:
        counts = {result.value: 0 for result in ReconciliationResult}
        counts["events_seen"] = len(self._seen_event_ids)
        for item in self.quarantine:
            counts[item.result.value] += 1
        return counts
