from __future__ import annotations

import csv
import os
import uuid
from pathlib import Path

import pytest
from sqlalchemy import delete, select

from migrations.versions import f03600000006_add_station_discovery_import as migration
from src.core.database import AsyncSessionLocal
from src.db.models.station_discovery import DataImportSnapshot, StationDiscoveryRecord
from src.services.station_discovery_import import (
    DemoCapabilityRules,
    SQLAlchemyDiscoveryImportSink,
    import_discovery_dataset,
)


def test_discovery_migration_is_additive_on_the_single_m3_head() -> None:
    assert migration.down_revision == "f03600000005"
    assert migration.revision == "f03600000006"


def test_discovery_models_expose_dataset_identity_and_spatial_indexes() -> None:
    snapshot_columns = set(DataImportSnapshot.__table__.columns.keys())
    assert {
        "dataset_name",
        "dataset_version",
        "checksum_sha256",
        "source_identity",
        "capability_profile_version",
        "report_json",
    } <= snapshot_columns

    record_columns = set(StationDiscoveryRecord.__table__.columns.keys())
    assert {
        "snapshot_id",
        "source_record_id",
        "raw_payload",
        "latitude",
        "longitude",
        "capability_connector_types",
        "demo_equipment",
        "capability_provenance",
        "promotion_status",
        "operational_station_id",
    } <= record_columns
    index_names = {index.name for index in StationDiscoveryRecord.__table__.indexes}
    assert {
        "ix_discovery_snapshot_latitude_id",
        "ix_discovery_snapshot_longitude_id",
        "ix_discovery_snapshot_status_id",
        "ix_discovery_capability_connectors_gin",
    } <= index_names
    connector_index = next(
        index
        for index in StationDiscoveryRecord.__table__.indexes
        if index.name == "ix_discovery_capability_connectors_gin"
    )
    assert connector_index.dialect_options["postgresql"]["using"] == "gin"


@pytest.mark.asyncio
async def test_ci_postgresql_discovery_import_is_idempotent(tmp_path: Path) -> None:
    if os.getenv("P036_TEST_MIGRATED_DATABASE") != "1":
        pytest.skip("requires the isolated fresh PostgreSQL service from CI")
    source = tmp_path / "discovery.csv"
    columns = (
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
    with source.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerow(
            {
                "station_id": "ci-station",
                "station_code": "CI-STATION",
                "name": "CI station",
                "operator": "CI",
                "province_code": "HN",
                "lat": "21.0",
                "lng": "105.8",
                "h3_r8": "88415d6cd1fffff",
                "current_type": "DC",
                "max_power_kw": "60",
                "num_connectors": "2",
                "connector_types": "['DC-60kW']",
                "vehicle_class": "CAR",
                "op_status": "OPERATIONAL",
            }
        )
    dataset_version = f"ci-{uuid.uuid4()}"
    async with AsyncSessionLocal() as session:
        sink = SQLAlchemyDiscoveryImportSink(session)
        try:
            first = await import_discovery_dataset(
                source,
                dataset_name="ci-discovery",
                dataset_version=dataset_version,
                rules=DemoCapabilityRules(),
                sink=sink,
            )
            second = await import_discovery_dataset(
                source,
                dataset_name="ci-discovery",
                dataset_version=dataset_version,
                rules=DemoCapabilityRules(),
                sink=sink,
            )
            snapshot = await session.scalar(
                select(DataImportSnapshot).where(
                    DataImportSnapshot.dataset_name == "ci-discovery",
                    DataImportSnapshot.dataset_version == dataset_version,
                )
            )
            assert snapshot is not None
            assert (first.created, first.unchanged, first.conflicted) == (1, 0, 0)
            assert (second.created, second.unchanged, second.conflicted) == (0, 1, 0)
        finally:
            await session.rollback()
            snapshot = await session.scalar(
                select(DataImportSnapshot).where(
                    DataImportSnapshot.dataset_name == "ci-discovery",
                    DataImportSnapshot.dataset_version == dataset_version,
                )
            )
            if snapshot is not None:
                await session.execute(
                    delete(StationDiscoveryRecord).where(StationDiscoveryRecord.snapshot_id == snapshot.id)
                )
                await session.delete(snapshot)
                await session.commit()
