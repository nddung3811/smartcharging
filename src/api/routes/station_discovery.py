import uuid
from decimal import Decimal

from fastapi import APIRouter, Query

from src.api.deps import CurrentUser, DatabaseSession, OperatorUser
from src.schemas.station_discovery import (
    StationDiscoveryDetail,
    StationDiscoveryPage,
    StationDiscoveryRoute,
    StationDiscoverySummary,
)
from src.services.station_discovery import (
    DISCOVERY_DEFAULT_LIMIT,
    DISCOVERY_HARD_LIMIT,
    StationDiscoveryService,
)

router = APIRouter(prefix="/station-discovery", tags=["Station Discovery"])


@router.get("", response_model=StationDiscoveryPage)
async def list_station_discovery(
    db: DatabaseSession,
    current_user: CurrentUser,
    bbox: str | None = None,
    latitude: Decimal | None = Query(default=None),
    longitude: Decimal | None = Query(default=None),
    radius_km: Decimal | None = Query(default=None),
    connector_type: str | None = None,
    capability_kind: str | None = None,
    source_status: str | None = None,
    limit: int = Query(default=DISCOVERY_DEFAULT_LIMIT, ge=1, le=DISCOVERY_HARD_LIMIT),
    cursor: str | None = None,
) -> StationDiscoveryPage:
    del current_user
    return await StationDiscoveryService(db).list_page(
        bbox=bbox,
        latitude=latitude,
        longitude=longitude,
        radius_km=radius_km,
        connector_type=connector_type,
        capability_kind=capability_kind,
        source_status=source_status,
        limit=limit,
        cursor=cursor,
    )


@router.get("/summary", response_model=StationDiscoverySummary)
async def station_discovery_summary(
    db: DatabaseSession,
    operator: OperatorUser,
    bbox: str | None = None,
    connector_type: str | None = None,
    capability_kind: str | None = None,
    source_status: str | None = None,
) -> StationDiscoverySummary:
    del operator
    return await StationDiscoveryService(db).summary(
        bbox=bbox,
        connector_type=connector_type,
        capability_kind=capability_kind,
        source_status=source_status,
    )


@router.get("/{station_id}/route", response_model=StationDiscoveryRoute)
async def station_discovery_route(
    station_id: uuid.UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
    latitude: Decimal = Query(ge=-90, le=90),
    longitude: Decimal = Query(ge=-180, le=180),
) -> StationDiscoveryRoute:
    del current_user
    return await StationDiscoveryService(db).route(
        station_id,
        latitude=latitude,
        longitude=longitude,
    )


@router.get("/{station_id}", response_model=StationDiscoveryDetail)
async def get_station_discovery(
    station_id: uuid.UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> StationDiscoveryDetail:
    del current_user
    return await StationDiscoveryService(db).get(station_id)
