"""Explicit, restartable materialization of discovery records for demo use."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.connectors import normalize_connector
from src.db.models.catalog import CatalogStatus, ChargerType
from src.db.models.station import StationStatus
from src.db.models.station_discovery import (
    DataImportSnapshot,
    DiscoveryPromotionStatus,
    ImportSnapshotStatus,
    StationDiscoveryRecord,
)
from src.schemas.station import ChargerMixItem, StationProvisionCreate
from src.services.base import ConflictError
from src.services.station import StationService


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

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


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
) -> DemoProvisioningReport:
    runtime_environment = assert_demo_provisioning_allowed(environment)
    if batch_size <= 0 or batch_size > 500:
        raise ValueError("batch_size must be between 1 and 500")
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
        templates = await _load_and_validate_templates(session, records)
        service = StationService(session)
        for record in records:
            if record.operational_station_id is not None:
                report.unchanged += 1
                continue
            code = record.station_code.strip().upper()
            if len(code) > 50:
                record.promotion_status = DiscoveryPromotionStatus.CONFLICTED.value
                report.conflicted += 1
                continue
            mixes = [
                ChargerMixItem(
                    charger_type_id=templates[item["charger_type_code"]].id,
                    quantity=int(item["quantity"]),
                )
                for item in record.demo_equipment
            ]
            try:
                station = await service.provision(
                    StationProvisionCreate(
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
                )
            except ConflictError:
                record.promotion_status = DiscoveryPromotionStatus.CONFLICTED.value
                report.conflicted += 1
                continue
            station.metadata_json = {
                **(station.metadata_json or {}),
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
            record.operational_station_id = station.id
            record.promotion_status = DiscoveryPromotionStatus.PROVISIONED_DEMO.value
            report.created += 1
        last_id = records[-1].id
        await session.commit()
    return report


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
