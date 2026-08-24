"""Authoritative network-state port for M4.2; the agent never authors runtime truth.

Conversation memory is workflow context only. Every current network fact used by a
recommendation must arrive through this port, whose implementations live outside M4.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from src.verified_charging.agents.m4.contracts import AgentFoundationError
from src.verified_charging.network_offers.contracts import NetworkSnapshotInput, StationTravelTime


class AgentStateError(AgentFoundationError):
    """Authoritative state is missing, incoherent or does not cover the request."""


@dataclass(frozen=True, slots=True)
class AuthoritativeNetworkState:
    """Immutable authoritative snapshot plus the travel data for one origin."""

    snapshot: NetworkSnapshotInput
    travel_times: tuple[StationTravelTime, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.snapshot, NetworkSnapshotInput):
            raise AgentStateError("authoritative state requires a typed network snapshot")
        station_ids = self.station_ids
        if not station_ids:
            raise AgentStateError("authoritative snapshot must contain at least one station")
        if len(set(station_ids)) != len(station_ids):
            raise AgentStateError("authoritative snapshot station identities must be unique")
        travel_ids = tuple(item.station_id for item in self.travel_times)
        if len(set(travel_ids)) != len(travel_ids):
            raise AgentStateError("authoritative travel data must not repeat a station")
        if set(travel_ids) - set(station_ids):
            raise AgentStateError("authoritative travel data references an unknown station")

    @property
    def current_minute(self) -> int:
        """Return the only minute M4 may treat as now."""
        return self.snapshot.current_minute

    @property
    def station_ids(self) -> tuple[str, ...]:
        """Return snapshot station identities in snapshot order."""
        return tuple(state.station.id for state in self.snapshot.stations)

    @property
    def source_sequence_or_version(self) -> str:
        """Derive a deterministic provenance version from the snapshot itself."""
        sequences = ",".join(
            f"{state.station.id}:{state.last_event_sequence}"
            for state in sorted(self.snapshot.stations, key=lambda state: state.station.id)
        )
        return f"minute-{self.snapshot.current_minute}|{sequences}"

    def covers(self, station_ids: tuple[str, ...]) -> bool:
        """Return whether travel data covers every requested station."""
        return set(station_ids) <= {item.station_id for item in self.travel_times}


class AuthoritativeNetworkStateProvider(Protocol):
    """Read-only port onto the latest authoritative network state."""

    def latest_network_state(self, origin_id: str) -> AuthoritativeNetworkState:
        """Return the latest authoritative snapshot and travel data from this origin."""
        ...
