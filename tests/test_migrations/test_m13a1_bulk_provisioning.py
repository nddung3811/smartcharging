from __future__ import annotations

import asyncio
import os
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from src.core.database import AsyncSessionLocal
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
from src.services import demo_discovery_provisioning as provisioning
from src.services.station import StationService
from src.services.station_discovery_import import DemoCapabilityRules, build_demo_capability
from src.services.station_provisioning import ProvisioningRows

pytestmark = pytest.mark.skipif(
    os.getenv("P036_TEST_MIGRATED_DATABASE") != "1",
    reason="requires an isolated fresh PostgreSQL database",
)


async def _create_snapshot(kinds: list[str | None]) -> tuple[str, str, list[uuid.UUID]]:
    token = uuid.uuid4().hex[:10]
    dataset_name = f"m13a1-{token}"
    dataset_version = "fixture-v1"
    snapshot_id = uuid.uuid4()
    rules = DemoCapabilityRules()
    record_ids: list[uuid.UUID] = []
    async with AsyncSessionLocal() as session:
        session.add(
            DataImportSnapshot(
                id=snapshot_id,
                dataset_name=dataset_name,
                dataset_version=dataset_version,
                checksum_sha256=uuid.uuid4().hex * 2,
                source_identity={"fixture": "m13a1-bulk"},
                capability_profile_version=rules.version,
                status=ImportSnapshotStatus.COMPLETED.value,
                source_row_count=len(kinds),
                valid_row_count=len(kinds),
                rejected_row_count=0,
                completed_at=datetime.now(UTC),
            )
        )
        for index, kind in enumerate(kinds):
            profile = build_demo_capability(kind, rules)
            record_id = uuid.uuid5(snapshot_id, f"record-{index}")
            record_ids.append(record_id)
            session.add(
                StationDiscoveryRecord(
                    id=record_id,
                    snapshot_id=snapshot_id,
                    source_record_id=f"record-{index}",
                    station_code=f"{token.lower()}-{index}",
                    name=f"M13A.1 {kind or 'fallback'} station",
                    latitude=Decimal("11.5415883") + Decimal(index) / Decimal("100"),
                    longitude=Decimal("108.1234567") + Decimal(index) / Decimal("100"),
                    raw_current_type=kind,
                    raw_max_power_kw=Decimal("60") if kind else None,
                    raw_connector_count=2 if kind else 0,
                    raw_connector_types=[kind] if kind else [],
                    source_status="operational",
                    raw_payload={"fixture": token, "kind": kind or "fallback"},
                    capability_profile_version=profile.version,
                    capability_profile_kind=profile.kind,
                    capability_connector_types=[item.value for item in profile.connector_types],
                    demo_site_power_kw=profile.site_power_kw,
                    demo_equipment=[item.as_json() for item in profile.equipment],
                    capability_provenance=profile.provenance,
                )
            )
        await session.commit()
    return dataset_name, dataset_version, record_ids


async def _published_template(code: str) -> ChargerType:
    async with AsyncSessionLocal() as session:
        template = await session.scalar(
            select(ChargerType).where(
                ChargerType.code == code,
                ChargerType.status == CatalogStatus.PUBLISHED,
            )
        )
        assert template is not None
        return template


@pytest.mark.asyncio
async def test_bulk_profiles_counts_provenance_rerun_and_single_path_equivalence() -> None:
    dataset_name, dataset_version, record_ids = await _create_snapshot(["AC", "DC", "MIXED", None])
    async with AsyncSessionLocal() as session:
        first = await provisioning.provision_demo_discovery_network(
            session,
            dataset_name=dataset_name,
            dataset_version=dataset_version,
            environment="testing",
            batch_size=4,
        )
    assert (first.created, first.unchanged, first.conflicted) == (4, 0, 0)
    assert first.max_batch_rows == {
        "stations": 4,
        "chargers": 5,
        "connectors": 10,
        "pricing": 4,
        "links": 4,
    }

    async with AsyncSessionLocal() as session:
        records = list(
            (
                await session.scalars(
                    select(StationDiscoveryRecord)
                    .where(StationDiscoveryRecord.id.in_(record_ids))
                    .order_by(StationDiscoveryRecord.station_code)
                )
            ).all()
        )
        station_ids = [record.operational_station_id for record in records]
        assert all(station_ids)
        assert await session.scalar(select(func.count(Charger.id)).where(Charger.station_id.in_(station_ids))) == 5
        assert (
            await session.scalar(
                select(func.count(ChargerConnector.id))
                .join(Charger, Charger.id == ChargerConnector.charger_id)
                .where(Charger.station_id.in_(station_ids))
            )
            == 10
        )
        assert (
            await session.scalar(select(func.count(PricingPolicy.id)).where(PricingPolicy.station_id.in_(station_ids)))
            == 4
        )
        first_station = await session.get(ChargingStation, station_ids[0])
        assert first_station is not None
        assert first_station.code == records[0].station_code.upper()
        assert first_station.latitude == Decimal("11.541588")
        assert first_station.metadata_json["discovery_record_id"] == str(records[0].id)
        assert first_station.metadata_json["capability_provenance"]["external_equipment_verified"] is False
        assert first_station.metadata_json["coordinate_projection"]["rounding"] == "ROUND_HALF_EVEN"

    async with AsyncSessionLocal() as session:
        rerun = await provisioning.provision_demo_discovery_network(
            session,
            dataset_name=dataset_name,
            dataset_version=dataset_version,
            environment="testing",
            batch_size=4,
        )
    assert (rerun.created, rerun.unchanged, rerun.conflicted) == (0, 4, 0)

    ac_template = await _published_template("VF_AC_11_2")
    single_code = f"SINGLE-{uuid.uuid4().hex[:8]}"
    async with AsyncSessionLocal() as session:
        single = await StationService(session).provision(
            StationProvisionCreate(
                code=single_code,
                name="Single-path equivalent",
                latitude=Decimal("11.5"),
                longitude=Decimal("108.1"),
                status=StationStatus.ACTIVE,
                grid_power_limit_kw=Decimal("22"),
                charger_mix=[ChargerMixItem(charger_type_id=ac_template.id, quantity=1)],
                idempotency_key=f"single:{single_code}",
            )
        )
        await session.commit()
        bulk_station = await StationService(session).get(station_ids[0])
        single_station = await StationService(session).get(single.id)
        bulk_signature = [
            (
                charger.charger_type.code,
                charger.max_power_kw,
                [(connector.connector_type.value, connector.max_power_kw) for connector in charger.connectors],
            )
            for charger in bulk_station.chargers
        ]
        single_signature = [
            (
                charger.charger_type.code,
                charger.max_power_kw,
                [(connector.connector_type.value, connector.max_power_kw) for connector in charger.connectors],
            )
            for charger in single_station.chargers
        ]
    assert bulk_signature == single_signature


@pytest.mark.asyncio
async def test_bulk_interrupt_resume_conflicts_and_retry_are_batch_isolated() -> None:
    dataset_name, dataset_version, record_ids = await _create_snapshot(["AC"] * 5)
    async with AsyncSessionLocal() as session:
        interrupted = await provisioning.provision_demo_discovery_network(
            session,
            dataset_name=dataset_name,
            dataset_version=dataset_version,
            environment="testing",
            batch_size=2,
            max_batches=2,
        )
    assert (interrupted.batches, interrupted.created) == (2, 4)
    async with AsyncSessionLocal() as session:
        resumed = await provisioning.provision_demo_discovery_network(
            session,
            dataset_name=dataset_name,
            dataset_version=dataset_version,
            environment="testing",
            batch_size=2,
        )
    assert (resumed.created, resumed.unchanged, resumed.conflicted) == (1, 4, 0)

    conflict_name, conflict_version, conflict_ids = await _create_snapshot(["AC", "DC", "MIXED"])
    async with AsyncSessionLocal() as session:
        conflict_records = list(
            (
                await session.scalars(
                    select(StationDiscoveryRecord)
                    .where(StationDiscoveryRecord.id.in_(conflict_ids))
                    .order_by(StationDiscoveryRecord.id)
                )
            ).all()
        )
    ac_template = await _published_template("VF_AC_11_2")
    async with AsyncSessionLocal() as session:
        service = StationService(session)
        await service.provision(
            StationProvisionCreate(
                code=conflict_records[0].station_code,
                name="Code collision",
                latitude=Decimal("10"),
                longitude=Decimal("106"),
                grid_power_limit_kw=Decimal("22"),
                charger_mix=[ChargerMixItem(charger_type_id=ac_template.id, quantity=1)],
                idempotency_key=f"unrelated:{uuid.uuid4()}",
            )
        )
        await service.provision(
            StationProvisionCreate(
                code=f"KEY-{uuid.uuid4().hex[:8]}",
                name="Key collision",
                latitude=Decimal("10"),
                longitude=Decimal("106"),
                grid_power_limit_kw=Decimal("22"),
                charger_mix=[ChargerMixItem(charger_type_id=ac_template.id, quantity=1)],
                idempotency_key=provisioning._provisioning_key(conflict_records[1]),
            )
        )
        await session.commit()
    async with AsyncSessionLocal() as session:
        conflict_report = await provisioning.provision_demo_discovery_network(
            session,
            dataset_name=conflict_name,
            dataset_version=conflict_version,
            environment="testing",
            batch_size=3,
        )
    assert (conflict_report.created, conflict_report.conflicted) == (1, 2)
    async with AsyncSessionLocal() as session:
        statuses = list(
            (
                await session.scalars(
                    select(StationDiscoveryRecord.promotion_status).where(StationDiscoveryRecord.id.in_(conflict_ids))
                )
            ).all()
        )
    assert statuses.count(DiscoveryPromotionStatus.CONFLICTED.value) == 2
    assert statuses.count(DiscoveryPromotionStatus.PROVISIONED_DEMO.value) == 1


@pytest.mark.asyncio
async def test_bulk_batch_rollback_and_concurrent_retry_do_not_publish_partial_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dataset_name, dataset_version, record_ids = await _create_snapshot(["AC", "DC"])
    original_equipment = provisioning.equipment_rows

    def duplicate_connector(*args: object, **kwargs: object) -> ProvisioningRows:
        rows = original_equipment(*args, **kwargs)  # type: ignore[arg-type]
        duplicate = dict(rows.connectors[0])
        duplicate["id"] = uuid.uuid4()
        rows.connectors.append(duplicate)
        return rows

    monkeypatch.setattr(provisioning, "equipment_rows", duplicate_connector)
    async with AsyncSessionLocal() as session:
        with pytest.raises(IntegrityError):
            await provisioning.provision_demo_discovery_network(
                session,
                dataset_name=dataset_name,
                dataset_version=dataset_version,
                environment="testing",
                batch_size=2,
            )
    async with AsyncSessionLocal() as session:
        records = list(
            (
                await session.scalars(select(StationDiscoveryRecord).where(StationDiscoveryRecord.id.in_(record_ids)))
            ).all()
        )
        keys = [provisioning._provisioning_key(record) for record in records]
        assert all(record.operational_station_id is None for record in records)
        assert (
            await session.scalar(
                select(func.count(ChargingStation.id)).where(ChargingStation.provisioning_key.in_(keys))
            )
            == 0
        )

    monkeypatch.setattr(provisioning, "equipment_rows", original_equipment)
    retry_name, retry_version, _ = await _create_snapshot(["AC"])

    async def run_retry() -> provisioning.DemoProvisioningReport:
        async with AsyncSessionLocal() as session:
            return await provisioning.provision_demo_discovery_network(
                session,
                dataset_name=retry_name,
                dataset_version=retry_version,
                environment="testing",
                batch_size=1,
            )

    first, second = await asyncio.wait_for(asyncio.gather(run_retry(), run_retry()), timeout=10)
    assert first.created + second.created == 1
    assert first.unchanged + second.unchanged == 1
    async with AsyncSessionLocal() as session:
        snapshot = await session.scalar(
            select(DataImportSnapshot).where(
                DataImportSnapshot.dataset_name == retry_name,
                DataImportSnapshot.dataset_version == retry_version,
            )
        )
        assert snapshot is not None
        record = await session.scalar(
            select(StationDiscoveryRecord).where(StationDiscoveryRecord.snapshot_id == snapshot.id)
        )
        assert record is not None
        assert record.operational_station_id is not None
        assert (
            await session.scalar(
                select(func.count(ChargingStation.id)).where(
                    ChargingStation.provisioning_key == provisioning._provisioning_key(record)
                )
            )
            == 1
        )
