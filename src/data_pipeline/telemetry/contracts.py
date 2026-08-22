"""Canonical telemetry records; no OCPP version leaks past this boundary."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Any

from src.data_pipeline.contracts import ProvenanceRecord


class TelemetryEventType(StrEnum):
    CHARGER_STATUS = "CHARGER_STATUS"
    METER_SAMPLE = "METER_SAMPLE"
    SESSION_STARTED = "SESSION_STARTED"
    SESSION_ENDED = "SESSION_ENDED"
    FAULT_OBSERVED = "FAULT_OBSERVED"
    RECOVERY_OBSERVED = "RECOVERY_OBSERVED"


class ChargerOperationalStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    OCCUPIED = "OCCUPIED"
    CHARGING = "CHARGING"
    FAULTED = "FAULTED"
    UNAVAILABLE = "UNAVAILABLE"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class CanonicalTelemetryEvent:
    event_id: str
    source_event_id: str | None
    station_id: str
    charger_id: str
    connector_id: str | None
    event_type: TelemetryEventType
    source_timestamp: datetime
    received_timestamp: datetime
    source_protocol: str
    source_version: str | None
    runtime_minute: int | None
    status: ChargerOperationalStatus | None = None
    sequence: int | None = None
    measurements: dict[str, float] = field(default_factory=dict)
    units: dict[str, str] = field(default_factory=dict)
    provenance: ProvenanceRecord | None = None
    quality_flags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not all((self.event_id, self.station_id, self.charger_id, self.source_protocol)):
            raise ValueError("telemetry identity fields must not be empty")
        if self.source_timestamp.tzinfo is None or self.received_timestamp.tzinfo is None:
            raise ValueError("telemetry timestamps must be timezone-aware")
        if self.runtime_minute is not None and self.runtime_minute < 0:
            raise ValueError("runtime minute must not be negative")
        if self.sequence is not None and self.sequence < 0:
            raise ValueError("telemetry sequence must not be negative")
        if self.provenance is None:
            raise ValueError("telemetry events require provenance")
        object.__setattr__(self, "measurements", MappingProxyType(dict(self.measurements)))
        object.__setattr__(self, "units", MappingProxyType(dict(self.units)))

    @staticmethod
    def deterministic_event_id(payload: dict[str, Any]) -> str:
        return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
