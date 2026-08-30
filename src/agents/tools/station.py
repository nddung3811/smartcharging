import unicodedata
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Annotated, Any, Optional
from uuid import UUID

from langchain_core.tools import InjectedToolArg, tool
from sqlalchemy.ext.asyncio import AsyncSession

from src.agents.tools._common import run_tool, success
from src.db.models.charger import ConnectorStatus
from src.schemas.station import StationResponse
from src.services.base import ResourceNotFoundError
from src.services.station import StationService


def _normalized(value: object) -> str:
    text = unicodedata.normalize("NFD", str(value).casefold())
    normalized = "".join(character for character in text if not unicodedata.combining(character))
    return " ".join(normalized.replace("đ", "d").split())


STATION_QUERY_STOP_WORDS = frozenset(
    {
        "tram",
        "sac",
        "xac",
        "tai",
        "o",
        "xem",
        "den",
        "toi",
        "diem",
    }
)


def _station_terms(value: object) -> tuple[str, ...]:
    return tuple(token for token in _normalized(value).split() if token not in STATION_QUERY_STOP_WORDS)


def _station_similarity(query: str, candidate: object) -> float:
    query_terms = _station_terms(query)
    candidate_terms = _station_terms(candidate)
    if not query_terms or not candidate_terms:
        return 0.0
    query_text = " ".join(query_terms)
    candidate_text = " ".join(candidate_terms)
    token_overlap = len(set(query_terms) & set(candidate_terms)) / len(set(query_terms) | set(candidate_terms))
    sequence = SequenceMatcher(None, query_text, candidate_text).ratio()
    containment = 1.0 if query_text in candidate_text or candidate_text in query_text else 0.0
    return max(containment, token_overlap, sequence)


def _live_station_payload(station) -> dict[str, Any]:
    payload = StationResponse.model_validate(station).model_dump(mode="json")
    connectors = [connector for charger in station.chargers for connector in charger.connectors]
    available = sum(item.status == ConnectorStatus.AVAILABLE for item in connectors)
    occupied = sum(item.status in {ConnectorStatus.OCCUPIED, ConnectorStatus.PLUGGED} for item in connectors)
    current_power = sum((item.current_power_kw for item in connectors), Decimal("0"))
    payload.update(
        total_connectors=len(connectors),
        available_connectors=available,
        occupied_connectors=occupied,
        unavailable_connectors=len(connectors) - available - occupied,
        current_power_kw=str(current_power),
        available_grid_power_kw=str(
            max(Decimal("0"), station.grid_power_limit_kw - station.reserved_power_kw - current_power)
        ),
    )
    return payload


def _rank_nearby_station_items(
    items: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], str]:
    """Rank by verified driving distance, or consistently fall back to radius distance."""

    driving_verified = bool(items) and all(
        item.get("route_source") == "mapbox_driving"
        and item.get("route_distance_km") is not None
        for item in items
    )
    distance_basis = "driving" if driving_verified else "straight_line"
    ranked = sorted(
        items,
        key=lambda item: (
            Decimal(
                item["route_distance_km"]
                if driving_verified
                else item["straight_line_distance_km"]
            ),
            -int(item["available_connectors"]),
            str(item["id"]),
        ),
    )
    return ranked, distance_basis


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
                route_reason_code=route.reason_code,
            )
            items.append(item)
        items, distance_basis = _rank_nearby_station_items(items)
        return success(
            {
                "radius_km": str(radius_km),
                "distance_basis": distance_basis,
                "stations": items,
            }
        )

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
        cleaned_query = " ".join(_station_terms(query))
        exact = [
            item
            for item in stations
            if cleaned_query
            in {
                " ".join(_station_terms(item.code)),
                " ".join(_station_terms(item.name)),
            }
        ]
        substring_matches = [
            item
            for item in stations
            if cleaned_query
            and (
                cleaned_query in " ".join(_station_terms(item.name))
                or cleaned_query in " ".join(_station_terms(item.code))
            )
        ]
        scored = sorted(
            (
                (max(_station_similarity(query, item.name), _station_similarity(query, item.code)), item)
                for item in stations
            ),
            key=lambda pair: pair[0],
            reverse=True,
        )
        fuzzy = [item for score, item in scored if score >= 0.62]
        matches = exact or substring_matches or fuzzy
        if len(matches) == 1:
            return success({"station": _live_station_payload(matches[0]), "candidates": []})
        if not exact and not substring_matches and len(scored) >= 2:
            best_score, best = scored[0]
            runner_up_score = scored[1][0]
            if best_score >= 0.78 and best_score - runner_up_score >= 0.12:
                return success({"station": _live_station_payload(best), "candidates": []})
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
