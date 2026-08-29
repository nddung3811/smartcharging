"""Streaming, idempotent import for provenance-preserving station discovery data."""

from __future__ import annotations

import ast
import csv
import hashlib
import uuid
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.connectors import ConnectorType
from src.db.models.station_discovery import (
    DataImportSnapshot,
    ImportSnapshotStatus,
    StationDiscoveryRecord,
)

DISCOVERY_ID_NAMESPACE = uuid.UUID("f0360000-0000-4000-8000-000000000004")
EXPECTED_COLUMNS = (
    "station_id",
    "station_code",
    "name",
    "operator",
    "province_code",
    "lat",
    "lng",
    "h3_r8",
    "current_type",
    "max_power_kw",
    "num_connectors",
    "connector_types",
    "vehicle_class",
    "op_status",
)


class DiscoveryImportError(RuntimeError):
    pass


class DatasetIdentityConflictError(DiscoveryImportError):
    pass


@dataclass(frozen=True, slots=True)
class DemoEquipmentRule:
    charger_type_code: str
    connector_type: ConnectorType
    connector_count: int
    connector_max_power_kw: Decimal
    quantity: int = 1

    @property
    def aggregate_power_kw(self) -> Decimal:
        return self.connector_max_power_kw * self.connector_count * self.quantity

    def as_json(self) -> dict[str, Any]:
        return {
            "charger_type_code": self.charger_type_code,
            "connector_type": self.connector_type.value,
            "connector_count": self.connector_count,
            "connector_max_power_kw": str(self.connector_max_power_kw),
            "quantity": self.quantity,
        }


@dataclass(frozen=True, slots=True)
class DemoCapabilityRules:
    version: str = "p036-demo-capability-v1"
    ac: DemoEquipmentRule = DemoEquipmentRule("VF_AC_11_2", ConnectorType.TYPE_2, 2, Decimal("11"))
    dc: DemoEquipmentRule = DemoEquipmentRule("VF_DC_60_2", ConnectorType.CCS2, 2, Decimal("60"))
    missing_power: DemoEquipmentRule = DemoEquipmentRule("VF_AC_11_2", ConnectorType.TYPE_2, 2, Decimal("11"))


@dataclass(frozen=True, slots=True)
class DemoCapabilityProfile:
    version: str
    kind: str
    connector_types: tuple[ConnectorType, ...]
    site_power_kw: Decimal
    equipment: tuple[DemoEquipmentRule, ...]
    provenance: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ParsedDiscoveryRecord:
    source_record_id: str
    station_code: str
    name: str
    operator: str | None
    province_code: str | None
    latitude: Decimal
    longitude: Decimal
    h3_r8: str | None
    raw_current_type: str | None
    raw_max_power_kw: Decimal | None
    raw_connector_count: int
    raw_connector_types: tuple[str, ...]
    vehicle_class: str | None
    source_status: str
    raw_payload: dict[str, str]
    capability: DemoCapabilityProfile


@dataclass(frozen=True, slots=True)
class ParsedRow:
    line_number: int
    record: ParsedDiscoveryRecord | None = None
    rejection_reason: str | None = None


@dataclass(slots=True)
class ImportReport:
    dataset_name: str
    dataset_version: str
    checksum_sha256: str
    capability_profile_version: str
    dry_run: bool
    total: int = 0
    valid: int = 0
    rejected: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    conflicted: int = 0
    rejection_reasons: Counter[str] = field(default_factory=Counter)
    profile_counts: Counter[str] = field(default_factory=Counter)

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["rejection_reasons"] = dict(sorted(self.rejection_reasons.items()))
        payload["profile_counts"] = dict(sorted(self.profile_counts.items()))
        return payload


@dataclass(frozen=True, slots=True)
class BatchImportResult:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    conflicted: int = 0


class DiscoveryImportSink(Protocol):
    async def begin(
        self,
        *,
        dataset_name: str,
        dataset_version: str,
        checksum_sha256: str,
        source_identity: dict[str, Any],
        capability_profile_version: str,
    ) -> uuid.UUID: ...

    async def write_batch(
        self,
        snapshot_id: uuid.UUID,
        records: Sequence[ParsedDiscoveryRecord],
    ) -> BatchImportResult: ...

    async def complete(self, snapshot_id: uuid.UUID, report: ImportReport) -> None: ...


class SQLAlchemyDiscoveryImportSink:
    """Chunk-committing sink; safe to resume after an interrupted import."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def begin(
        self,
        *,
        dataset_name: str,
        dataset_version: str,
        checksum_sha256: str,
        source_identity: dict[str, Any],
        capability_profile_version: str,
    ) -> uuid.UUID:
        snapshot = await self.session.scalar(
            select(DataImportSnapshot).where(
                DataImportSnapshot.dataset_name == dataset_name,
                DataImportSnapshot.dataset_version == dataset_version,
                DataImportSnapshot.capability_profile_version == capability_profile_version,
            )
        )
        if snapshot is not None:
            if snapshot.checksum_sha256 != checksum_sha256:
                raise DatasetIdentityConflictError(
                    f"dataset {dataset_name}/{dataset_version} already has checksum " f"{snapshot.checksum_sha256}"
                )
            return snapshot.id

        snapshot_id = uuid.uuid5(
            DISCOVERY_ID_NAMESPACE,
            f"snapshot:{dataset_name}:{dataset_version}:{checksum_sha256}:{capability_profile_version}",
        )
        self.session.add(
            DataImportSnapshot(
                id=snapshot_id,
                dataset_name=dataset_name,
                dataset_version=dataset_version,
                checksum_sha256=checksum_sha256,
                source_identity=source_identity,
                capability_profile_version=capability_profile_version,
                status=ImportSnapshotStatus.IMPORTING.value,
                source_row_count=0,
                valid_row_count=0,
                rejected_row_count=0,
            )
        )
        await self.session.commit()
        return snapshot_id

    async def write_batch(
        self,
        snapshot_id: uuid.UUID,
        records: Sequence[ParsedDiscoveryRecord],
    ) -> BatchImportResult:
        record_ids = [_record_id(snapshot_id, record.source_record_id) for record in records]
        existing = {
            item.id: item
            for item in (
                await self.session.scalars(
                    select(StationDiscoveryRecord).where(StationDiscoveryRecord.id.in_(record_ids))
                )
            ).all()
        }
        created = unchanged = conflicted = 0
        for record, record_id in zip(records, record_ids, strict=True):
            values = _model_values(snapshot_id, record)
            current = existing.get(record_id)
            if current is None:
                self.session.add(StationDiscoveryRecord(id=record_id, **values))
                created += 1
                continue
            if current.snapshot_id != snapshot_id or current.source_record_id != record.source_record_id:
                conflicted += 1
                continue
            if _same_import_values(current, values):
                unchanged += 1
                continue
            conflicted += 1
        await self.session.commit()
        return BatchImportResult(created, 0, unchanged, conflicted)

    async def complete(self, snapshot_id: uuid.UUID, report: ImportReport) -> None:
        snapshot = await self.session.get(DataImportSnapshot, snapshot_id)
        if snapshot is None:
            raise DiscoveryImportError("import snapshot disappeared before completion")
        snapshot.status = ImportSnapshotStatus.COMPLETED.value
        snapshot.source_row_count = report.total
        snapshot.valid_row_count = report.valid
        snapshot.rejected_row_count = report.rejected
        snapshot.report_json = report.as_dict()
        snapshot.completed_at = datetime.now(UTC)
        await self.session.commit()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def build_demo_capability(raw_current_type: str | None, rules: DemoCapabilityRules) -> DemoCapabilityProfile:
    classification = (raw_current_type or "").strip().upper()
    equipment: tuple[DemoEquipmentRule, ...]
    if classification == "AC":
        kind, equipment = "ac_only", (rules.ac,)
    elif classification == "DC":
        kind, equipment = "dc", (rules.dc,)
    elif classification == "MIXED":
        kind, equipment = "mixed", (rules.ac, rules.dc)
    elif not classification:
        kind, equipment = "missing_power_fallback", (rules.missing_power,)
    else:
        raise ValueError("unsupported current_type")
    connectors = tuple(dict.fromkeys(item.connector_type for item in equipment))
    return DemoCapabilityProfile(
        version=rules.version,
        kind=kind,
        connector_types=connectors,
        site_power_kw=sum((item.aggregate_power_kw for item in equipment), Decimal("0")),
        equipment=equipment,
        provenance={
            "classification_source": "raw_current_type",
            "capability_source": "P036_DETERMINISTIC_DEMO_PROFILE",
            "external_equipment_verified": False,
            "raw_equipment_overwritten": False,
            "profile_version": rules.version,
        },
    )


def iter_parsed_rows(path: Path, rules: DemoCapabilityRules) -> Iterator[ParsedRow]:
    seen_ids: set[str] = set()
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != EXPECTED_COLUMNS:
            raise DiscoveryImportError("source CSV columns do not match the expected contract")
        for line_number, raw in enumerate(reader, start=2):
            try:
                record = _parse_row(raw, rules)
                if record.source_record_id in seen_ids:
                    raise ValueError("duplicate_source_record_id")
                seen_ids.add(record.source_record_id)
            except (InvalidOperation, TypeError, ValueError, SyntaxError) as exc:
                yield ParsedRow(line_number, rejection_reason=str(exc) or type(exc).__name__)
                continue
            yield ParsedRow(line_number, record=record)


async def import_discovery_dataset(
    path: Path,
    *,
    dataset_name: str,
    dataset_version: str,
    rules: DemoCapabilityRules,
    sink: DiscoveryImportSink | None = None,
    expected_checksum: str | None = None,
    dry_run: bool = False,
    batch_size: int = 500,
) -> ImportReport:
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    checksum = sha256_file(path)
    if expected_checksum and checksum != expected_checksum.strip().upper():
        raise DatasetIdentityConflictError(
            f"source checksum {checksum} does not match expected {expected_checksum.strip().upper()}"
        )
    report = ImportReport(
        dataset_name=dataset_name,
        dataset_version=dataset_version,
        checksum_sha256=checksum,
        capability_profile_version=rules.version,
        dry_run=dry_run,
    )
    if not dry_run and sink is None:
        raise ValueError("sink is required unless dry_run is enabled")
    snapshot_id = None
    if sink is not None and not dry_run:
        snapshot_id = await sink.begin(
            dataset_name=dataset_name,
            dataset_version=dataset_version,
            checksum_sha256=checksum,
            source_identity={
                "filename": path.name,
                "checksum_sha256": checksum,
                "format": "csv",
            },
            capability_profile_version=rules.version,
        )
    batch: list[ParsedDiscoveryRecord] = []
    for parsed in iter_parsed_rows(path, rules):
        report.total += 1
        if parsed.record is None:
            report.rejected += 1
            report.rejection_reasons[parsed.rejection_reason or "unknown"] += 1
            continue
        report.valid += 1
        report.profile_counts[parsed.record.capability.kind] += 1
        if dry_run:
            continue
        batch.append(parsed.record)
        if len(batch) >= batch_size:
            await _flush_batch(sink, snapshot_id, batch, report)
            batch.clear()
    if batch:
        await _flush_batch(sink, snapshot_id, batch, report)
    if sink is not None and snapshot_id is not None:
        await sink.complete(snapshot_id, report)
    return report


async def _flush_batch(
    sink: DiscoveryImportSink | None,
    snapshot_id: uuid.UUID | None,
    batch: Sequence[ParsedDiscoveryRecord],
    report: ImportReport,
) -> None:
    if sink is None or snapshot_id is None:
        raise DiscoveryImportError("import sink was not initialized")
    outcome = await sink.write_batch(snapshot_id, batch)
    report.created += outcome.created
    report.updated += outcome.updated
    report.unchanged += outcome.unchanged
    report.conflicted += outcome.conflicted


def _parse_row(raw: dict[str, str], rules: DemoCapabilityRules) -> ParsedDiscoveryRecord:
    source_record_id = _required(raw, "station_id", 100)
    station_code = _required(raw, "station_code", 80)
    name = _required(raw, "name", 500)
    latitude = _decimal(raw.get("lat"), "invalid_latitude")
    longitude = _decimal(raw.get("lng"), "invalid_longitude")
    if not Decimal("-90") <= latitude <= Decimal("90"):
        raise ValueError("invalid_latitude")
    if not Decimal("-180") <= longitude <= Decimal("180"):
        raise ValueError("invalid_longitude")
    current_type = _optional(raw.get("current_type"), 20)
    capability = build_demo_capability(current_type, rules)
    raw_power = _optional_decimal(raw.get("max_power_kw"), "invalid_power")
    raw_count = _non_negative_int(raw.get("num_connectors"), "invalid_connector_count")
    if current_type and (raw_power is None or raw_power <= 0 or raw_count <= 0):
        raise ValueError("missing_operational_power")
    connectors = _raw_connector_labels(raw.get("connector_types"))
    return ParsedDiscoveryRecord(
        source_record_id=source_record_id,
        station_code=station_code,
        name=name,
        operator=_optional(raw.get("operator"), 120),
        province_code=_optional(raw.get("province_code"), 20),
        latitude=latitude,
        longitude=longitude,
        h3_r8=_optional(raw.get("h3_r8"), 20),
        raw_current_type=current_type,
        raw_max_power_kw=raw_power,
        raw_connector_count=raw_count,
        raw_connector_types=connectors,
        vehicle_class=_optional(raw.get("vehicle_class"), 30),
        source_status=_required(raw, "op_status", 30).lower(),
        raw_payload={key: value for key, value in raw.items()},
        capability=capability,
    )


def _record_id(snapshot_id: uuid.UUID, source_record_id: str) -> uuid.UUID:
    return uuid.uuid5(DISCOVERY_ID_NAMESPACE, f"record:{snapshot_id}:{source_record_id}")


def _model_values(snapshot_id: uuid.UUID, record: ParsedDiscoveryRecord) -> dict[str, Any]:
    return {
        "snapshot_id": snapshot_id,
        "source_record_id": record.source_record_id,
        "station_code": record.station_code,
        "name": record.name,
        "operator": record.operator,
        "province_code": record.province_code,
        "latitude": record.latitude,
        "longitude": record.longitude,
        "h3_r8": record.h3_r8,
        "raw_current_type": record.raw_current_type,
        "raw_max_power_kw": record.raw_max_power_kw,
        "raw_connector_count": record.raw_connector_count,
        "raw_connector_types": list(record.raw_connector_types),
        "vehicle_class": record.vehicle_class,
        "source_status": record.source_status,
        "raw_payload": record.raw_payload,
        "capability_profile_version": record.capability.version,
        "capability_profile_kind": record.capability.kind,
        "capability_connector_types": [item.value for item in record.capability.connector_types],
        "demo_site_power_kw": record.capability.site_power_kw,
        "demo_equipment": [item.as_json() for item in record.capability.equipment],
        "capability_provenance": record.capability.provenance,
    }


def _same_import_values(current: StationDiscoveryRecord, values: dict[str, Any]) -> bool:
    return all(getattr(current, key) == value for key, value in values.items())


def _required(raw: dict[str, str], key: str, max_length: int) -> str:
    value = (raw.get(key) or "").strip()
    if not value:
        raise ValueError(f"missing_{key}")
    if len(value) > max_length:
        raise ValueError(f"{key}_too_long")
    return value


def _optional(value: str | None, max_length: int) -> str | None:
    result = (value or "").strip() or None
    if result is not None and len(result) > max_length:
        raise ValueError("field_too_long")
    return result


def _decimal(value: str | None, reason: str) -> Decimal:
    result = Decimal((value or "").strip())
    if not result.is_finite():
        raise ValueError(reason)
    return result


def _optional_decimal(value: str | None, reason: str) -> Decimal | None:
    text = (value or "").strip()
    if not text:
        return None
    result = _decimal(text, reason)
    if result <= 0:
        raise ValueError(reason)
    return result


def _non_negative_int(value: str | None, reason: str) -> int:
    number = _decimal(value, reason)
    if number != number.to_integral_value() or number < 0:
        raise ValueError(reason)
    return int(number)


def _raw_connector_labels(value: str | None) -> tuple[str, ...]:
    parsed = ast.literal_eval(value or "[]")
    if not isinstance(parsed, list) or any(not isinstance(item, str) for item in parsed):
        raise ValueError("invalid_raw_connector_types")
    return tuple(parsed)
