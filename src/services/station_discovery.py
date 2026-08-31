from __future__ import annotations

import base64
import binascii
import hashlib
import json
import uuid
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.connectors import ConnectorContractError, ConnectorType, normalize_connector
from src.repositories.spatial import BoundingBox
from src.repositories.station_discovery import (
    DiscoveryFilters,
    DiscoverySpatialFilter,
    StationDiscoveryRepository,
)
from src.schemas.station_discovery import (
    StationDiscoveryDetail,
    StationDiscoveryListItem,
    StationDiscoveryPage,
    StationDiscoveryRoute,
    StationDiscoverySummary,
)
from src.services.base import BusinessRuleError, ResourceNotFoundError
from src.services.routing import RoutingService

DISCOVERY_DEFAULT_LIMIT = 100
DISCOVERY_HARD_LIMIT = 250
DISCOVERY_CAPABILITY_KINDS = frozenset({"ac_only", "dc", "mixed", "missing_power_fallback"})


@dataclass(frozen=True, slots=True)
class DiscoveryQuery:
    filters: DiscoveryFilters
    scope: str


class StationDiscoveryService:
    def __init__(self, session: AsyncSession) -> None:
        self.repository = StationDiscoveryRepository(session)

    async def list_page(
        self,
        *,
        bbox: str | None,
        latitude: Decimal | None,
        longitude: Decimal | None,
        radius_km: Decimal | None,
        connector_type: str | None,
        capability_kind: str | None,
        source_status: str | None,
        limit: int,
        cursor: str | None,
    ) -> StationDiscoveryPage:
        query = build_discovery_query(
            bbox=bbox,
            latitude=latitude,
            longitude=longitude,
            radius_km=radius_km,
            connector_type=connector_type,
            capability_kind=capability_kind,
            source_status=source_status,
            require_spatial=True,
        )
        if limit <= 0 or limit > DISCOVERY_HARD_LIMIT:
            raise BusinessRuleError(
                f"limit must be between 1 and {DISCOVERY_HARD_LIMIT}",
                detail_code="invalid_discovery_limit",
            )
        snapshot = await self.repository.latest_snapshot()
        if snapshot is None:
            raise ResourceNotFoundError(
                "Chưa nạp dữ liệu mạng lưới trạm. Hãy chạy lệnh nạp dữ liệu discovery.",
                detail_code="station_discovery_snapshot_not_found",
            )
        after_id = _decode_cursor(cursor, snapshot.id, query.scope) if cursor else None
        records = await self.repository.list_page(
            snapshot.id,
            query.filters,
            after_id=after_id,
            limit=limit,
        )
        has_more = len(records) > limit
        items = records[:limit]
        return StationDiscoveryPage(
            items=[StationDiscoveryListItem.model_validate(item) for item in items],
            has_more=has_more,
            next_cursor=(_encode_cursor(snapshot.id, items[-1].id, query.scope) if has_more and items else None),
        )

    async def get(self, record_id: uuid.UUID) -> StationDiscoveryDetail:
        record = await self.repository.get(record_id)
        if record is None:
            raise ResourceNotFoundError(
                "Station discovery record not found",
                detail_code="station_discovery_record_not_found",
            )
        return StationDiscoveryDetail.model_validate(record)

    async def route(
        self,
        record_id: uuid.UUID,
        *,
        latitude: Decimal,
        longitude: Decimal,
    ) -> StationDiscoveryRoute:
        record = await self.repository.get(record_id)
        if record is None:
            raise ResourceNotFoundError(
                "Station discovery record not found",
                detail_code="station_discovery_record_not_found",
            )
        metric = (
            await RoutingService().matrix(
                (latitude, longitude),
                [(record.latitude, record.longitude)],
            )
        )[0]
        return StationDiscoveryRoute(
            route_distance_km=metric.distance_km,
            route_duration_minutes=metric.duration_minutes,
            route_source=metric.source,
            route_reason_code=metric.reason_code,
        )

    async def summary(
        self,
        *,
        bbox: str | None = None,
        connector_type: str | None = None,
        capability_kind: str | None = None,
        source_status: str | None = None,
    ) -> StationDiscoverySummary:
        query = build_discovery_query(
            bbox=bbox,
            latitude=None,
            longitude=None,
            radius_km=None,
            connector_type=connector_type,
            capability_kind=capability_kind,
            source_status=source_status,
            require_spatial=False,
        )
        snapshot = await self.repository.latest_snapshot()
        if snapshot is None:
            raise ResourceNotFoundError(
                "Chưa nạp dữ liệu mạng lưới trạm. Hãy chạy lệnh nạp dữ liệu discovery.",
                detail_code="station_discovery_snapshot_not_found",
            )
        counts = await self.repository.summary(snapshot.id, query.filters)
        return StationDiscoverySummary(
            snapshot_id=snapshot.id,
            total=counts.total,
            operational_projection_count=counts.operational_projection_count,
            capability_counts=counts.capability_counts,
            connector_counts=counts.connector_counts,
        )


def build_discovery_query(
    *,
    bbox: str | None,
    latitude: Decimal | None,
    longitude: Decimal | None,
    radius_km: Decimal | None,
    connector_type: str | None,
    capability_kind: str | None,
    source_status: str | None,
    require_spatial: bool,
) -> DiscoveryQuery:
    parsed_bbox = _parse_bbox(bbox) if bbox else None
    has_center_value = any(value is not None for value in (latitude, longitude, radius_km))
    has_complete_center = all(value is not None for value in (latitude, longitude, radius_km))
    if parsed_bbox is not None and has_center_value:
        raise BusinessRuleError(
            "Use bbox or center/radius, not both",
            detail_code="invalid_discovery_spatial_filter",
        )
    if has_center_value and not has_complete_center:
        raise BusinessRuleError(
            "latitude, longitude and radius_km must be provided together",
            detail_code="invalid_discovery_spatial_filter",
        )
    if require_spatial and parsed_bbox is None and not has_complete_center:
        raise BusinessRuleError(
            "bbox or center/radius is required",
            detail_code="discovery_spatial_filter_required",
        )
    if latitude is not None and not Decimal("-90") <= latitude <= Decimal("90"):
        raise BusinessRuleError("latitude is invalid", detail_code="invalid_discovery_spatial_filter")
    if longitude is not None and not Decimal("-180") <= longitude <= Decimal("180"):
        raise BusinessRuleError("longitude is invalid", detail_code="invalid_discovery_spatial_filter")
    if radius_km is not None and not Decimal("0") < radius_km <= Decimal("200"):
        raise BusinessRuleError("radius_km is invalid", detail_code="invalid_discovery_spatial_filter")
    connector: ConnectorType | None = None
    if connector_type:
        try:
            connector = normalize_connector(connector_type)
        except ConnectorContractError as exc:
            raise BusinessRuleError(str(exc), detail_code=exc.reason_code) from exc
    capability = capability_kind.strip().lower() if capability_kind else None
    if capability is not None and capability not in DISCOVERY_CAPABILITY_KINDS:
        raise BusinessRuleError(
            "capability_kind is invalid",
            detail_code="invalid_discovery_capability",
        )
    status = source_status.strip().lower() if source_status else None
    spatial = DiscoverySpatialFilter(parsed_bbox, latitude, longitude, radius_km)
    scope_payload = {
        "bbox": [str(item) for item in _bbox_values(parsed_bbox)],
        "latitude": str(latitude) if latitude is not None else None,
        "longitude": str(longitude) if longitude is not None else None,
        "radius_km": str(radius_km) if radius_km is not None else None,
        "connector_type": connector.value if connector else None,
        "capability_kind": capability,
        "source_status": status,
    }
    scope = hashlib.sha256(json.dumps(scope_payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
    return DiscoveryQuery(DiscoveryFilters(spatial, connector, capability, status), scope)


def _parse_bbox(value: str) -> BoundingBox:
    try:
        parts = tuple(Decimal(item.strip()) for item in value.split(","))
    except InvalidOperation as exc:
        raise BusinessRuleError(
            "bbox must be min_lon,min_lat,max_lon,max_lat",
            detail_code="invalid_discovery_bbox",
        ) from exc
    if len(parts) != 4:
        raise BusinessRuleError(
            "bbox must be min_lon,min_lat,max_lon,max_lat",
            detail_code="invalid_discovery_bbox",
        )
    min_lon, min_lat, max_lon, max_lat = parts
    if not (
        all(item.is_finite() for item in parts)
        and Decimal("-180") <= min_lon < max_lon <= Decimal("180")
        and Decimal("-90") <= min_lat < max_lat <= Decimal("90")
    ):
        raise BusinessRuleError("bbox is invalid", detail_code="invalid_discovery_bbox")
    return BoundingBox(min_lon, min_lat, max_lon, max_lat)


def _bbox_values(bbox: BoundingBox | None) -> tuple[Decimal, ...]:
    if bbox is None:
        return ()
    return (
        bbox.min_longitude,
        bbox.min_latitude,
        bbox.max_longitude,
        bbox.max_latitude,
    )


def _encode_cursor(snapshot_id: uuid.UUID, record_id: uuid.UUID, scope: str) -> str:
    payload = json.dumps(
        {"snapshot_id": str(snapshot_id), "record_id": str(record_id), "scope": scope},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def _decode_cursor(value: str, snapshot_id: uuid.UUID, scope: str) -> uuid.UUID:
    try:
        padding = "=" * (-len(value) % 4)
        payload = json.loads(base64.urlsafe_b64decode(value + padding))
        if payload["snapshot_id"] != str(snapshot_id) or payload["scope"] != scope:
            raise ValueError
        return uuid.UUID(payload["record_id"])
    except (
        binascii.Error,
        KeyError,
        TypeError,
        UnicodeDecodeError,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        raise BusinessRuleError(
            "cursor is invalid for this discovery query",
            detail_code="invalid_discovery_cursor",
        ) from exc
