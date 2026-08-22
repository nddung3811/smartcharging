"""CI-safe parser for explicitly synthetic, OCPP-like recorded fixtures."""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from src.data_pipeline.contracts import ProvenanceRecord, ProvenanceType
from src.data_pipeline.telemetry.contracts import CanonicalTelemetryEvent, ChargerOperationalStatus, TelemetryEventType


def _timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("telemetry timestamp must be an ISO string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("telemetry timestamp must include timezone")
    return parsed


def canonicalize_replay_record(raw: dict[str, Any], *, snapshot_id: str) -> CanonicalTelemetryEvent:
    required = {"station_id", "charger_id", "event_type", "source_timestamp", "received_timestamp", "runtime_minute"}
    missing = required.difference(raw)
    if missing:
        raise ValueError(f"telemetry replay record is missing fields: {', '.join(sorted(missing))}")
    payload = {key: value for key, value in raw.items() if key != "event_id"}
    event_type = TelemetryEventType(str(raw["event_type"]))
    status_value = raw.get("status")
    return CanonicalTelemetryEvent(
        event_id=str(raw.get("event_id") or CanonicalTelemetryEvent.deterministic_event_id(payload)),
        source_event_id=None if raw.get("source_event_id") is None else str(raw["source_event_id"]),
        station_id=str(raw["station_id"]),
        charger_id=str(raw["charger_id"]),
        connector_id=None if raw.get("connector_id") is None else str(raw["connector_id"]),
        event_type=event_type,
        source_timestamp=_timestamp(raw["source_timestamp"]),
        received_timestamp=_timestamp(raw["received_timestamp"]),
        source_protocol="REPLAY",
        source_version=None,
        runtime_minute=int(raw["runtime_minute"]),
        status=None if status_value is None else ChargerOperationalStatus(str(status_value)),
        sequence=None if raw.get("sequence") is None else int(raw["sequence"]),
        measurements={str(key): float(value) for key, value in dict(raw.get("measurements", {})).items()},
        units={str(key): str(value) for key, value in dict(raw.get("units", {})).items()},
        provenance=ProvenanceRecord(
            ProvenanceType.PURE_SYNTHETIC,
            "TELEMETRY_REPLAY_FIXTURE",
            "project-authored synthetic OCPP-like fixture",
            snapshot_id,
            "phase6.0",
            transformation="telemetry_replay_canonicalization",
            transformation_version="phase6.0",
            synthetic_flag=True,
            synthetic_reason="project-authored replay fixture; not operational telemetry",
        ),
        quality_flags=("TEST_FIXTURE", "SOURCE_PAYLOAD_PURE_SYNTHETIC"),
    )


def replay_jsonl_events(path: str | Path, *, snapshot_id: str) -> tuple[CanonicalTelemetryEvent, ...]:
    records: list[CanonicalTelemetryEvent] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            records.append(canonicalize_replay_record(json.loads(line), snapshot_id=snapshot_id))
    return tuple(records)


def replay_records(records: Iterable[dict[str, Any]], *, snapshot_id: str) -> tuple[CanonicalTelemetryEvent, ...]:
    return tuple(canonicalize_replay_record(record, snapshot_id=snapshot_id) for record in records)
