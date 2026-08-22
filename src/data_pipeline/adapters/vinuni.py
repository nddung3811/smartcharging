"""Private VinUni historical-data boundary.

This module deliberately accepts a caller-provided field mapping instead of
inventing a VinUni export schema. Raw private files stay outside Git; callers
receive canonical records and a snapshot manifest only.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from src.data_pipeline.adapters.acn import _optional_non_negative, _parse_timestamp
from src.data_pipeline.contracts import CanonicalChargingSession, ProvenanceRecord, ProvenanceType


class DataClassification(StrEnum):
    PUBLIC = "PUBLIC"
    INTERNAL = "INTERNAL"
    CONFIDENTIAL = "CONFIDENTIAL"
    PERSONAL = "PERSONAL"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class VinUniSnapshotManifest:
    dataset_snapshot_id: str
    source_name: str
    source_version: str | None
    retrieved_at: str
    schema_version: str
    record_count: int
    sha256: str
    classification: DataClassification = DataClassification.UNKNOWN
    contains_personal_data: bool = True
    access_scope: str = "PRIVATE"
    retention_class: str = "UNKNOWN"
    provenance_type: ProvenanceType = ProvenanceType.REAL
    synthetic_reason: str | None = None
    quality_flags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not all((self.dataset_snapshot_id, self.source_name, self.retrieved_at, self.schema_version)):
            raise ValueError("VinUni snapshot identity fields must not be empty")
        if self.record_count < 0 or len(self.sha256) != 64:
            raise ValueError("VinUni snapshot metadata is invalid")
        synthetic = self.provenance_type in {ProvenanceType.CALIBRATED_SYNTHETIC, ProvenanceType.PURE_SYNTHETIC}
        if synthetic != (self.synthetic_reason is not None):
            raise ValueError("synthetic VinUni test snapshots require synthetic_reason")


def snapshot_sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True, slots=True)
class VinUniSchemaReport:
    record_count: int
    observed_fields: tuple[str, ...]
    unmapped_fields: tuple[str, ...]
    missing_canonical_fields: tuple[str, ...]
    field_mapping: Mapping[str, str]


def discover_vinuni_schema(
    records: Iterable[Mapping[str, Any]], *, field_map: Mapping[str, str]
) -> VinUniSchemaReport:
    materialized = tuple(records)
    observed = tuple(sorted({str(key) for record in materialized for key in record}))
    mapped_columns = set(field_map.values())
    required = {"session_id", "connection_time"}
    return VinUniSchemaReport(
        len(materialized),
        observed,
        tuple(sorted(set(observed) - mapped_columns)),
        tuple(sorted(field for field in required if field not in field_map)),
        dict(field_map),
    )


def pseudonymous_actor_id(source_identifier: str, secret: str) -> str:
    """Return a stable keyed pseudonym without retaining the source identifier."""
    if not source_identifier or not secret:
        raise ValueError("source identifier and pseudonymization secret are required")
    return hmac.new(secret.encode("utf-8"), source_identifier.encode("utf-8"), hashlib.sha256).hexdigest()


def normalize_vinuni_session(
    raw: Mapping[str, Any],
    *,
    field_map: Mapping[str, str],
    snapshot: VinUniSnapshotManifest,
) -> CanonicalChargingSession:
    """Map an approved source schema into the shared session contract.

    Only canonical fields in ``field_map`` are read. Identity/PII fields not
    mapped here cannot cross the adapter boundary.
    """
    def value(field: str) -> Any:
        column = field_map.get(field)
        return None if column is None else raw.get(column)

    session_id = value("session_id")
    if session_id in (None, ""):
        raise ValueError("VinUni session mapping requires session_id")
    connection, connection_original = _parse_timestamp(value("connection_time"))
    if connection is None:
        raise ValueError("VinUni session mapping requires connection_time")
    disconnect, disconnect_original = _parse_timestamp(value("disconnect_time"))
    done, done_original = _parse_timestamp(value("done_charging_time"))
    departure, departure_original = _parse_timestamp(value("requested_departure"))
    return CanonicalChargingSession(
        session_id=str(session_id),
        site_id=None if value("site_id") is None else str(value("site_id")),
        station_id=None if value("station_id") is None else str(value("station_id")),
        connection_time=connection,
        disconnect_time=disconnect,
        done_charging_time=done,
        kwh_requested=_optional_non_negative(value("kwh_requested"), "kwh_requested"),
        kwh_delivered=_optional_non_negative(value("kwh_delivered"), "kwh_delivered"),
        requested_departure=departure,
        minutes_available=_optional_non_negative(value("minutes_available"), "minutes_available"),
        provenance=ProvenanceRecord(
            snapshot.provenance_type,
            "PRIVATE_HISTORICAL",
            snapshot.source_name,
            snapshot.dataset_snapshot_id,
            snapshot.source_version,
            snapshot.sha256,
            transformation="vinuni_schema_mapping",
            transformation_version=snapshot.schema_version,
            synthetic_flag=snapshot.provenance_type
            in {ProvenanceType.CALIBRATED_SYNTHETIC, ProvenanceType.PURE_SYNTHETIC},
            synthetic_reason=snapshot.synthetic_reason,
            quality_flags=snapshot.quality_flags,
        ),
        original_timestamps={
            "connection_time": connection_original,
            "disconnect_time": disconnect_original,
            "done_charging_time": done_original,
            "requested_departure": departure_original,
        },
    )


def normalize_vinuni_sessions(
    records: Iterable[Mapping[str, Any]], *, field_map: Mapping[str, str], snapshot: VinUniSnapshotManifest
) -> tuple[CanonicalChargingSession, ...]:
    return tuple(normalize_vinuni_session(record, field_map=field_map, snapshot=snapshot) for record in records)
