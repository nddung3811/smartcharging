"""Station agent nodes."""

import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Optional

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from src.agents.dialogue import clarification_update, dialogue_frame
from src.agents.formatting import display_schedule_time as _display_schedule_time
from src.agents.nodes._shared import (
    _latest_user_content,
    _manual_location_update,
    _runtime,
    _structured,
    _tool_error,
    _unexpected_error,
)
from src.agents.policy import planned_arguments
from src.agents.prompts import (
    NEARBY_STATION_QUERY_EXTRACTION_SYSTEM_PROMPT,
    STATION_INFORMATION_EXTRACTION_SYSTEM_PROMPT,
)
from src.agents.schemas import (
    NearbyStationQueryExtraction,
    StationInformationExtraction,
    StationResultSelection,
)
from src.agents.state import AgentState
from src.agents.tools import (
    find_nearby_charging_stations,
    get_realtime_station_information,
)
from src.services.routing import RoutingService


def _rounded_minutes(value: object) -> Decimal:
    minutes = Decimal(str(value))
    rounded = minutes.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return max(Decimal("1"), rounded) if minutes > 0 else Decimal("0")


def _station_distance_text(item: dict[str, Any]) -> str:
    straight_line = Decimal(str(item["straight_line_distance_km"]))
    route_distance = item.get("route_distance_km")
    route_duration = item.get("route_duration_minutes")
    if item.get("route_source") == "mapbox_driving" and route_distance is not None and route_duration is not None:
        return (
            f"cách đường thẳng {straight_line:.1f} km; quãng đường lái xe "
            f"{Decimal(str(route_distance)):.1f} km, khoảng "
            f"{_rounded_minutes(route_duration)} phút"
        )
    return f"cách đường thẳng {straight_line:.1f} km " "(chưa lấy được quãng đường lái xe)"


def _select_station_results(
    stations: list[dict[str, Any]],
    selection: StationResultSelection | None,
    *,
    distance_basis: str,
    limit: int | None,
) -> list[dict[str, Any]]:
    """Apply validated presentation operations to trusted station rows."""

    selected = list(stations)
    if selection is not None:
        filters = selection.filters
        if filters.has_available_connectors is True:
            selected = [item for item in selected if int(item["available_connectors"]) > 0]
        elif filters.has_available_connectors is False:
            selected = [item for item in selected if int(item["available_connectors"]) == 0]
        if filters.min_available_connectors is not None:
            selected = [
                item for item in selected if int(item["available_connectors"]) >= filters.min_available_connectors
            ]
        if selection.sort_by == "distance":
            distance_key = "route_distance_km" if distance_basis == "driving" else "straight_line_distance_km"
            selected.sort(
                key=lambda item: (Decimal(str(item[distance_key])), str(item["id"])),
                reverse=selection.sort_order == "desc",
            )
        elif selection.sort_by == "available_connectors":
            selected.sort(
                key=lambda item: (int(item["available_connectors"]), str(item["id"])),
                reverse=selection.sort_order == "desc",
            )
        else:
            selected.sort(
                key=lambda item: (str(item["name"]).casefold(), str(item["id"])),
                reverse=selection.sort_order == "desc",
            )
        if selection.ordinal is not None:
            index = selection.ordinal - 1
            return selected[index : index + 1]
    return selected[:limit] if limit is not None else selected


def _station_selection_subject(selection: StationResultSelection | None) -> str:
    if selection is None:
        return "Trạm sạc gần nhất"
    if selection.ordinal is not None:
        return f"Trạm thứ {selection.ordinal}"
    if selection.sort_by == "distance":
        return "Trạm sạc xa nhất" if selection.sort_order == "desc" else "Trạm sạc gần nhất"
    if selection.sort_by == "available_connectors":
        return "Trạm có nhiều cổng trống nhất" if selection.sort_order == "desc" else "Trạm có ít cổng trống nhất"
    return "Trạm đứng đầu theo tên"


def _wait_for_station_input(
    state: AgentState,
    workflow: str,
    message: str,
    *,
    candidates: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    clarification = clarification_update(state, ["station_query"], message)
    return {
        "messages": [AIMessage(content=clarification["message"])],
        # A clarification is not a station result. Explicitly clear the
        # previous turn's map payload so clients cannot reopen/focus a stale
        # station while the requested station is still unresolved.
        "map_station_ids": [],
        "map_station_focus_id": None,
        "map_presentation": None,
        "selected_station_id": None,
        "missing_fields": ["station_query"],
        "dialogue_frame": dialogue_frame(
            workflow,
            awaiting="station_selection",
            expected_fields=["station_query"],
            base=clarification.get("dialogue_frame"),
        ),
        "clarification_attempts": clarification["clarification_attempts"],
        "clarification_exhausted": clarification["clarification_exhausted"],
        "pending_station_candidates": list(candidates or []),
        "next_action": "wait_for_user",
    }


def _pending_station_id(state: AgentState) -> uuid.UUID | None:
    candidates = state.get("pending_station_candidates", [])
    if not candidates:
        return None
    latest = _latest_user_content(state).casefold().strip()
    if latest.isdigit() and 1 <= int(latest) <= len(candidates):
        return uuid.UUID(str(candidates[int(latest) - 1]["id"]))
    matches = [
        item
        for item in candidates
        if latest
        and latest
        in {
            str(item.get("name") or "").casefold(),
            str(item.get("code") or "").casefold(),
        }
    ]
    return uuid.UUID(str(matches[0]["id"])) if len(matches) == 1 else None


async def find_nearby_stations_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Find active stations around the authenticated browser location."""

    try:
        location_update = await _manual_location_update(state)
        if location_update is not None and location_update.get("current_location") is None:
            return {
                **location_update,
                "messages": [AIMessage(content=str(location_update["validation_message"]))],
                "validation_message": None,
                "map_station_ids": [],
                "next_action": "wait_for_user",
            }
        location = (
            location_update.get("current_location") if location_update is not None else state.get("current_location")
        ) or {}
        latitude = location.get("latitude")
        longitude = location.get("longitude")
        if latitude is None or longitude is None:
            message = (
                "Mình chưa có vị trí để tìm trạm quanh đây. Bạn hãy " "nhập địa chỉ, khu đô thị hoặc địa điểm gần bạn."
            )
            clarification = clarification_update(state, ["current_location_text"], message)
            return {
                **clarification,
                "messages": [AIMessage(content=clarification["message"])],
                "missing_fields": ["current_location_text"],
                "validation_message": None,
                "map_station_ids": [],
                "next_action": "wait_for_user",
            }
        planned = planned_arguments(state, "find_nearby_stations")
        extraction = (
            NearbyStationQueryExtraction.model_validate(planned)
            if planned is not None
            else await _structured(
                state,
                config,
                NEARBY_STATION_QUERY_EXTRACTION_SYSTEM_PROMPT,
                NearbyStationQueryExtraction,
            )
        )
        radius = extraction.radius_km
        if radius is None:
            radius = Decimal(str(state.get("max_search_radius_km") or 10))
        user_id, db = _runtime(state, config)
        result = await find_nearby_charging_stations.ainvoke(
            {
                "latitude": latitude,
                "longitude": longitude,
                "radius_km": radius,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể tìm trạm sạc quanh đây")
        if error:
            return error
        requested_limit = extraction.limit
        selection = extraction.result_selection
        all_stations = result["data"]["stations"]
        stations = _select_station_results(
            all_stations,
            selection,
            distance_basis=str(result["data"].get("distance_basis") or "straight_line"),
            limit=requested_limit,
        )
        visible_result = {
            **result,
            "data": {
                **result["data"],
                "stations": stations,
            },
        }
        station_ids = [str(item["id"]) for item in stations]
        single_result_requested = bool(
            requested_limit == 1 or (selection is not None and selection.ordinal is not None)
        )
        if not stations:
            if selection is not None and selection.ordinal is not None:
                message = f"Không có trạm thứ {selection.ordinal} phù hợp trong bán kính đã chọn."
            else:
                message = "Không tìm thấy trạm sạc đang hoạt động phù hợp gần vị trí của bạn."
        elif len(stations) == 1 and single_result_requested:
            item = stations[0]
            nearest_basis = (
                "theo quãng đường lái xe"
                if result["data"].get("distance_basis") == "driving"
                else "theo khoảng cách đường thẳng"
            )
            subject = _station_selection_subject(selection)
            message = (
                f"{subject} {nearest_basis} là {item['name']} — "
                f"{item['available_connectors']}/{item['total_connectors']} cổng trống, "
                f"{_station_distance_text(item)}. "
                "Mình đã làm nổi bật trạm này trên bản đồ."
            )
        else:
            distance_basis = result["data"].get("distance_basis")
            basis_label = "quãng đường lái xe" if distance_basis == "driving" else "khoảng cách đường thẳng"
            if selection is not None and selection.sort_by == "available_connectors":
                order_label = "số cổng trống giảm dần" if selection.sort_order == "desc" else "số cổng trống tăng dần"
            elif selection is not None and selection.sort_by == "name":
                order_label = "tên Z-A" if selection.sort_order == "desc" else "tên A-Z"
            else:
                order_label = basis_label
            if selection is None and requested_limit is not None:
                title = f"{len(stations)} trạm sạc gần nhất, xếp theo {order_label}:"
            elif selection is not None:
                title = f"{len(stations)} trạm sạc được chọn, xếp theo {order_label}:"
            else:
                title = f"Các trạm gần đây, xếp theo {order_label}:"
            lines = [title]
            for index, item in enumerate(stations, start=1):
                lines.append(
                    f"{index}. {item['name']} — "
                    f"{item['available_connectors']}/{item['total_connectors']} "
                    f"cổng trống, {_station_distance_text(item)}."
                )
            lines.append("Mình đã làm nổi bật các trạm này trên bản đồ.")
            message = "\n".join(lines)
        update: dict[str, Any] = {
            "messages": [AIMessage(content=message)],
            "tool_result": visible_result,
            "map_station_ids": station_ids,
            "map_station_focus_id": station_ids[0] if single_result_requested and station_ids else None,
            "map_presentation": "recommendations" if station_ids else None,
            "selected_station_id": (uuid.UUID(station_ids[0]) if single_result_requested and station_ids else None),
            "missing_fields": [],
            "pending_location_confirmation": None,
            "next_action": "end",
        }
        if location_update is not None:
            update.update(location_update)
            update.update(
                missing_fields=[],
                validation_message=None,
                next_action="end",
            )
        return update
    except Exception as exc:
        return _unexpected_error(exc)


async def get_station_realtime_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Resolve one station and report its current connector/load state."""

    try:
        pending_station_id = _pending_station_id(state)
        planned = planned_arguments(state, "get_station_realtime")
        extraction = (
            StationInformationExtraction.model_validate(planned)
            if planned is not None
            else await _structured(
                state,
                config,
                STATION_INFORMATION_EXTRACTION_SYSTEM_PROMPT,
                StationInformationExtraction,
            )
        )
        if pending_station_id is not None:
            extraction.station_id = pending_station_id
            extraction.station_query = None
        if extraction.station_id is None and not extraction.station_query:
            return _wait_for_station_input(
                state,
                "get_station_realtime",
                "Bạn muốn xem thông tin realtime của trạm nào? Hãy cho mình tên hoặc mã trạm.",
            )
        user_id, db = _runtime(state, config)
        result = await get_realtime_station_information.ainvoke(
            {
                "station_id": extraction.station_id,
                "station_query": extraction.station_query,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể lấy thông tin trạm sạc")
        if error:
            return error
        data = result["data"]
        station = data.get("station")
        candidates = data.get("candidates") or []
        if station is None:
            if candidates:
                options = "\n".join(
                    f"{index}. {item['name']} ({item['code']}) — {item.get('address') or 'chưa có địa chỉ'}"
                    for index, item in enumerate(candidates, start=1)
                )
                message = "Có nhiều trạm phù hợp. Hãy gửi lại tên hoặc mã trạm chính xác:\n" + options
            else:
                message = "Bạn muốn xem thông tin realtime của trạm nào? Hãy cho mình tên hoặc mã trạm."
            return _wait_for_station_input(
                state,
                "get_station_realtime",
                message,
                candidates=candidates,
            )
        status = {
            "active": "đang hoạt động",
            "busy": "đang bận",
            "inactive": "đang tạm ngưng",
            "maintenance": "đang bảo trì",
            "draft": "ở trạng thái bản nháp",
        }.get(station["status"], station["status"])
        message = (
            f"{station['name']} ({station['code']}) hiện {status}, có "
            f"{station['available_connectors']}/{station['total_connectors']} cổng trống. "
            f"Địa chỉ: {station.get('address') or 'chưa cập nhật'}. "
            f"Dữ liệu cập nhật lúc {_display_schedule_time(station.get('updated_at'))}."
        )
        station_id = str(station["id"])
        return {
            "messages": [AIMessage(content=message)],
            "tool_result": result,
            "map_station_ids": [station_id],
            "map_station_focus_id": station_id,
            "map_presentation": "station",
            "selected_station_id": uuid.UUID(station_id),
            "missing_fields": [],
            "pending_station_candidates": [],
            "next_action": "end",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def get_directions_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Resolve a station and report a route from trusted user location."""

    try:
        location_update = await _manual_location_update(state)
        if location_update is not None and location_update.get("current_location") is None:
            return {
                **location_update,
                "messages": [AIMessage(content=str(location_update["validation_message"]))],
                "validation_message": None,
                "map_station_ids": [],
                "next_action": "wait_for_user",
            }
        location = (
            location_update.get("current_location") if location_update is not None else state.get("current_location")
        ) or {}
        if location.get("latitude") is None or location.get("longitude") is None:
            message = (
                "Mình cần vị trí hiện tại để chỉ đường và tính quãng đường. "
                "Bạn hãy nhập địa chỉ, khu đô thị hoặc địa điểm gần bạn."
            )
            clarification = clarification_update(state, ["current_location_text"], message)
            return {
                **clarification,
                "messages": [AIMessage(content=clarification["message"])],
                "missing_fields": ["current_location_text"],
                "validation_message": None,
                "map_station_ids": [],
                "next_action": "wait_for_user",
            }

        pending_station_id = _pending_station_id(state)
        planned = planned_arguments(state, "get_directions")
        extraction = (
            StationInformationExtraction.model_validate(planned)
            if planned is not None
            else await _structured(
                state,
                config,
                STATION_INFORMATION_EXTRACTION_SYSTEM_PROMPT,
                StationInformationExtraction,
            )
        )
        station_id = extraction.station_id
        if pending_station_id is not None:
            station_id = pending_station_id
            extraction.station_query = None
        if station_id is None and not extraction.station_query:
            station_id = state.get("selected_station_id")
        if station_id is None and not extraction.station_query:
            return _wait_for_station_input(
                state,
                "get_directions",
                "Bạn muốn mình chỉ đường tới trạm nào? Hãy cho mình tên hoặc mã trạm.",
            )
        user_id, db = _runtime(state, config)
        result = await get_realtime_station_information.ainvoke(
            {
                "station_id": station_id,
                "station_query": extraction.station_query,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể tìm trạm cần chỉ đường")
        if error:
            return error
        station = result["data"].get("station")
        candidates = result["data"].get("candidates") or []
        if station is None:
            if candidates:
                options = "\n".join(
                    f"{index}. {item['name']} ({item['code']}) — {item.get('address') or 'chưa có địa chỉ'}"
                    for index, item in enumerate(candidates, start=1)
                )
                message = "Có nhiều trạm phù hợp. Hãy chọn đúng tên hoặc mã trạm:\n" + options
            else:
                message = "Bạn muốn mình chỉ đường tới trạm nào? Hãy cho mình tên hoặc mã trạm."
            return _wait_for_station_input(
                state,
                "get_directions",
                message,
                candidates=candidates,
            )

        route = (
            await RoutingService().matrix(
                (Decimal(str(location["latitude"])), Decimal(str(location["longitude"]))),
                [(Decimal(str(station["latitude"])), Decimal(str(station["longitude"])))],
            )
        )[0]
        resolved_id = str(station["id"])
        if route.distance_km is None or route.duration_minutes is None:
            message = (
                f"Mình đã mở trạm {station['name']} ({station['code']}) trên bản đồ, "
                "nhưng dịch vụ định tuyến hiện không khả dụng nên chưa thể cung cấp "
                "quãng đường hoặc thời gian di chuyển đáng tin cậy."
            )
            unavailable_update: dict[str, Any] = {
                "messages": [AIMessage(content=message)],
                "tool_result": {
                    **result,
                    "route": {
                        "distance_km": None,
                        "duration_minutes": None,
                        "source": route.source,
                        "reason_code": route.reason_code,
                    },
                },
                "map_station_ids": [resolved_id],
                "map_station_focus_id": resolved_id,
                "map_presentation": "stations",
                "selected_station_id": uuid.UUID(resolved_id),
                "missing_fields": [],
                "pending_station_candidates": [],
                "pending_location_confirmation": None,
                "next_action": "end",
            }
            if location_update is not None:
                unavailable_update.update(location_update)
                unavailable_update.update(
                    missing_fields=[], validation_message=None, next_action="end"
                )
            return unavailable_update
        distance = route.distance_km.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        duration = route.duration_minutes.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        message = (
            f"Từ vị trí hiện tại đến {station['name']} ({station['code']}) khoảng "
            f"{distance} km và {duration} phút di chuyển. "
            f"Địa chỉ trạm: {station.get('address') or 'chưa cập nhật'}. "
            "Mình đã mở trạm và tuyến đường trên bản đồ."
        )
        update: dict[str, Any] = {
            "messages": [AIMessage(content=message)],
            "tool_result": {
                **result,
                "route": {
                    "distance_km": str(route.distance_km),
                    "duration_minutes": str(route.duration_minutes),
                    "source": route.source,
                },
            },
            "map_station_ids": [resolved_id],
            "map_station_focus_id": resolved_id,
            "map_presentation": "directions",
            "selected_station_id": uuid.UUID(resolved_id),
            "missing_fields": [],
            "pending_station_candidates": [],
            "pending_location_confirmation": None,
            "next_action": "end",
        }
        if location_update is not None:
            update.update(location_update)
            update.update(missing_fields=[], validation_message=None, next_action="end")
        return update
    except Exception as exc:
        return _unexpected_error(exc)


__all__ = ["find_nearby_stations_node", "get_directions_node", "get_station_realtime_node"]
