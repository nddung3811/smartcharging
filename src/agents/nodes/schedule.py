"""Schedule agent nodes."""

import json
import uuid
from collections.abc import Mapping
from decimal import Decimal
from typing import Any, Optional

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from src.agents.dialogue import dialogue_frame
from src.agents.formatting import (
    display_money as _display_money,
)
from src.agents.formatting import (
    display_number as _display_number,
)
from src.agents.formatting import (
    display_schedule_time as _display_schedule_time,
)
from src.agents.formatting import (
    public_equipment_label as _public_equipment_label,
)
from src.agents.formatting import (
    vehicle_label as _vehicle_label,
)
from src.agents.nodes._shared import (
    _canonical_requests_by_vehicle,
    _content,
    _latest_user_content,
    _llm,
    _localize_schedule_timestamps,
    _runtime,
    _structured,
    _tool_error,
    _unexpected_error,
)
from src.agents.policy import planned_arguments
from src.agents.prompts import (
    SCHEDULE_EXPLANATION_SYSTEM_PROMPT,
    SCHEDULE_QUERY_EXTRACTION_SYSTEM_PROMPT,
)
from src.agents.schemas import ScheduleQueryExtraction
from src.agents.state import AgentState
from src.agents.tools import (
    get_charging_schedule,
    list_updatable_charging_requests,
    recommend_verified_charging_request,
)
from src.core.timezone import APP_TIMEZONE_NAME

MAX_SCHEDULES_IN_CHAT = 10


async def optimize_charging_request_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Ask Smart Charging Service to optimize the current charging request."""

    try:
        user_id, db = _runtime(state, config)
        request_id = state.get("charging_request_id")
        if request_id is None:
            requests_result = await list_updatable_charging_requests.ainvoke({"user_id": user_id, "db": db})
            error = _tool_error(requests_result, "Không thể lấy yêu cầu sạc để tối ưu")
            if error:
                return error
            candidates = _canonical_requests_by_vehicle(list(requests_result.get("data", [])))
            contextual_vehicle = state.get("vehicle_id")
            if contextual_vehicle is not None:
                candidates = [item for item in candidates if str(item.get("vehicle_id")) == str(contextual_vehicle)]
            if len(candidates) > 1:
                matching: list[Mapping[str, Any]] = []
                latest = _latest_user_content(state).strip()
                if latest.isdigit() and 1 <= int(latest) <= len(candidates):
                    matching = [candidates[int(latest) - 1]]
                if len(matching) == 1:
                    candidates = matching
            if len(candidates) != 1:
                options = "\n".join(
                    f"{index}. {_vehicle_label(item)} – " f"{item.get('license_plate') or 'chưa có biển số'}"
                    for index, item in enumerate(candidates, start=1)
                )
                return {
                    "error_code": ("resource_not_found" if not candidates else "selection_required"),
                    "error_message": (
                        "Bạn chưa có yêu cầu sạc nào có thể tối ưu."
                        if not candidates
                        else "Hãy cho biết biển số hoặc mẫu xe cần tối ưu:\n" + options
                    ),
                    "retryable": False,
                    "missing_fields": ["charging_request_id"] if candidates else [],
                    "dialogue_frame": (
                        dialogue_frame(
                            "optimize_charging_request",
                            awaiting="vehicle_selection_for_optimize",
                            expected_fields=["charging_request_id"],
                        )
                        if candidates
                        else None
                    ),
                    "next_action": "handle_error",
                }
            request_id = uuid.UUID(str(candidates[0]["id"]))
        station_constraint = (state.get("extracted_data") or {}).get("station_constraint")
        required_station_id = (
            station_constraint.get("station_id")
            if station_constraint and station_constraint.get("strength") == "required"
            else None
        )
        result = await recommend_verified_charging_request.ainvoke(
            {
                "charging_request_id": request_id,
                "required_station_id": required_station_id,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể tối ưu yêu cầu sạc")
        if error:
            return error
        offers = result.get("data", {}).get("offers", [])
        if station_constraint and station_constraint.get("strength") == "required":
            required_id = str(station_constraint["station_id"])
            offers = [item for item in offers if str(item.get("station_id")) == required_id]
            if not offers:
                return {
                    "error_code": "required_station_infeasible",
                    "error_message": (
                        "Không có phương án sạc khả thi tại đúng trạm bạn đã chọn. "
                        "Mình sẽ không tự ý chuyển sang trạm khác."
                    ),
                    "retryable": False,
                    "next_action": "handle_error",
                }
            result = {
                **result,
                "data": {**result.get("data", {}), "offers": offers},
            }
        return {
            "charging_request_id": request_id,
            "optimization_result": result,
            "tool_result": result,
            "map_station_ids": [str(item["station_id"]) for item in offers if item.get("station_id")],
            "map_station_focus_id": None,
            "map_presentation": "recommendations" if offers else None,
            "verified_offers": [
                {
                    "id": item.get("id"),
                    "station_id": item.get("station_id"),
                    "station_name": item.get("station_name"),
                    "charger_code": item.get("charger_code"),
                    "connector_number": item.get("connector_number"),
                    "route_distance_km": item.get("route_distance_km"),
                    "travel_minutes": item.get("travel_minutes"),
                    "charging_start_at": item.get("charging_start_at"),
                    "completion_at": item.get("completion_at"),
                    "connector_max_power_kw": item.get("connector_max_power_kw"),
                    "operator_energy_cost": item.get("operator_energy_cost"),
                    "user_energy_fee": item.get("user_energy_fee"),
                    "economic_rank": item.get("economic_rank"),
                    "canonical_rank": item.get("canonical_rank"),
                    "currency": item.get("currency"),
                    "optimization_status": item.get("optimization_status"),
                    "verification_status": item.get("verification_status"),
                    "highest_proven_stage": item.get("highest_proven_stage"),
                    "evidence_refs": item.get("evidence_refs") or [],
                    "diagnostic_reasons": item.get("diagnostic_reasons") or [],
                    "routing_source": item.get("routing_source"),
                    "requested_target_soc": item.get("requested_target_soc"),
                    "expected_final_soc": item.get("expected_final_soc"),
                    "verified_energy_kwh": item.get("verified_energy_kwh"),
                    "is_partial_fulfillment": item.get("is_partial_fulfillment", False),
                    "source_version": item.get("source_version"),
                    "expires_at": item.get("expires_at"),
                }
                for item in offers
            ],
            "next_action": "explain_schedule",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def select_verified_offer_node(
    state: AgentState,
    config: Optional[RunnableConfig] = None,
) -> dict[str, Any]:
    """Focus one existing verified offer without accepting or recomputing it."""

    del config
    planned = planned_arguments(state, "select_verified_offer") or {}
    ordinal = planned.get("offer_ordinal")
    offers = list(state.get("verified_offers") or [])
    if ordinal is None:
        return {
            "messages": [AIMessage(content="Bạn muốn chọn phương án số mấy?")],
            "missing_fields": ["offer_ordinal"],
            "next_action": "wait_for_user",
        }
    index = int(ordinal) - 1
    if index < 0 or index >= len(offers):
        return {
            "messages": [
                AIMessage(
                    content=(f"Danh sách hiện có {len(offers)} phương án. " "Bạn hãy chọn một số trong danh sách này.")
                )
            ],
            "missing_fields": ["offer_ordinal"],
            "next_action": "wait_for_user",
        }
    offer = offers[index]
    station_id = str(offer.get("station_id") or "")
    if not station_id:
        return {
            "error_code": "verified_offer_station_missing",
            "error_message": "Phương án đã chọn không còn thông tin trạm hợp lệ.",
            "retryable": False,
            "next_action": "handle_error",
        }
    station_name = offer.get("station_name") or "trạm sạc"
    return {
        "messages": [
            AIMessage(
                content=(
                    f"Mình đã mở phương án số {ordinal}: **{station_name}**. "
                    "Bạn có thể xem đường đi và chọn phương án này trên bản đồ; "
                    "lịch sạc chỉ được tạo sau khi bạn xác nhận."
                )
            )
        ],
        "tool_result": {"ok": True, "data": {"selected_offer": offer}},
        "map_station_ids": [station_id],
        "map_station_focus_id": station_id,
        "map_presentation": "directions",
        "verified_offers": [offer],
        "missing_fields": [],
        "next_action": "end",
    }


async def get_charging_schedule_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Load a specific schedule or the latest schedule for the current request."""

    try:
        user_id, db = _runtime(state, config)
        planned = planned_arguments(state, "view_charging_schedule")
        query = (
            ScheduleQueryExtraction.model_validate(planned)
            if planned is not None
            else await _structured(
                state,
                config,
                SCHEDULE_QUERY_EXTRACTION_SYSTEM_PROMPT,
                ScheduleQueryExtraction,
            )
        )
        include_history = query.scope == "history"
        result = await get_charging_schedule.ainvoke(
            {
                "charging_request_id": None if include_history else query.charging_request_id,
                "charging_schedule_id": None if include_history else query.charging_schedule_id,
                "include_history": include_history,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể lấy lịch sạc")
        if error:
            return error
        update: dict[str, Any] = {
            "tool_result": result,
            "schedule_result": {**result, "query_scope": query.scope},
            "next_action": "explain_schedule",
        }
        result_data = result.get("data")
        if include_history or isinstance(result_data, list):
            return update
        request_id = uuid.UUID(str(result_data["request_id"]))
        update.update(
            {
                "charging_request_id": request_id,
                "charging_schedule_id": uuid.UUID(str(result_data["id"])),
            }
        )
        return update
    except Exception as exc:
        return _unexpected_error(exc)


async def explain_schedule_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Turn trusted schedule data into a concise natural-language explanation."""

    try:
        if state.get("active_capability") == "view_charging_schedule":
            backend_result = state.get("schedule_result")
        elif state.get("active_capability") == "optimize_charging_request":
            backend_result = state.get("optimization_result")
        else:
            # Direct node tests and legacy checkpoints may not carry the new
            # active_capability discriminator.
            backend_result = (
                state.get("optimization_result") or state.get("schedule_result") or state.get("tool_result")
            )
        if not backend_result:
            raise ValueError("Charging schedule data is required")
        localized_result = _localize_schedule_timestamps(backend_result)
        user_request = _latest_user_content(state)
        result_data = localized_result.get("data", {})
        if isinstance(result_data, Mapping) and result_data.get("decision_engine") == "verified_m3_m4":
            offers = result_data.get("offers", [])
            request_summary = result_data.get("request_summary") or {}
            descriptions = []
            for offer in offers:
                lines = [
                    f"{offer.get('station_name') or 'Trạm sạc'}",
                    f"Khoảng cách: {_display_number(offer.get('route_distance_km'))} km, "
                    f"khoảng {_display_number(offer.get('travel_minutes'), max_decimal_places=1)} phút",
                    (
                        f"Thời gian sạc: {_display_schedule_time(offer.get('charging_start_at'))} – "
                        f"{_display_schedule_time(offer.get('completion_at'))}"
                    ),
                ]
                if offer.get("connector_max_power_kw") is not None:
                    lines.append(f"Công suất trụ: {_display_number(offer.get('connector_max_power_kw'))} kW")
                if offer.get("user_energy_fee") is not None:
                    lines.append(f"Chi phí dự kiến: {Decimal(str(offer['user_energy_fee'])):,.0f} đồng")
                descriptions.append(lines)
            request_context = ""
            if request_summary:
                request_context = (
                    "Mình dùng yêu cầu sạc còn hiệu lực đã lưu trong tài khoản: "
                    f"pin {_display_number(request_summary.get('current_soc'))}%, "
                    f"mục tiêu {_display_number(request_summary.get('target_soc'))}%, "
                    f"cần xe trước {_display_schedule_time(request_summary.get('departure_time'))}.\n\n"
                )
            message = (
                request_context
                + "Các trạm sạc phù hợp:\n\n"
                + "\n\n".join(
                    f"{index}. {lines[0]}\n" + "\n".join(f"   - {line}" for line in lines[1:])
                    for index, lines in enumerate(descriptions, start=1)
                )
            )
            partial = next(
                (offer for offer in offers if offer.get("is_partial_fulfillment")),
                None,
            )
            if partial is not None:
                message = (
                    f"Không thể đạt {partial.get('requested_target_soc')}% trước thời điểm lấy xe. "
                    f"Mình đã tìm phương án sạc một phần cao nhất được solver xác minh, "
                    f"dự kiến đạt khoảng {_display_number(partial.get('expected_final_soc'))}%.\n\n" + message
                )
            message += (
                "\n\nCác phương án trên đã được kiểm tra theo tuyến đường và trạng thái trạm hiện tại. "
                "Đây chỉ là đề xuất chưa đặt chỗ và hệ thống chưa tạo lịch sạc. "
                "Chọn “Xem trên bản đồ” để xem chi tiết; lịch chỉ được tạo sau khi bạn chọn một phương án."
            )
            return {
                "messages": [AIMessage(content=message)],
                "next_action": "end",
            }
        if isinstance(result_data, list):
            if not result_data:
                history_requested = localized_result.get("query_scope") == "history"
                return {
                    "messages": [
                        AIMessage(
                            content=(
                                "Bạn chưa có lịch sử sạc."
                                if history_requested
                                else "Bạn hiện không có lịch sạc nào đang hoạt động hoặc sắp tới."
                            )
                        )
                    ],
                    "next_action": "end",
                }
            history_requested = localized_result.get("query_scope") == "history"
            lines = [
                "Các lịch sạc gần nhất của bạn:"
                if history_requested
                else "Các lịch sạc đang hoạt động hoặc sắp tới của bạn:"
            ]
            status_labels = {
                "proposed": "đang chờ bạn chọn trạm",
                "confirmed": "đã xác nhận và đang chờ đến giờ sạc",
                "active": "đang sạc",
                "completed": "đã hoàn tất",
                "superseded": "đã được thay bằng lịch mới",
                "cancelled": "đã hủy",
            }
            displayed_schedules = result_data[:MAX_SCHEDULES_IN_CHAT]
            for index, schedule in enumerate(displayed_schedules, start=1):
                active_session = schedule.get("active_session")
                if isinstance(active_session, Mapping):
                    session_status = {
                        "starting": "Đã đặt trước, chưa bắt đầu sạc",
                        "charging": "Đang sạc",
                        "paused": "Đang tạm dừng",
                        "charge_finished": "Đã đầy pin, đang chờ rút sạc",
                        "stopped": "Đã dừng, đang chờ rút sạc",
                        "failed": "Phiên sạc gặp lỗi, xe vẫn đang cắm",
                    }.get(str(active_session.get("status", "")), "Đang giữ cổng")
                    station = active_session.get("station_name") or "trạm chưa xác định"
                    charger = _public_equipment_label(
                        active_session.get("charger_name") or active_session.get("charger_code"),
                        "trụ chưa xác định",
                    )
                    connector = active_session.get("connector_number")
                    connector_text = f", cổng {connector}" if connector is not None else ""
                    started = _display_schedule_time(
                        active_session.get("started_at") or active_session.get("plugged_at")
                    )
                    completion = _display_schedule_time(active_session.get("estimated_completion_at"))
                    current_soc = active_session.get("current_soc")
                    power = active_session.get("current_power_kw")
                    total = _display_money(active_session.get("estimated_current_total"))
                    energy_fee = _display_money(active_session.get("energy_fee"))
                    idle_fee = _display_money(active_session.get("idle_fee"))
                    rate = _display_money(active_session.get("energy_rate_vnd_per_kwh"))
                    lines.append(
                        f"{index}. {session_status} tại {station}, trụ {charger}{connector_text}; "
                        f"bắt đầu {started}, pin hiện tại {_display_number(current_soc)}%, "
                        f"công suất {_display_number(power)} kW, "
                        f"dự kiến đầy lúc {completion}. Tổng tạm tính {total} VNĐ "
                        f"(tiền điện {energy_fee} VNĐ, phí dịch vụ {idle_fee} VNĐ; đơn giá {rate} VNĐ/kWh)."
                    )
                    continue
                start = _display_schedule_time(schedule.get("planned_start_time"))
                end = _display_schedule_time(schedule.get("planned_end_time"))
                raw_status = str(schedule.get("status", ""))
                status = status_labels.get(raw_status, "trạng thái chưa xác định")
                target = schedule.get("expected_final_soc")
                cost = schedule.get("expected_cost")
                details = (
                    f"{start}–{end}, mục tiêu {_display_number(target)}%, " f"tổng dự kiến {_display_money(cost)} VNĐ"
                )
                lines.append(f"{index}. {status}: {details}.")
            omitted = len(result_data) - len(displayed_schedules)
            if omitted:
                lines.append(f"Còn {omitted} lịch khác chưa hiển thị trong tin nhắn này.")
            return {
                "messages": [AIMessage(content="\n".join(lines))],
                "next_action": "end",
            }
        active_session = result_data.get("active_session") if isinstance(result_data, Mapping) else None
        if isinstance(active_session, Mapping):
            status = str(active_session.get("status", ""))
            power = active_session.get("current_power_kw")
            status_text = {
                "starting": "đang khởi động",
                "charging": "đang sạc",
                "paused": "đang tạm dừng",
                "charge_finished": "đã đầy pin và đang chờ rút sạc",
                "stopped": "đã dừng và đang chờ rút sạc",
                "failed": "gặp lỗi nhưng xe vẫn đang cắm",
            }.get(status, status)
            current_soc = active_session.get("current_soc")
            total = active_session.get("estimated_current_total")
            station = active_session.get("station_name")
            charger = _public_equipment_label(
                active_session.get("charger_name") or active_session.get("charger_code"),
                "",
            )
            connector = active_session.get("connector_number")
            started = _display_schedule_time(active_session.get("started_at") or active_session.get("plugged_at"))
            completion = _display_schedule_time(active_session.get("estimated_completion_at"))
            details = []
            if current_soc is not None:
                details.append(f"SoC {_display_number(current_soc)}%")
            if power is not None:
                details.append(f"công suất {_display_number(power)} kW")
            if total is not None:
                details.append(f"tổng tạm tính {_display_money(total)} VNĐ")
                if "energy_fee" in active_session or "idle_fee" in active_session:
                    details.append(
                        f"tiền điện {_display_money(active_session.get('energy_fee'))} VNĐ, "
                        f"phí dịch vụ {_display_money(active_session.get('idle_fee'))} VNĐ"
                    )
            answer = f"Xe hiện {status_text}"
            has_live_context = False
            if station:
                answer += f" tại {station}"
                has_live_context = True
            if charger:
                answer += f", trụ {charger}"
                has_live_context = True
            if connector is not None:
                answer += f", cổng {connector}"
                has_live_context = True
            if active_session.get("started_at") or active_session.get("plugged_at"):
                answer += f"; bắt đầu {started}"
                has_live_context = True
            if active_session.get("estimated_completion_at"):
                answer += f", dự kiến đầy lúc {completion}"
                has_live_context = True
            if details:
                answer += ("; " if has_live_context else " với ") + ", ".join(details)
            return {
                "messages": [AIMessage(content=answer + ".")],
                "next_action": "end",
            }
        explanation_input = {
            "user_request": user_request,
            "backend_result": localized_result,
            "requested_target_soc": state.get("extracted_data", {}).get("target_soc"),
        }
        response = await _llm(config).ainvoke(
            [
                SystemMessage(
                    content=(
                        f"{SCHEDULE_EXPLANATION_SYSTEM_PROMPT}\n\n"
                        f"Các timestamp đầu vào đã được đổi sang {APP_TIMEZONE_NAME}. "
                        "Hiển thị trực tiếp ngày giờ địa phương, không nhắc tên múi giờ. "
                        "Mặc định trả lời tự nhiên trong tối đa 3 câu, không dùng tiêu đề, "
                        "không liệt kê từng slot. Chỉ trình bày chi tiết khi user_request "
                        "yêu cầu rõ là muốn xem chi tiết. "
                        "Nếu backend_result.data.active_session tồn tại thì phiên đang "
                        "thực sự hoạt động: dùng status, current_soc, current_power_kw và "
                        "estimated_current_total của session; chỉ nói tổng tiền, không "
                        "liệt kê giá theo từng giờ; "
                        "không suy trạng thái thực tế từ giờ kế hoạch. "
                        "So sánh expected_final_soc với requested_target_soc. Nếu bằng "
                        "hoặc cao hơn mục tiêu thì phải nói mục tiêu được đáp ứng; không "
                        "được tuyên bố chỉ sạc một phần. "
                        "Không tự tính hoặc suy diễn "
                        "thời lượng, số slot hay dữ liệu tổng hợp nếu backend không cung cấp. "
                        "Không dùng các thuật ngữ triển khai solver, verifier, snapshot, M3/M4, "
                        "read-only, non-binding, mapbox_driving hoặc ràng buộc cứng. "
                        "Dùng cách nói phổ thông như đã kiểm tra, dữ liệu hiện tại, phương án đề xuất."
                    )
                ),
                HumanMessage(content=json.dumps(explanation_input, ensure_ascii=False, default=str)),
            ]
        )
        answer = _content(response)
        reason = result_data.get("optimization_reason", {}) if isinstance(result_data, Mapping) else {}
        recommendations = reason.get("station_recommendations", [])
        if (
            state.get("selected_station_id") is not None
            and len(recommendations) == 1
            and not reason.get("preferred_station_fallback_used")
        ):
            station_name = str(recommendations[0].get("station_name") or "").strip()
            if station_name and station_name.casefold() not in answer.casefold():
                answer = f"Trạm được chọn là {station_name}. {answer}"
        if recommendations:
            station_lines = []
            for index, item in enumerate(recommendations, start=1):
                charger_name = _public_equipment_label(
                    item.get("charger_name") or item.get("charger_code") or "trụ sạc"
                )
                charger_power = item.get("connector_max_power_kw") or item.get("max_planned_power_kw")
                effective_power = item.get("max_planned_power_kw")
                power_text = f"{_display_number(charger_power)} kW"
                if (
                    effective_power is not None
                    and charger_power is not None
                    and Decimal(str(effective_power)) != Decimal(str(charger_power))
                ):
                    power_text += f", công suất dự kiến {_display_number(effective_power)} kW"
                station_lines.append(
                    f"{index}. {item.get('station_name') or 'Trạm sạc'} — " f"trụ {charger_name} ({power_text})"
                )
            answer += "\nCác trạm/trụ đề xuất:\n" + "\n".join(station_lines)

        requested_target = reason.get("requested_target_soc") or state.get("extracted_data", {}).get("target_soc")
        expected_final = result_data.get("expected_final_soc") if isinstance(result_data, Mapping) else None
        if reason.get("is_partial_fulfillment") and expected_final is not None:
            answer += (
                f"\nDo thời gian còn lại không đủ để đạt {_display_number(requested_target)}%, "
                "đây là phương án công suất cao nhất khả dụng và dự kiến đạt "
                f"tối đa {_display_number(expected_final)}%."
            )
        if reason.get("deadline_urgent"):
            route_duration = result_data.get("route_duration_minutes") if isinstance(result_data, Mapping) else None
            if route_duration is not None:
                answer += (
                    "\nDeadline rất gấp; hãy xác nhận lịch và di chuyển tới trạm "
                    f"ngay (dự kiến khoảng {_display_number(route_duration, max_decimal_places=1)} phút), "
                    "sau đó cắm sạc."
                )
            else:
                answer += "\nDeadline rất gấp; hãy xác nhận lịch và cắm sạc ngay để " "đạt mức pin cao nhất có thể."
        if reason.get("radius_fallback_used"):
            answer += (
                "\nKhông có trụ tương thích đang trống trong bán kính ưu tiên, "
                "nên hệ thống đã mở rộng tìm kiếm đến phương án khả dụng tốt nhất."
            )
        if reason.get("preferred_station_fallback_used"):
            answer += (
                "\nTrạm bạn chọn hiện không có trụ phù hợp khả dụng cho yêu cầu "
                "này, nên hệ thống mới hiển thị các phương án thay thế."
            )
        return {
            "messages": [AIMessage(content=answer)],
            "next_action": "end",
        }
    except Exception as exc:
        return _unexpected_error(exc)


__all__ = ["explain_schedule_node", "get_charging_schedule_node", "optimize_charging_request_node"]
