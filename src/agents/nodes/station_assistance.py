"""Compound station discovery, compatibility, and reachability capability."""

from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from src.agents.dialogue import clarification_update, dialogue_frame
from src.agents.formatting import display_number
from src.agents.nodes._shared import _manual_location_update, _runtime, _tool_error, _unexpected_error
from src.agents.state import AgentState
from src.agents.tools import find_nearby_charging_stations, list_user_vehicles

FALLBACK_CONSUMPTION_KWH_PER_100_KM = Decimal("20")
MINIMUM_ARRIVAL_RESERVE_PERCENT = Decimal("5")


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
        selected_vehicle_id = state.get("selected_vehicle_id")
        if selected_vehicle_id is None:
            return {
                "error_code": "vehicle_not_selected",
                "error_message": "Hãy chọn xe trên giao diện để mình kiểm tra đầu nối và khả năng tới trạm.",
                "retryable": False,
                "next_action": "handle_error",
            }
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
        vehicle = next(
            (item for item in vehicles_result.get("data", []) if str(item.get("id")) == str(selected_vehicle_id)),
            None,
        )
        if vehicle is None:
            return {
                "error_code": "selected_vehicle_unavailable",
                "error_message": "Xe đã chọn không còn khả dụng.",
                "retryable": False,
                "next_action": "handle_error",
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
                "map_station_ids": [],
                "next_action": "end",
            }

        station = compatible[0]
        distance = Decimal(str(station.get("route_distance_km") or station["straight_line_distance_km"]))
        battery = Decimal(str(vehicle["battery_capacity_kwh"]))
        soc = Decimal(str(current_soc))
        usable_kwh = battery * max(Decimal("0"), soc - MINIMUM_ARRIVAL_RESERVE_PERCENT) / Decimal("100")
        raw_consumption = vehicle.get("energy_consumption_kwh_per_100_km")
        consumption = (
            Decimal(str(raw_consumption)) if raw_consumption is not None else FALLBACK_CONSUMPTION_KWH_PER_100_KM
        )
        estimated_range_km = usable_kwh / consumption * Decimal("100")
        reachable = estimated_range_km >= distance
        duration = station.get("route_duration_minutes")
        reachability = (
            "Theo ước tính bảo thủ, xe có đủ pin để tới trạm"
            if reachable
            else "Theo ước tính bảo thủ, mức pin hiện tại không đủ an toàn để tới trạm"
        )
        consumption_source = (
            "thông số tiêu thụ của mẫu xe"
            if raw_consumption is not None
            else "mức dự phòng 20 kWh/100 km do mẫu xe chưa có thông số tiêu thụ"
        )
        warning = (
            f"Ước tính dùng {consumption_source} ({display_number(consumption)} kWh/100 km) "
            "và giữ lại 5% pin; kết quả thực tế còn phụ thuộc điều kiện vận hành."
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
                        + f". {reachability}. {warning}"
                    )
                )
            ],
            "tool_result": stations_result,
            "map_station_ids": [station_id],
            "map_station_focus_id": station_id,
            "map_presentation": "station",
            "selected_station_id": UUID(station_id),
            "missing_fields": [],
            "next_action": "end",
        }
    except Exception as exc:
        return _unexpected_error(exc)


__all__ = ["station_assistance_node"]
