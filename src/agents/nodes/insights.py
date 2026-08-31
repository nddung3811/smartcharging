"""Deterministic response nodes for read-only charging insights."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from src.agents.dialogue import dialogue_frame
from src.agents.formatting import display_money, display_number, display_schedule_time, vehicle_label
from src.agents.nodes._shared import _runtime, _tool_error, _unexpected_error
from src.agents.policy import planned_arguments
from src.agents.tools import (
    get_active_charging_session,
    get_realtime_station_information,
    list_updatable_charging_requests,
    list_user_vehicles,
)
from src.agents.tools.insights import (
    compare_verified_strategies,
    estimate_charging_quote,
    explain_verified_offer,
    summarize_charging_spend,
)
from src.agents.vehicle_range import estimate_vehicle_range


_STRATEGY_REASONS = {
    "CANONICAL": "cân bằng tốt nhất",
    "SHORTEST_TRAVEL": "đi gần nhất",
    "EARLIEST_COMPLETION": "hoàn thành sớm nhất",
    "LOWEST_USER_COST": "chi phí thấp nhất",
}


def _join_vietnamese(items: list[str]) -> str:
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + " và " + items[-1]


def _strategy_comparison_message(strategies: list[dict]) -> str:
    """Group identical winners instead of repeating one station four times."""

    grouped: dict[str, dict] = {}
    for item in strategies:
        key = str(item.get("offer_id") or item.get("station_id") or item.get("station_name"))
        group = grouped.setdefault(key, {"item": item, "reasons": []})
        group["reasons"].append(_STRATEGY_REASONS[item["strategy"]])

    lines = []
    for group in grouped.values():
        item = group["item"]
        cost = (
            f", chi phí dự kiến {display_money(item['user_energy_fee'])} VNĐ"
            if item.get("user_energy_fee") is not None
            else ""
        )
        lines.append(
            f"- {item['station_name']}: {_join_vietnamese(group['reasons'])}; "
            f"đi khoảng {display_number(item['travel_minutes'])} phút, dự kiến hoàn thành lúc "
            f"{display_schedule_time(item['completion_at'])}{cost}."
        )

    if len(grouped) == 1:
        return "Trạm này được đề xuất vì đồng thời đáp ứng tốt nhất cả bốn cách lựa chọn:\n" + "\n".join(lines)
    return "Mỗi trạm nổi bật ở các tiêu chí khác nhau:\n" + "\n".join(lines)


async def _vehicle(state, config, capability: str):
    user_id, db = _runtime(state, config)
    result = await list_user_vehicles.ainvoke({"active_only": True, "user_id": user_id, "db": db})
    error = _tool_error(result, "Không thể lấy thông tin xe")
    if error:
        return None, error, user_id, db
    vehicles = list(result.get("data", []))
    args = planned_arguments(state, capability) or {}
    selected = state.get("selected_vehicle_id")
    ordinal = args.get("vehicle_ordinal")
    if selected is not None:
        matches = [item for item in vehicles if str(item.get("id")) == str(selected)]
    elif ordinal is not None and 1 <= int(ordinal) <= len(vehicles):
        matches = [vehicles[int(ordinal) - 1]]
    elif len(vehicles) == 1:
        matches = vehicles
    else:
        matches = []
    if len(matches) != 1:
        options = "\n".join(
            f"{index}. {vehicle_label(item)} – {item.get('license_plate') or 'chưa có biển số'}"
            for index, item in enumerate(vehicles, 1)
        )
        message = (
            "Bạn muốn kiểm tra xe nào?\n" + options if vehicles else "Bạn chưa có xe đang hoạt động trong tài khoản."
        )
        return (
            None,
            {
                "messages": [AIMessage(content=message)],
                "missing_fields": ["vehicle_ordinal"] if vehicles else [],
                "dialogue_frame": dialogue_frame(
                    capability, awaiting="vehicle_selection", expected_fields=["vehicle_ordinal"]
                ),
                "next_action": "wait_for_user" if vehicles else "end",
            },
            user_id,
            db,
        )
    return matches[0], None, user_id, db


async def estimate_charging_cost_node(state, config: Optional[RunnableConfig] = None):
    try:
        vehicle, response, user_id, db = await _vehicle(state, config, "estimate_charging_cost")
        if response:
            return response
        args = planned_arguments(state, "estimate_charging_cost") or {}
        current = args.get("current_soc")
        target = args.get("target_soc")
        missing = [name for name, value in (("current_soc", current), ("target_soc", target)) if value is None]
        if missing:
            question = "Xe hiện còn bao nhiêu phần trăm pin và bạn muốn sạc lên bao nhiêu phần trăm?"
            return {
                "messages": [AIMessage(content=question)],
                "missing_fields": missing,
                "dialogue_frame": dialogue_frame(
                    "estimate_charging_cost", awaiting="charging_fields", expected_fields=missing
                ),
                "next_action": "wait_for_user",
            }
        if int(target) <= int(current):
            return {
                "messages": [AIMessage(content="Mức pin mục tiêu phải lớn hơn mức pin hiện tại.")],
                "missing_fields": ["target_soc"],
                "next_action": "wait_for_user",
            }
        station_id = args.get("station_id") or state.get("selected_station_id")
        if station_id is None and args.get("station_query"):
            station_result = await get_realtime_station_information.ainvoke(
                {"station_query": args["station_query"], "user_id": user_id, "db": db}
            )
            station_error = _tool_error(station_result, "Không thể xác định trạm cần báo giá")
            if station_error:
                return station_error
            station = station_result.get("data", {}).get("station")
            if station is None:
                return {
                    "messages": [
                        AIMessage(
                            content="Mình chưa xác định được chính xác trạm bạn nêu. Hãy cho biết tên hoặc mã trạm đầy đủ hơn."
                        )
                    ],
                    "missing_fields": ["station_query"],
                    "next_action": "wait_for_user",
                }
            station_id = station["id"]
        result = await estimate_charging_quote.ainvoke(
            {
                "vehicle_id": vehicle["id"],
                "current_soc": current,
                "target_soc": target,
                "station_id": station_id,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể ước tính chi phí sạc")
        if error:
            return error
        data = result["data"]
        message = (
            f"Ước tính sạc từ {current}% lên {target}% cần khoảng {display_number(data['grid_energy_kwh'])} kWh, "
            f"chi phí khoảng {display_money(data['estimated_cost'])} VNĐ và tối thiểu khoảng {display_number(data['estimated_ideal_minutes'], max_decimal_places=1)} phút ở công suất {display_number(data['assumed_power_kw'])} kW. "
            "Đây chỉ là ước tính theo biểu giá hiện tại và chưa tạo yêu cầu sạc. "
            "Công suất thực tế, thời gian chờ và phí lưu cổng có thể làm kết quả thay đổi."
        )
        return {
            "messages": [AIMessage(content=message)],
            "tool_result": result,
            "vehicle_id": UUID(str(vehicle["id"])),
            "next_action": "end",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def get_vehicle_range_estimate_node(state, config: Optional[RunnableConfig] = None):
    try:
        vehicle, response, _, _ = await _vehicle(state, config, "get_vehicle_range_estimate")
        if response:
            return response
        args = planned_arguments(state, "get_vehicle_range_estimate") or {}
        soc = args.get("current_soc")
        if soc is None:
            soc = vehicle.get("current_soc")
        if soc is None:
            return {
                "messages": [AIMessage(content="Xe hiện còn bao nhiêu phần trăm pin?")],
                "missing_fields": ["current_soc"],
                "next_action": "wait_for_user",
            }
        estimate = estimate_vehicle_range(vehicle, soc)
        source = (
            "dữ liệu quãng đường tối đa của mẫu xe"
            if estimate["source"] == "vinfast_max_range_catalog"
            else "dung lượng pin và mức tiêu thụ của xe"
        )
        message = (
            f"Ở mức pin {soc}%, xe ước tính còn đi an toàn khoảng {display_number(estimate['estimated_range_km'], max_decimal_places=1)} km sau khi giữ lại 5% pin dự phòng. "
            f"Theo {source}, 100% tương ứng khoảng {display_number(estimate['max_range_km'])} km, tức khoảng {display_number(estimate['km_per_percent'])} km cho mỗi 1% pin. Kết quả thực tế còn phụ thuộc tốc độ, tải trọng, điều hòa, thời tiết và địa hình."
        )
        return {
            "messages": [AIMessage(content=message)],
            "tool_result": {"ok": True, "data": {key: str(value) for key, value in estimate.items()}},
            "vehicle_id": UUID(str(vehicle["id"])),
            "next_action": "end",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def explain_verified_offer_node(state, config: Optional[RunnableConfig] = None):
    try:
        args = planned_arguments(state, "explain_verified_offer") or {}
        offers = list(state.get("verified_offers") or [])
        offer_id = args.get("offer_id")
        ordinal = args.get("offer_ordinal")
        if offer_id is None and not offers:
            return {
                "messages": [
                    AIMessage(
                        content=(
                            "Cuộc hội thoại này chưa có phương án sạc đã xác minh để giải thích. "
                            "Hãy tạo hoặc tối ưu một yêu cầu sạc trước."
                        )
                    )
                ],
                "next_action": "end",
            }
        if offer_id is None and ordinal and 1 <= int(ordinal) <= len(offers):
            offer_id = offers[int(ordinal) - 1].get("id")
        if offer_id is None and len(offers) == 1:
            offer_id = offers[0].get("id")
        if offer_id is None:
            return {
                "messages": [AIMessage(content="Bạn muốn mình giải thích phương án số mấy?")],
                "missing_fields": ["offer_ordinal"],
                "next_action": "wait_for_user",
            }
        user_id, db = _runtime(state, config)
        result = await explain_verified_offer.ainvoke({"offer_id": offer_id, "user_id": user_id, "db": db})
        error = _tool_error(result, "Không thể giải thích phương án")
        if error:
            return error
        data = result["data"]
        selected = next((item for item in offers if str(item.get("id")) == str(offer_id)), {})
        station_name = selected.get("station_name") or "Trạm này"
        factors = {item.get("code"): item.get("value") for item in data.get("factors", [])}
        details = []
        if factors.get("TRAVEL_TIME"):
            details.append(f"mất khoảng {factors['TRAVEL_TIME']} để tới trạm")
        if factors.get("COMPLETION_TIME"):
            details.append(f"dự kiến hoàn thành lúc {display_schedule_time(factors['COMPLETION_TIME'])}")
        if factors.get("USER_COST") and factors["USER_COST"] != "UNAVAILABLE":
            details.append(f"chi phí dự kiến {display_money(str(factors['USER_COST']).split()[0])} VNĐ")
        message = (
            f"{station_name} được đề xuất vì đáp ứng nhu cầu sạc của bạn với dữ liệu hiện tại"
            + (": " + ", ".join(details) + "." if details else ".")
            + "\n\nCác phương án còn lại có thể xếp sau vì đường đi xa hơn, hoàn thành muộn hơn "
            "hoặc chi phí cao hơn. Đây mới là phương án đề xuất; hệ thống chưa đặt lịch cho tới khi bạn xác nhận."
        )
        return {"messages": [AIMessage(content=message)], "tool_result": result, "next_action": "end"}
    except Exception as exc:
        return _unexpected_error(exc)


async def compare_charging_strategies_node(state, config: Optional[RunnableConfig] = None):
    try:
        args = planned_arguments(state, "compare_charging_strategies") or {}
        request_id = args.get("charging_request_id") or state.get("charging_request_id")
        user_id, db = _runtime(state, config)
        if request_id is None:
            requests = await list_updatable_charging_requests.ainvoke({"user_id": user_id, "db": db})
            error = _tool_error(requests, "Không thể lấy yêu cầu sạc để so sánh")
            if error:
                return error
            candidates = list(requests.get("data", []))
            if len(candidates) == 1:
                request_id = candidates[0]["id"]
            elif not candidates:
                return {
                    "messages": [AIMessage(content="Bạn chưa có yêu cầu sạc nào với các phương án để so sánh.")],
                    "next_action": "end",
                }
            else:
                return {
                    "messages": [
                        AIMessage(content="Bạn có nhiều yêu cầu sạc. Hãy cho biết xe hoặc yêu cầu cần so sánh.")
                    ],
                    "missing_fields": ["charging_request_id"],
                    "next_action": "wait_for_user",
                }
        result = await compare_verified_strategies.ainvoke(
            {"charging_request_id": request_id, "user_id": user_id, "db": db}
        )
        error = _tool_error(result, "Không thể so sánh các chiến lược")
        if error:
            return error
        return {
            "messages": [AIMessage(content=_strategy_comparison_message(result["data"]["strategies"]))],
            "tool_result": result,
            "next_action": "end",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def get_live_session_status_node(state, config: Optional[RunnableConfig] = None):
    try:
        user_id, db = _runtime(state, config)
        args = planned_arguments(state, "get_live_session_status") or {}
        vehicle_id = state.get("selected_vehicle_id")
        if args.get("vehicle_ordinal") is not None:
            vehicle, response, _, _ = await _vehicle(state, config, "get_live_session_status")
            if response:
                return response
            vehicle_id = vehicle["id"]
        result = await get_active_charging_session.ainvoke({"vehicle_id": None, "user_id": user_id, "db": db})
        error = _tool_error(result, "Không thể lấy trạng thái phiên sạc")
        if error:
            return error
        sessions = result.get("data", [])
        if vehicle_id is not None:
            sessions = [item for item in sessions if str(item.get("vehicle_id")) == str(vehicle_id)]
        if not sessions:
            message = "Bạn hiện không có phiên sạc đang hoạt động."
        else:
            lines = [
                f"- {item.get('vehicle_model_name') or 'Xe'} {item.get('license_plate') or ''}: trạng thái {item['status']}, pin {display_number(item.get('current_soc'))}%, công suất {display_number(item.get('current_power_kw'))} kW, tổng tạm tính {display_money(item.get('estimated_current_total'))} VNĐ"
                + (
                    f", dự kiến đạt mục tiêu lúc {display_schedule_time(item['estimated_completion_at'])}."
                    if item.get("estimated_completion_at")
                    else "."
                )
                for item in sessions
            ]
            message = "Trạng thái sạc hiện tại:\n" + "\n".join(lines)
        return {"messages": [AIMessage(content=message)], "tool_result": result, "next_action": "end"}
    except Exception as exc:
        return _unexpected_error(exc)


async def get_charging_spend_summary_node(state, config: Optional[RunnableConfig] = None):
    try:
        args = planned_arguments(state, "get_charging_spend_summary") or {}
        user_id, db = _runtime(state, config)
        result = await summarize_charging_spend.ainvoke(
            {"date_from": args.get("date_from"), "date_to": args.get("date_to"), "user_id": user_id, "db": db}
        )
        error = _tool_error(result, "Không thể tổng hợp chi phí sạc")
        if error:
            return error
        data = result["data"]
        message = f"Trong khoảng thời gian đã chọn, bạn có {data['session_count']} phiên sạc hoàn tất, tổng {display_number(data['delivered_energy_kwh'])} kWh và chi phí {display_money(data['total_cost'])} VNĐ."
        return {"messages": [AIMessage(content=message)], "tool_result": result, "next_action": "end"}
    except Exception as exc:
        return _unexpected_error(exc)
