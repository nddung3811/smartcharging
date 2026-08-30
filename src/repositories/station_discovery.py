from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.connectors import ConnectorType
from src.db.models.station_discovery import (
    DataImportSnapshot,
    ImportSnapshotStatus,
    StationDiscoveryRecord,
)
from src.repositories.spatial import BoundingBox, haversine_km_expression, radius_bounding_box


@dataclass(frozen=True, slots=True)
class DiscoverySpatialFilter:
    bbox: BoundingBox | None = None
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    radius_km: Decimal | None = None


@dataclass(frozen=True, slots=True)
class DiscoveryFilters:
    spatial: DiscoverySpatialFilter
    connector_type: ConnectorType | None = None
    capability_kind: str | None = None
    source_status: str | None = None


@dataclass(frozen=True, slots=True)
class DiscoverySummaryCounts:
    total: int
    operational_projection_count: int
    capability_counts: dict[str, int]
    connector_counts: dict[ConnectorType, int]


class StationDiscoveryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def latest_snapshot(self) -> DataImportSnapshot | None:
        return await self.session.scalar(
            select(DataImportSnapshot)
            .where(DataImportSnapshot.status == ImportSnapshotStatus.COMPLETED.value)
            .order_by(DataImportSnapshot.completed_at.desc(), DataImportSnapshot.id.desc())
            .limit(1)
        )

    async def list_page(
        self,
        snapshot_id: uuid.UUID,
        filters: DiscoveryFilters,
        *,
        after_id: uuid.UUID | None,
        limit: int,
    ) -> list[StationDiscoveryRecord]:
        statement = select(StationDiscoveryRecord).where(
            StationDiscoveryRecord.snapshot_id == snapshot_id,
            *self._conditions(filters),
        )
        if after_id is not None:
            statement = statement.where(StationDiscoveryRecord.id > after_id)
        result = await self.session.scalars(statement.order_by(StationDiscoveryRecord.id).limit(limit + 1))
        return list(result.all())

    async def get(self, record_id: uuid.UUID) -> StationDiscoveryRecord | None:
        return await self.session.scalar(select(StationDiscoveryRecord).where(StationDiscoveryRecord.id == record_id))

    async def summary(
        self,
        snapshot_id: uuid.UUID,
        filters: DiscoveryFilters,
    ) -> DiscoverySummaryCounts:
        conditions = (
            StationDiscoveryRecord.snapshot_id == snapshot_id,
            *self._conditions(filters),
        )
        totals = (
            await self.session.execute(
                select(
                    func.count(StationDiscoveryRecord.id),
                    func.count(StationDiscoveryRecord.operational_station_id),
                ).where(*conditions)
            )
        ).one()
        capability_rows = (
            await self.session.execute(
                select(
                    StationDiscoveryRecord.capability_profile_kind,
                    func.count(StationDiscoveryRecord.id),
                )
                .where(*conditions)
                .group_by(StationDiscoveryRecord.capability_profile_kind)
            )
        ).all()
        connector_counts: dict[ConnectorType, int] = {}
        for connector in ConnectorType:
            connector_counts[connector] = int(
                await self.session.scalar(
                    select(func.count(StationDiscoveryRecord.id)).where(
                        *conditions,
                        StationDiscoveryRecord.capability_connector_types.contains([connector.value]),
                    )
                )
                or 0
            )
        return DiscoverySummaryCounts(
            int(totals[0] or 0),
            int(totals[1] or 0),
            {str(kind): int(count) for kind, count in capability_rows},
            connector_counts,
        )

    @staticmethod
    def _conditions(filters: DiscoveryFilters) -> tuple[object, ...]:
        spatial = filters.spatial
        conditions: list[object] = []
        bbox = spatial.bbox
        if spatial.radius_km is not None:
            center_latitude = spatial.latitude
            center_longitude = spatial.longitude
            if center_latitude is None or center_longitude is None:
                raise ValueError("radius spatial filter requires a center")
            bbox = radius_bounding_box(
                center_latitude,
                center_longitude,
                spatial.radius_km,
            )
        if bbox is not None:
            conditions.extend(
                (
                    StationDiscoveryRecord.latitude.between(
                        bbox.min_latitude,
                        bbox.max_latitude,
                    ),
                    StationDiscoveryRecord.longitude.between(
                        bbox.min_longitude,
                        bbox.max_longitude,
                    ),
                )
            )
        if spatial.radius_km is not None:
            assert center_latitude is not None and center_longitude is not None
            conditions.append(
                haversine_km_expression(
                    StationDiscoveryRecord.latitude,
                    StationDiscoveryRecord.longitude,
                    center_latitude,
                    center_longitude,
                )
                <= spatial.radius_km
            )
        if filters.connector_type is not None:
            conditions.append(
                StationDiscoveryRecord.capability_connector_types.contains([filters.connector_type.value])
            )
        if filters.capability_kind is not None:
            conditions.append(StationDiscoveryRecord.capability_profile_kind == filters.capability_kind)
        if filters.source_status is not None:
            conditions.append(StationDiscoveryRecord.source_status == filters.source_status)
        return tuple(conditions)
