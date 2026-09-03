"""Compound station discovery, compatibility, and reachability capability."""

from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from src.agents.dialogue import clarification_update, dialogue_frame
from src.agents.formatting import display_number, vehicle_label
from src.agents.nodes._shared import _manual_location_update, _runtime, _tool_error, _unexpected_error
from src.agents.state import AgentState
from src.agents.tools import find_nearby_charging_stations, list_user_vehicles
from src.agents.policy import planned_arguments
from src.agents.vehicle_range import estimate_vehicle_range


def _compatible_connectors(station: dict[str, Any], connector_type: str) -> list[dict[str, Any]]:
    expected_type = connector_type.casefold().split(".")[-1]
    return [
        connector
        for charger in station.get("chargers", [])
        for connector in charger.get("connectors", [])
        if str(connector.get("connector_type")).casefold().split(".")[-1] == expected_type
        and str(connector.get("status")).casefold().split(".")[-1] == "available"
    ]


async def station_assistance_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Find a compatible station and conservatively estimate reachability."""

    try:
        location_update = await _manual_location_update(state)
        if location_update is not None and location_update.get("current_location") is None:
            return {
                **location_update,
                "messages": [AIMessage(content=str(location_update["validation_message"]))],
                "validation_message": None,
                "dialogue_frame": dialogue_frame(
                    "station_assistance", awaiting="location", expected_fields=location_update.get("missing_fields", [])
                ),
                "next_action": "wait_for_user",
            }
        location = (
            location_update.get("current_location") if location_update is not None else state.get("current_location")
        ) or {}
        if location.get("latitude") is None or location.get("longitude") is None:
            clarification = clarification_update(
                state,
                ["current_location_text"],
                "Mình cần vị trí hiện tại để tìm trạm và kiểm tra quãng đường.",
            )
            return {
                **clarification,
                "messages": [AIMessage(content=clarification["message"])],
                "missing_fields": ["current_location_text"],
                "dialogue_frame": dialogue_frame(
                    "station_assistance", awaiting="location", expected_fields=["current_location_text"]
                ),
                "next_action": "wait_for_user",
            }
        arguments = planned_arguments(state, "station_assistance") or {}
        selected_vehicle_id = state.get("selected_vehicle_id")
        current_soc = (state.get("extracted_data") or {}).get("current_soc")
        if current_soc is None:
            clarification = clarification_update(
                state,
                ["current_soc"],
                "Xe hiện còn bao nhiêu phần trăm pin?",
            )
            return {
                **clarification,
                "messages": [AIMessage(content=clarification["message"])],
                "missing_fields": ["current_soc"],
                "dialogue_frame": dialogue_frame(
                    "station_assistance", awaiting="charging_fields", expected_fields=["current_soc"]
                ),
                "next_action": "wait_for_user",
            }

        user_id, db = _runtime(state, config)
        vehicles_result = await list_user_vehicles.ainvoke({"active_only": True, "user_id": user_id, "db": db})
        error = _tool_error(vehicles_result, "Không thể lấy thông số xe đã chọn")
        if error:
            return error
        vehicles = list(vehicles_result.get("data", []))
        ordinal = arguments.get("vehicle_ordinal")
        if selected_vehicle_id is not None:
            vehicle = next((item for item in vehicles if str(item.get("id")) == str(selected_vehicle_id)), None)
        elif ordinal is not None and 1 <= int(ordinal) <= len(vehicles):
            vehicle = vehicles[int(ordinal) - 1]
        elif len(vehicles) == 1:
            vehicle = vehicles[0]
        else:
            vehicle = None
        if vehicle is None:
            options = "\n".join(
                f"{index}. {vehicle_label(item)} – {item.get('license_plate') or 'chưa có biển số'}"
                for index, item in enumerate(vehicles, 1)
            )
            return {
                "messages": [
                    AIMessage(
                        content=("Bạn muốn kiểm tra xe nào?\n" + options)
                        if vehicles
                        else "Bạn chưa có xe đang hoạt động trong tài khoản."
                    )
                ],
                "missing_fields": ["vehicle_ordinal"] if vehicles else [],
                "dialogue_frame": dialogue_frame(
                    "station_assistance", awaiting="vehicle_selection", expected_fields=["vehicle_ordinal"]
                ),
                "next_action": "wait_for_user" if vehicles else "end",
            }
        stations_result = await find_nearby_charging_stations.ainvoke(
            {
                "latitude": location["latitude"],
                "longitude": location["longitude"],
                "radius_km": Decimal(str(state.get("max_search_radius_km") or 10)),
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(stations_result, "Không thể tìm trạm phù hợp")
        if error:
            return error
        connector_type = str(vehicle.get("connector_type"))
        compatible = [
            station
            for station in stations_result.get("data", {}).get("stations", [])
            if _compatible_connectors(station, connector_type)
        ]
        if not compatible:
            return {
                "messages": [AIMessage(content=f"Không tìm thấy trạm gần đây có đầu nối {connector_type} đang trống.")],
                "tool_result": stations_result,
                "map_station_ids": [],
                "next_action": "end",
            }

        requested_station_id = arguments.get("station_id") or state.get("selected_station_id")
        station_query = str(arguments.get("station_query") or "").casefold().strip()
        if requested_station_id is not None:
            compatible = [item for item in compatible if str(item.get("id")) == str(requested_station_id)]
        elif station_query:
            compatible = [
                item
                for item in compatible
                if station_query in str(item.get("name", "")).casefold()
                or station_query in str(item.get("code", "")).casefold()
            ]
        if not compatible:
            return {
                "messages": [
                    AIMessage(
                        content="Không tìm thấy trạm được yêu cầu trong bán kính tìm kiếm với đầu nối tương thích đang trống."
                    )
                ],
                "tool_result": stations_result,
                "map_station_ids": [],
                "next_action": "end",
            }
        station = compatible[0]
        distance = Decimal(str(station.get("route_distance_km") or station["straight_line_distance_km"]))
        estimate = estimate_vehicle_range(vehicle, current_soc)
        estimated_range_km = Decimal(str(estimate["estimated_range_km"]))
        max_range_km = Decimal(str(estimate["max_range_km"]))
        used_percent = distance / max_range_km * Decimal("100")
        remaining_percent = max(Decimal("0"), Decimal(str(current_soc)) - used_percent)
        reachable = estimated_range_km >= distance
        duration = station.get("route_duration_minutes")
        reachability = (
            "Xe có đủ pin để tới trạm"
            if reachable
            else "Mức pin hiện tại không đủ an toàn để tới trạm"
        )
        battery_summary = (
            f"Quãng đường này dự kiến dùng khoảng {display_number(used_percent, max_decimal_places=2)}% pin, "
            f"khi tới nơi còn khoảng {display_number(remaining_percent, max_decimal_places=2)}%. "
            "Kết quả thực tế có thể thay đổi theo điều kiện vận hành."
        )
        station_id = str(station["id"])
        return {
            "messages": [
                AIMessage(
                    content=(
                        f"Trạm tương thích gần nhất là {station['name']} ({station['code']}), "
                        f"cách khoảng {distance:.1f} km"
                        + (
                            f", khoảng {display_number(duration, max_decimal_places=1)} phút"
                            if duration is not None
                            else ""
                        )
                        + f". {reachability}. {battery_summary}"
                    )
                )
            ],
            "tool_result": stations_result,
            "map_station_ids": [station_id],
            "map_station_focus_id": station_id,
            "map_presentation": "station",
            "selected_station_id": UUID(station_id),
            "vehicle_id": UUID(str(vehicle["id"])),
            "missing_fields": [],
            "next_action": "end",
        }
    except Exception as exc:
        return _unexpected_error(exc)


__all__ = ["station_assistance_node"]
