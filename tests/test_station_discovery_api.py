from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, text
from sqlalchemy.dialects import postgresql

from src.api.deps import get_current_user
from src.api.routes import station_discovery as discovery_routes
from src.core.connectors import ConnectorType
from src.core.database import AsyncSessionLocal, get_db
from src.db.models.station_discovery import (
    DataImportSnapshot,
    ImportSnapshotStatus,
    StationDiscoveryRecord,
)
from src.repositories.station_discovery import (
    DiscoverySummaryCounts,
    StationDiscoveryRepository,
)
from src.schemas.station_discovery import StationDiscoveryPage
from src.services.base import BusinessRuleError
from src.services.station_discovery import StationDiscoveryService, build_discovery_query


def _record(number: int) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.UUID(int=number),
        operational_station_id=None,
        station_code=f"S-{number}",
        name=f"Station {number}",
        operator="VinFast",
        province_code="HN",
        latitude=Decimal("21.0"),
        longitude=Decimal("105.8"),
        source_status="operational",
        capability_profile_kind="dc",
        capability_connector_types=["ccs2"],
        demo_site_power_kw=Decimal("120"),
        source_record_id=f"source-{number}",
        h3_r8="88415d6cd1fffff",
        raw_current_type="DC",
        raw_max_power_kw=Decimal("60"),
        raw_connector_count=2,
        raw_connector_types=["DC-60kW"],
        vehicle_class="CAR",
        capability_profile_version="p036-demo-capability-v1",
        demo_equipment=[],
        capability_provenance={},
        promotion_status="discovered",
    )


class _Repository:
    def __init__(self) -> None:
        self.snapshot = SimpleNamespace(id=uuid.uuid4())
        self.records = [_record(1), _record(2), _record(3)]

    async def latest_snapshot(self) -> Any:
        return self.snapshot

    async def list_page(
        self,
        snapshot_id: uuid.UUID,
        filters: Any,
        *,
        after_id: uuid.UUID | None,
        limit: int,
    ) -> list[Any]:
        del filters
        assert snapshot_id == self.snapshot.id
        values = [item for item in self.records if after_id is None or item.id > after_id]
        return values[: limit + 1]

    async def get(self, record_id: uuid.UUID) -> Any:
        return next((item for item in self.records if item.id == record_id), None)

    async def summary(self, snapshot_id: uuid.UUID, filters: Any) -> DiscoverySummaryCounts:
        del filters
        assert snapshot_id == self.snapshot.id
        return DiscoverySummaryCounts(
            total=3,
            operational_projection_count=0,
            capability_counts={"dc": 3},
            connector_counts={connector: 3 if connector.value == "ccs2" else 0 for connector in ConnectorType},
        )


@pytest.mark.asyncio
async def test_cursor_pagination_is_stable_without_duplicates_or_gaps() -> None:
    service = StationDiscoveryService.__new__(StationDiscoveryService)
    service.repository = _Repository()  # type: ignore[assignment]
    query = {
        "bbox": "105,20,106,22",
        "latitude": None,
        "longitude": None,
        "radius_km": None,
        "connector_type": "CCS2",
        "capability_kind": None,
        "source_status": "OPERATIONAL",
        "limit": 2,
    }

    first = await service.list_page(**query, cursor=None)
    second = await service.list_page(**query, cursor=first.next_cursor)

    assert [item.id.int for item in first.items] == [1, 2]
    assert first.has_more is True
    assert first.next_cursor is not None
    assert [item.id.int for item in second.items] == [3]
    assert second.has_more is False
    assert second.next_cursor is None

    with pytest.raises(BusinessRuleError) as error:
        await service.list_page(
            **(query | {"bbox": "104,20,106,22"}),
            cursor=first.next_cursor,
        )
    assert error.value.detail_code == "invalid_discovery_cursor"


@pytest.mark.asyncio
async def test_detail_and_summary_are_separate_server_side_queries() -> None:
    service = StationDiscoveryService.__new__(StationDiscoveryService)
    service.repository = _Repository()  # type: ignore[assignment]

    detail = await service.get(uuid.UUID(int=1))
    summary = await service.summary()

    assert detail.source_record_id == "source-1"
    assert "chargers" not in detail.model_dump()
    assert summary.total == 3
    assert summary.capability_counts == {"dc": 3}
    assert summary.connector_counts[ConnectorType.CCS2] == 3


def test_radius_query_compiles_to_indexed_bbox_and_exact_postgresql_haversine() -> None:
    query = build_discovery_query(
        bbox=None,
        latitude=Decimal("21.0"),
        longitude=Decimal("105.8"),
        radius_km=Decimal("10"),
        connector_type="CCS2",
        capability_kind="dc",
        source_status="operational",
        require_spatial=True,
    )
    conditions = StationDiscoveryRepository._conditions(query.filters)
    statement = select(StationDiscoveryRecord.id).where(*conditions).limit(251)
    sql = str(statement.compile(dialect=postgresql.dialect()))

    assert "station_discovery_records.latitude BETWEEN" in sql
    assert "station_discovery_records.longitude BETWEEN" in sql
    assert "asin" in sql
    assert "least" in sql
    assert "capability_connector_types @>" in sql
    assert "LIMIT" in sql


@pytest.mark.asyncio
async def test_list_api_enforces_hard_limit_and_returns_lightweight_projection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    application = FastAPI()
    application.include_router(discovery_routes.router)
    assert "/station-discovery/{station_id}" in application.openapi()["paths"]
    assert "/station-discovery/summary" in application.openapi()["paths"]

    async def database_override() -> Any:
        yield object()

    async def user_override() -> Any:
        return SimpleNamespace(id=uuid.uuid4())

    record = _record(1)

    class _WorkingService:
        def __init__(self, db: Any) -> None:
            del db

        async def list_page(self, **kwargs: Any) -> StationDiscoveryPage:
            del kwargs
            return StationDiscoveryPage(
                items=[
                    {
                        key: getattr(record, key)
                        for key in (
                            "id",
                            "operational_station_id",
                            "station_code",
                            "name",
                            "operator",
                            "province_code",
                            "latitude",
                            "longitude",
                            "source_status",
                            "capability_profile_kind",
                            "capability_connector_types",
                            "demo_site_power_kw",
                        )
                    }
                ],
                has_more=False,
            )

    monkeypatch.setattr(discovery_routes, "StationDiscoveryService", _WorkingService)
    application.dependency_overrides[get_db] = database_override
    application.dependency_overrides[get_current_user] = user_override
    async with AsyncClient(
        transport=ASGITransport(app=application),
        base_url="http://test",
    ) as client:
        response = await client.get("/station-discovery?bbox=105,20,106,22&limit=100")
        too_large = await client.get("/station-discovery?bbox=105,20,106,22&limit=251")

    assert response.status_code == 200
    payload = response.json()
    assert set(payload["items"][0]) == {
        "id",
        "operational_station_id",
        "station_code",
        "name",
        "operator",
        "province_code",
        "latitude",
        "longitude",
        "source_status",
        "capability_profile_kind",
        "capability_connector_types",
        "demo_site_power_kw",
    }
    assert too_large.status_code == 422


@pytest.mark.asyncio
async def test_ci_postgresql_bbox_query_plan_uses_spatial_range_index() -> None:
    if os.getenv("P036_TEST_MIGRATED_DATABASE") != "1":
        pytest.skip("requires the isolated fresh PostgreSQL service from CI")
    snapshot_id = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        session.add(
            DataImportSnapshot(
                id=snapshot_id,
                dataset_name=f"query-plan-{snapshot_id}",
                dataset_version="fixture-v1",
                checksum_sha256=uuid.uuid4().hex * 2,
                source_identity={"fixture": "postgresql-query-plan"},
                capability_profile_version="query-plan-v1",
                status=ImportSnapshotStatus.COMPLETED.value,
                source_row_count=1000,
                valid_row_count=1000,
                rejected_row_count=0,
                completed_at=datetime.now(UTC),
            )
        )
        session.add_all(
            StationDiscoveryRecord(
                id=uuid.uuid5(snapshot_id, f"record-{index}"),
                snapshot_id=snapshot_id,
                source_record_id=f"record-{index}",
                station_code=f"PLAN-{index}",
                name=f"Query plan station {index}",
                latitude=Decimal("15") + Decimal(index % 900) / Decimal("100"),
                longitude=Decimal("104") + Decimal(index % 300) / Decimal("100"),
                raw_current_type="DC",
                raw_max_power_kw=Decimal("60"),
                raw_connector_count=2,
                raw_connector_types=["DC-60kW"],
                source_status="operational",
                raw_payload={"fixture": str(index)},
                capability_profile_version="query-plan-v1",
                capability_profile_kind="dc",
                capability_connector_types=["ccs2"],
                demo_site_power_kw=Decimal("120"),
                demo_equipment=[],
                capability_provenance={"fixture": True},
            )
            for index in range(1000)
        )
        await session.commit()
        try:
            await session.execute(text("ANALYZE station_discovery_records"))
            await session.execute(text("SET LOCAL enable_seqscan = off"))
            result = await session.execute(
                text(
                    """
                    EXPLAIN
                    SELECT id
                    FROM station_discovery_records
                    WHERE snapshot_id = CAST(:snapshot_id AS uuid)
                      AND latitude BETWEEN 20 AND 22
                      AND longitude BETWEEN 105 AND 106
                    ORDER BY id
                    LIMIT 100
                    """
                ),
                {"snapshot_id": str(snapshot_id)},
            )
            plan = "\n".join(str(row[0]) for row in result.all())
        finally:
            await session.rollback()
            await session.execute(
                delete(StationDiscoveryRecord).where(StationDiscoveryRecord.snapshot_id == snapshot_id)
            )
            await session.execute(delete(DataImportSnapshot).where(DataImportSnapshot.id == snapshot_id))
            await session.commit()

    assert "ix_discovery_snapshot_latitude_id" in plan or "ix_discovery_snapshot_longitude_id" in plan
