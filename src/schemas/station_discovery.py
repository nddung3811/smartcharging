from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from src.core.connectors import ConnectorType
from src.schemas.common import ORMModel


class StationDiscoveryListItem(ORMModel):
    id: uuid.UUID
    operational_station_id: uuid.UUID | None
    station_code: str
    name: str
    operator: str | None
    province_code: str | None
    latitude: Decimal
    longitude: Decimal
    source_status: str
    capability_profile_kind: str
    capability_connector_types: list[ConnectorType]
    demo_site_power_kw: Decimal


class StationDiscoveryPage(BaseModel):
    items: list[StationDiscoveryListItem]
    next_cursor: str | None = None
    has_more: bool


class StationDiscoveryDetail(StationDiscoveryListItem):
    source_record_id: str
    h3_r8: str | None
    raw_current_type: str | None
    raw_max_power_kw: Decimal | None
    raw_connector_count: int
    raw_connector_types: list[str]
    vehicle_class: str | None
    capability_profile_version: str
    demo_equipment: list[dict[str, Any]]
    capability_provenance: dict[str, Any]
    promotion_status: str


class StationDiscoveryRoute(BaseModel):
    route_distance_km: Decimal | None = Field(default=None, ge=0)
    route_duration_minutes: Decimal | None = Field(default=None, ge=0)
    route_source: str
    route_reason_code: str | None = None


class StationDiscoverySummary(BaseModel):
    snapshot_id: uuid.UUID
    total: int = Field(ge=0)
    operational_projection_count: int = Field(ge=0)
    capability_counts: dict[str, int]
    connector_counts: dict[ConnectorType, int]
