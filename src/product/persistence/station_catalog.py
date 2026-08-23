from __future__ import annotations

import hashlib
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import String, cast, delete, func, or_, select
from sqlalchemy.orm import Session

from src.data_pipeline.station_registry import RegistryStation, haversine_km, load_registry
from src.product.persistence.models import StationCatalogRow, StationCatalogSnapshotRow


@dataclass(frozen=True)
class StationPage:
    items: list[dict[str, Any]]
    page: int
    page_size: int
    total: int
    snapshot_version: str | None


class StationCatalogRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def replace_snapshot(self, path: Path) -> dict[str, Any]:
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        version = f"registry-{checksum[:16]}"
        stations = load_registry(path)
        existing = self.session.get(StationCatalogSnapshotRow, version)
        if existing is not None and existing.station_count == len(stations):
            return self._snapshot_payload(existing)

        self.session.execute(delete(StationCatalogRow))
        self.session.execute(delete(StationCatalogSnapshotRow))
        self.session.flush()
        snapshot = StationCatalogSnapshotRow(
            snapshot_version=version,
            source_checksum=checksum,
            source_name=path.name,
            station_count=len(stations),
        )
        self.session.add(snapshot)
        self.session.flush()
        self.session.add_all([self._row(station, version) for station in stations])
        self.session.flush()
        return self._snapshot_payload(snapshot)

    def list_stations(
        self,
        *,
        query: str | None = None,
        province_code: str | None = None,
        connector_type: str | None = None,
        page: int = 1,
        page_size: int = 30,
    ) -> StationPage:
        statement = select(StationCatalogRow)
        if query and query.strip():
            pattern = f"%{query.strip()}%"
            statement = statement.where(
                or_(
                    StationCatalogRow.name.ilike(pattern),
                    StationCatalogRow.address.ilike(pattern),
                    StationCatalogRow.commune_name.ilike(pattern),
                )
            )
        if province_code:
            statement = statement.where(StationCatalogRow.province_code == province_code)
        if connector_type:
            statement = statement.where(cast(StationCatalogRow.connector_types, String).ilike(f"%{connector_type}%"))
        total = self.session.scalar(select(func.count()).select_from(statement.subquery())) or 0
        rows = self.session.scalars(
            statement.order_by(StationCatalogRow.name, StationCatalogRow.station_id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = [self._payload(row) for row in rows]
        return StationPage(
            items=items,
            page=page,
            page_size=page_size,
            total=total,
            snapshot_version=items[0]["snapshot_version"] if items else self.current_snapshot_version(),
        )

    def get_station(self, station_id: str) -> dict[str, Any] | None:
        row = self.session.get(StationCatalogRow, station_id)
        return None if row is None else self._payload(row)

    def nearby(
        self,
        *,
        latitude: float,
        longitude: float,
        connector_type: str,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        latitude_delta = 2.0
        longitude_scale = max(math.cos(math.radians(latitude)), 0.2)
        longitude_delta = min(4.0, latitude_delta / longitude_scale)
        statement = select(StationCatalogRow).where(
            StationCatalogRow.latitude.between(latitude - latitude_delta, latitude + latitude_delta),
            StationCatalogRow.longitude.between(longitude - longitude_delta, longitude + longitude_delta),
            cast(StationCatalogRow.connector_types, String).ilike(f"%{connector_type}%"),
        )
        candidates = []
        for row in self.session.scalars(statement):
            distance = haversine_km(latitude, longitude, row.latitude, row.longitude)
            candidates.append((distance, row))
        candidates.sort(key=lambda item: (item[0], item[1].station_id))
        return [dict(self._payload(row), distance_km=distance) for distance, row in candidates[:limit]]

    def current_snapshot_version(self) -> str | None:
        return self.session.scalar(
            select(StationCatalogSnapshotRow.snapshot_version).order_by(
                StationCatalogSnapshotRow.imported_at.desc()
            ).limit(1)
        )

    @staticmethod
    def _row(station: RegistryStation, snapshot_version: str) -> StationCatalogRow:
        payload = asdict(station)
        return StationCatalogRow(
            station_id=station.station_id,
            snapshot_version=snapshot_version,
            name=station.name,
            address=station.address,
            latitude=station.latitude,
            longitude=station.longitude,
            connector_types=[item.value for item in station.connector_types],
            charger_count=station.charger_count,
            charger_power_kw=station.charger_power_kw,
            site_power_kw=station.site_power_kw,
            province_code=station.province_code,
            commune_name=station.commune_name,
            provenance=station.provenance,
            config_src=station.config_src,
            connector_provenance=payload.get("connector_provenance"),
            operational_status="TELEMETRY_UNKNOWN",
        )

    @staticmethod
    def _payload(row: StationCatalogRow) -> dict[str, Any]:
        return {
            "station_id": row.station_id,
            "snapshot_version": row.snapshot_version,
            "name": row.name,
            "address": row.address,
            "latitude": row.latitude,
            "longitude": row.longitude,
            "connector_types": list(row.connector_types),
            "charger_count": row.charger_count,
            "charger_power_kw": row.charger_power_kw,
            "site_power_kw": row.site_power_kw,
            "province_code": row.province_code,
            "commune_name": row.commune_name,
            "provenance": row.provenance,
            "connector_provenance": row.connector_provenance,
            "operational_status": row.operational_status,
            "operational_status_label": "Chưa có dữ liệu trực tuyến",
        }

    @staticmethod
    def _snapshot_payload(row: StationCatalogSnapshotRow) -> dict[str, Any]:
        return {
            "snapshot_version": row.snapshot_version,
            "source_checksum": row.source_checksum,
            "source_name": row.source_name,
            "station_count": row.station_count,
        }
