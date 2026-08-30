"""Explicit, restartable materialization of discovery records for demo use."""

from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from sqlalchemy import insert, or_, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.connectors import normalize_connector
from src.db.models.catalog import CatalogStatus, ChargerType
from src.db.models.charger import Charger, ChargerConnector
from src.db.models.pricing import PricingPolicy
from src.db.models.station import ChargingStation, StationStatus
from src.db.models.station_discovery import (
    DataImportSnapshot,
    DiscoveryPromotionStatus,
    ImportSnapshotStatus,
    StationDiscoveryRecord,
)
from src.schemas.station import ChargerMixItem, StationProvisionCreate
from src.services.base import utc_now
from src.services.station_provisioning import (
    ResolvedChargerMix,
    canonical_station_code,
    equipment_rows,
    pricing_policy_values,
    resolve_station_charger_mix,
    station_values,
)


class DemoDiscoveryProvisioningBlockedError(RuntimeError):
    pass


OPERATIONAL_COORDINATE_QUANTUM = Decimal("0.000001")


@dataclass(slots=True)
class DemoProvisioningReport:
    snapshot_id: str
    environment: str
    batches: int = 0
    selected: int = 0
    created: int = 0
    unchanged: int = 0
    conflicted: int = 0
    phase_seconds: dict[str, float] = field(default_factory=dict)
    batch_seconds: list[float] = field(default_factory=list)
    max_batch_rows: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class _PreparedStation:
    record: StationDiscoveryRecord
    payload: StationProvisionCreate
    resolved_mixes: tuple[ResolvedChargerMix, ...]
    provisioning_key: str


def assert_demo_provisioning_allowed(environment: str | None = None) -> str:
    runtime_environment = settings.app_env
    requested_environment = environment or runtime_environment
    if runtime_environment == "production" or requested_environment == "production":
        raise DemoDiscoveryProvisioningBlockedError("Bulk demo discovery provisioning is disabled in production")
    if requested_environment not in {"development", "testing"}:
        raise DemoDiscoveryProvisioningBlockedError(
            "Bulk demo discovery provisioning requires development or testing environment"
        )
    return requested_environment


async def provision_demo_discovery_network(
    session: AsyncSession,
    *,
    dataset_name: str = "vgreen-clean-supply",
    dataset_version: str | None = None,
    environment: str | None = None,
    batch_size: int = 100,
    max_batches: int | None = None,
) -> DemoProvisioningReport:
    runtime_environment = assert_demo_provisioning_allowed(environment)
    if batch_size <= 0 or batch_size > 500:
        raise ValueError("batch_size must be between 1 and 500")
    if max_batches is not None and max_batches <= 0:
        raise ValueError("max_batches must be positive")
    snapshot_statement = select(DataImportSnapshot).where(
        DataImportSnapshot.dataset_name == dataset_name,
        DataImportSnapshot.status == ImportSnapshotStatus.COMPLETED.value,
    )
    if dataset_version is not None:
        snapshot_statement = snapshot_statement.where(DataImportSnapshot.dataset_version == dataset_version)
    snapshot = await session.scalar(snapshot_statement.order_by(DataImportSnapshot.completed_at.desc()).limit(1))
    if snapshot is None:
        raise RuntimeError("Completed station discovery snapshot not found")
    report = DemoProvisioningReport(str(snapshot.id), runtime_environment)
    last_id: uuid.UUID | None = None
    while True:
        statement = select(StationDiscoveryRecord).where(
            StationDiscoveryRecord.snapshot_id == snapshot.id,
        )
        if last_id is not None:
            statement = statement.where(StationDiscoveryRecord.id > last_id)
        records = list((await session.scalars(statement.order_by(StationDiscoveryRecord.id).limit(batch_size))).all())
        if not records:
            break
        report.batches += 1
        report.selected += len(records)
        batch_started = time.perf_counter()
        pending = [record for record in records if record.operational_station_id is None]
        started = time.perf_counter()
        templates = await _load_and_validate_templates(session, pending) if pending else {}
        _add_phase_time(report, "validate_templates", started)
        try:
            created, unchanged, conflicted, row_counts = await _provision_batch(
                session,
                snapshot,
                records,
                templates,
                report,
            )
            last_id = records[-1].id
            started = time.perf_counter()
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        _add_phase_time(report, "commit", started)
        report.created += created
        report.unchanged += unchanged
        report.conflicted += conflicted
        report.batch_seconds.append(round(time.perf_counter() - batch_started, 6))
        for name, count in row_counts.items():
            report.max_batch_rows[name] = max(report.max_batch_rows.get(name, 0), count)
        if max_batches is not None and report.batches >= max_batches:
            break
    return report


async def _provision_batch(
    session: AsyncSession,
    snapshot: DataImportSnapshot,
    records: list[StationDiscoveryRecord],
    templates: dict[str, ChargerType],
    report: DemoProvisioningReport,
) -> tuple[int, int, int, dict[str, int]]:
    unchanged = sum(record.operational_station_id is not None for record in records)
    conflicted_records: list[StationDiscoveryRecord] = []
    prepared: list[_PreparedStation] = []
    templates_by_id = {template.id: template for template in templates.values()}
    for record in records:
        if record.operational_station_id is not None:
            continue
        code = canonical_station_code(record.station_code)
        if len(code) > 50:
            conflicted_records.append(record)
            continue
        mixes = [
            ChargerMixItem(
                charger_type_id=templates[item["charger_type_code"]].id,
                quantity=int(item["quantity"]),
            )
            for item in record.demo_equipment
        ]
        payload = StationProvisionCreate(
            code=code,
            name=record.name[:120],
            latitude=_operational_coordinate(record.latitude),
            longitude=_operational_coordinate(record.longitude),
            status=StationStatus.ACTIVE,
            grid_power_limit_kw=record.demo_site_power_kw,
            reserved_power_kw=Decimal("0"),
            charger_mix=mixes,
            idempotency_key=_provisioning_key(record),
        )
        prepared.append(
            _PreparedStation(
                record,
                payload,
                tuple(resolve_station_charger_mix(mixes, templates_by_id)),
                _provisioning_key(record),
            )
        )

    started = time.perf_counter()
    existing = await _existing_stations(session, prepared)
    _add_phase_time(report, "lookup_existing_station", started)
    by_key = {item.provisioning_key: item for item in existing if item.provisioning_key}
    by_code = {item.code: item for item in existing}
    to_insert: list[_PreparedStation] = []
    replayed: list[tuple[StationDiscoveryRecord, ChargingStation]] = []
    reserved_codes = set(by_code)
    for item in prepared:
        key_match = by_key.get(item.provisioning_key)
        if key_match is not None:
            if key_match.code == item.payload.code:
                replayed.append((item.record, key_match))
            else:
                conflicted_records.append(item.record)
            continue
        if item.payload.code in reserved_codes:
            conflicted_records.append(item.record)
            continue
        reserved_codes.add(item.payload.code)
        to_insert.append(item)

    generated_ids = {item.provisioning_key: uuid.uuid4() for item in to_insert}
    station_rows = [
        station_values(
            item.payload,
            station_id=generated_ids[item.provisioning_key],
            metadata_json=_discovery_metadata(item.record, snapshot),
        )
        for item in to_insert
    ]
    inserted_keys: set[str] = set()
    if station_rows:
        started = time.perf_counter()
        result = await session.execute(
            postgresql_insert(ChargingStation)
            .values(station_rows)
            .on_conflict_do_nothing()
            .returning(ChargingStation.provisioning_key)
        )
        inserted_keys = {key for key in result.scalars().all() if key is not None}
        _add_phase_time(report, "insert_stations", started)

    inserted = [item for item in to_insert if item.provisioning_key in inserted_keys]
    concurrent_conflicts = [item for item in to_insert if item.provisioning_key not in inserted_keys]
    if concurrent_conflicts:
        started = time.perf_counter()
        concurrent_existing = await _existing_stations(session, concurrent_conflicts)
        _add_phase_time(report, "lookup_concurrent_conflicts", started)
        concurrent_by_key = {item.provisioning_key: item for item in concurrent_existing if item.provisioning_key}
        for item in concurrent_conflicts:
            match = concurrent_by_key.get(item.provisioning_key)
            if match is not None and match.code == item.payload.code:
                replayed.append((item.record, match))
            else:
                conflicted_records.append(item.record)

    charger_rows: list[dict[str, Any]] = []
    connector_rows: list[dict[str, Any]] = []
    pricing_rows: list[dict[str, Any]] = []
    effective_from = utc_now()
    for item in inserted:
        station_id = generated_ids[item.provisioning_key]
        equipment = equipment_rows(station_id, item.payload.code, item.resolved_mixes)
        charger_rows.extend(equipment.chargers)
        connector_rows.extend(equipment.connectors)
        pricing_rows.append(pricing_policy_values(station_id, effective_from))
    if charger_rows:
        started = time.perf_counter()
        await session.execute(insert(Charger).values(charger_rows))
        _add_phase_time(report, "insert_chargers", started)
    if connector_rows:
        started = time.perf_counter()
        await session.execute(insert(ChargerConnector).values(connector_rows))
        _add_phase_time(report, "insert_connectors", started)
    if pricing_rows:
        started = time.perf_counter()
        await session.execute(insert(PricingPolicy).values(pricing_rows))
        _add_phase_time(report, "insert_pricing", started)

    for item in inserted:
        item.record.operational_station_id = generated_ids[item.provisioning_key]
        item.record.promotion_status = DiscoveryPromotionStatus.PROVISIONED_DEMO.value
    for record, station in replayed:
        record.operational_station_id = station.id
        record.promotion_status = DiscoveryPromotionStatus.PROVISIONED_DEMO.value
    for record in conflicted_records:
        record.promotion_status = DiscoveryPromotionStatus.CONFLICTED.value
    return (
        len(inserted),
        unchanged + len(replayed),
        len(conflicted_records),
        {
            "stations": len(station_rows),
            "chargers": len(charger_rows),
            "connectors": len(connector_rows),
            "pricing": len(pricing_rows),
            "links": len(inserted) + len(replayed) + len(conflicted_records),
        },
    )


async def _existing_stations(
    session: AsyncSession,
    prepared: list[_PreparedStation],
) -> list[ChargingStation]:
    if not prepared:
        return []
    keys = [item.provisioning_key for item in prepared]
    codes = [item.payload.code for item in prepared]
    return list(
        (
            await session.scalars(
                select(ChargingStation).where(
                    or_(
                        ChargingStation.provisioning_key.in_(keys),
                        ChargingStation.code.in_(codes),
                    )
                )
            )
        ).all()
    )


def _discovery_metadata(
    record: StationDiscoveryRecord,
    snapshot: DataImportSnapshot,
) -> dict[str, Any]:
    return {
        "discovery_record_id": str(record.id),
        "dataset_snapshot_id": str(snapshot.id),
        "capability_profile_version": record.capability_profile_version,
        "capability_provenance": record.capability_provenance,
        "coordinate_projection": {
            "source": "station_discovery_record",
            "scale": 6,
            "rounding": "ROUND_HALF_EVEN",
        },
    }


def _add_phase_time(report: DemoProvisioningReport, name: str, started: float) -> None:
    report.phase_seconds[name] = round(
        report.phase_seconds.get(name, 0.0) + time.perf_counter() - started,
        6,
    )


async def _load_and_validate_templates(
    session: AsyncSession,
    records: list[StationDiscoveryRecord],
) -> dict[str, ChargerType]:
    expected: dict[str, dict[str, Any]] = {}
    for record in records:
        for item in record.demo_equipment:
            code = str(item["charger_type_code"])
            previous = expected.setdefault(code, item)
            if previous != item:
                raise RuntimeError(f"Capability profile has inconsistent template rule for {code}")
    templates = {
        item.code: item
        for item in (
            await session.scalars(
                select(ChargerType).where(
                    ChargerType.code.in_(expected),
                    ChargerType.status == CatalogStatus.PUBLISHED,
                )
            )
        ).all()
    }
    for code, rule in expected.items():
        template = templates.get(code)
        if template is None:
            raise RuntimeError(f"Published charger template {code} is required")
        if (
            normalize_connector(template.connector_type).value != rule["connector_type"]
            or template.connector_count != int(rule["connector_count"])
            or template.connector_max_power_kw != Decimal(str(rule["connector_max_power_kw"]))
        ):
            raise RuntimeError(f"Published charger template {code} does not match capability profile")
    return templates


def _provisioning_key(record: StationDiscoveryRecord) -> str:
    return f"discovery-demo:{record.id}:{record.capability_profile_version}"


def _operational_coordinate(value: Decimal) -> Decimal:
    return value.quantize(OPERATIONAL_COORDINATE_QUANTUM, rounding=ROUND_HALF_EVEN)
