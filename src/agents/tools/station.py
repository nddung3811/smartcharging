import unicodedata
from decimal import Decimal
from typing import Annotated, Any, Optional
from uuid import UUID

from langchain_core.tools import InjectedToolArg, tool
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.tools._common import run_tool, success
from src.db.models.charger import ConnectorStatus
from src.models.schemas.station import StationResponse
from src.services.base import ResourceNotFoundError
from src.services.station import StationService


def _normalized(value: object) -> str:
    text = unicodedata.normalize("NFD", str(value).casefold())
    return "".join(character for character in text if not unicodedata.combining(character))


def _live_station_payload(station) -> dict[str, Any]:
    payload = StationResponse.model_validate(station).model_dump(mode="json")
    connectors = [
        connector
        for charger in station.chargers
        for connector in charger.connectors
    ]
    available = sum(item.status == ConnectorStatus.AVAILABLE for item in connectors)
    occupied = sum(item.status in {ConnectorStatus.OCCUPIED, ConnectorStatus.PLUGGED} for item in connectors)
    current_power = sum((item.current_power_kw for item in connectors), Decimal("0"))
    payload.update(
        total_connectors=len(connectors),
        available_connectors=available,
        occupied_connectors=occupied,
        unavailable_connectors=len(connectors) - available - occupied,
        current_power_kw=str(current_power),
        available_grid_power_kw=str(max(Decimal("0"), station.grid_power_limit_kw - station.reserved_power_kw - current_power)),
    )
    return payload


@tool
async def find_nearby_charging_stations(
    latitude: Decimal,
    longitude: Decimal,
    radius_km: Decimal,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Tìm các trạm đang hoạt động quanh vị trí hiện tại theo bán kính."""

    del user_id

    async def operation() -> dict[str, Any]:
        results = await StationService(db).nearby(latitude, longitude, radius_km)
        items = []
        for station, straight_line, route in results:
            item = _live_station_payload(station)
            item.update(
                straight_line_distance_km=str(straight_line),
                route_distance_km=str(route.distance_km) if route.distance_km is not None else None,
                route_duration_minutes=str(route.duration_minutes) if route.duration_minutes is not None else None,
                route_source=route.source,
            )
            items.append(item)
        items.sort(
            key=lambda item: (
                Decimal(item["route_distance_km"])
                if item["route_distance_km"] is not None
                else Decimal(item["straight_line_distance_km"]),
                -int(item["available_connectors"]),
            )
        )
        return success({"radius_km": str(radius_km), "stations": items})

    return await run_tool(operation)


@tool
async def get_realtime_station_information(
    station_id: Optional[UUID] = None,
    station_query: Optional[str] = None,
    *,
    user_id: Annotated[UUID, InjectedToolArg],
    db: Annotated[AsyncSession, InjectedToolArg],
) -> dict[str, Any]:
    """Lấy trạng thái realtime của một trạm theo ID, mã hoặc tên."""

    del user_id

    async def operation() -> dict[str, Any]:
        service = StationService(db)
        if station_id is not None:
            return success({"station": _live_station_payload(await service.get(station_id)), "candidates": []})
        query = _normalized(station_query or "").strip()
        if not query:
            return success({"station": None, "candidates": []})
        stations = await service.list_stations(active_only=True)
        exact = [item for item in stations if query in {_normalized(item.code), _normalized(item.name)}]
        matches = exact or [
            item for item in stations
            if query in _normalized(item.name) or query in _normalized(item.code)
        ]
        if len(matches) == 1:
            return success({"station": _live_station_payload(matches[0]), "candidates": []})
        if not matches:
            raise ResourceNotFoundError("Không tìm thấy trạm sạc phù hợp với tên hoặc mã đã cung cấp.")
        return success(
            {
                "station": None,
                "candidates": [
                    {"id": str(item.id), "code": item.code, "name": item.name, "address": item.address}
                    for item in matches[:10]
                ],
            }
        )

    return await run_tool(operation)


__all__ = ["find_nearby_charging_stations", "get_realtime_station_information"]
