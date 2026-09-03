"""Charging Request agent nodes."""

import hashlib
import json
import uuid
from decimal import Decimal
from typing import Any, Optional

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from src.agents.dialogue import PUBLIC_CHARGING_FIELDS, clarification_update
from src.agents.formatting import display_number as _display_number
from src.agents.formatting import vehicle_label as _vehicle_label
from src.agents.nodes._shared import (
    _content,
    _latest_user_content,
    _llm,
    _manual_location_update,
    _runtime,
    _structured,
    _tool_error,
    _unexpected_error,
    extractor_context,
)
from src.agents.policy import planned_arguments
from src.agents.prompts import (
    CHARGING_REQUEST_EXTRACTION_SYSTEM_PROMPT,
    MISSING_INFORMATION_SYSTEM_PROMPT,
)
from src.agents.schemas import ChargingRequestExtraction
from src.agents.state import AgentState
from src.agents.tools import (
    create_charging_request,
    get_realtime_station_information,
    list_user_vehicles,
)
from src.agents.vietnamese_time import normalize_vietnamese_deadline
from src.core.timezone import APP_TIMEZONE_NAME, local_now

REQUIRED_CHARGING_FIELDS = ("vehicle_id", "current_soc", "target_soc")


def _create_request_idempotency_key(
    state: AgentState,
    user_id: object,
    data: dict[str, Any],
    current_location: dict[str, Any],
) -> str:
    """Fingerprint one logical create operation across adjacent chat turns."""

    material = {
        "user_id": str(user_id),
        # A short server-side bucket makes duplicate chat submissions in
        # adjacent turns share one operation key, while allowing a genuinely
        # new equivalent request later.
        "time_bucket": int(local_now().timestamp()) // 600,
        "vehicle_id": str(data.get("vehicle_id")),
        "current_soc": data.get("current_soc"),
        "target_soc": data.get("target_soc"),
        "departure_time": data.get("departure_time"),
        "charge_immediately": data.get("charge_immediately"),
        "preferred_station_id": str(data.get("preferred_station_id")),
        "origin_latitude": current_location.get("latitude"),
        "origin_longitude": current_location.get("longitude"),
        "max_search_radius_km": state.get("max_search_radius_km") or 10,
    }
    digest = hashlib.sha256(json.dumps(material, sort_keys=True, default=str).encode("utf-8")).hexdigest()
    return f"agent-create:{digest}"


async def extract_charging_request_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Extract only explicitly supplied charging-request fields from conversation."""

    try:
        location_update = await _manual_location_update(
            state,
            apply_clarification=False,
        )
        if location_update is not None and location_update.get("current_location") is None:
            return {
                **location_update,
                "next_action": "ask_missing_information",
            }
        current_time = local_now()
        extraction_prompt = (
            f"{CHARGING_REQUEST_EXTRACTION_SYSTEM_PROMPT}\n\n"
            f"Thời điểm hiện tại của hệ thống là {current_time.isoformat()} "
            f"({APP_TIMEZONE_NAME}). "
            "Hãy dùng chính mốc này để diễn giải hôm nay, tối nay, ngày mai và "
            "mọi thời gian tương đối. departure_time phải kèm offset +07:00."
        )
        planned = planned_arguments(state, "create_charging_request")
        if planned is not None:
            # The normal graph path consumes the single policy-validated
            # extraction for this turn; there is no second LLM interpretation.
            extraction = ChargingRequestExtraction.model_validate(planned)
        else:
            # Legacy/direct-node path: project only active workflow context.
            projection = extractor_context(
                state,
                allowed_fields={
                    "station_id",
                    "station_query",
                    "current_soc",
                    "target_soc",
                    "departure_time",
                    "charge_immediately",
                },
            )
            extraction_state: AgentState = {
                "messages": [HumanMessage(content=json.dumps(projection, ensure_ascii=False, default=str))]
            }
            extraction = await _structured(
                extraction_state,
                config,
                extraction_prompt,
                ChargingRequestExtraction,
            )
        extracted = dict(state.get("extracted_data", {}))
        newest_values = extraction.model_dump(
            exclude_none=True,
            exclude={"use_selected_station", "station_constraint_strength"},
        )
        if newest_values.get("departure_time") is None:
            normalized_deadline = normalize_vietnamese_deadline(
                _latest_user_content(state),
                now=current_time,
            )
            if normalized_deadline is not None:
                newest_values["departure_time"] = normalized_deadline
        if newest_values.get("departure_time") is not None:
            newest_values["charge_immediately"] = False
        extracted.update(newest_values)
        extracted.pop("preferred_station_id", None)
        extracted.pop("station_constraint", None)
        selected_station_id = None
        pending_candidates = state.get("pending_station_candidates", [])
        latest_station_answer = _latest_user_content(state).strip()
        if (
            pending_candidates
            and latest_station_answer.isdigit()
            and 1 <= int(latest_station_answer) <= len(pending_candidates)
        ):
            extraction.station_id = uuid.UUID(str(pending_candidates[int(latest_station_answer) - 1]["id"]))
            extraction.station_query = None
        if extraction.station_id is not None:
            selected_station_id = extraction.station_id
        elif extraction.station_query:
            user_id, db = _runtime(state, config)
            station_result = await get_realtime_station_information.ainvoke(
                {
                    "station_id": None,
                    "station_query": extraction.station_query,
                    "user_id": user_id,
                    "db": db,
                }
            )
            error = _tool_error(station_result, "Không thể xác định trạm sạc")
            if error:
                return error
            station = station_result.get("data", {}).get("station")
            candidates = station_result.get("data", {}).get("candidates") or []
            if station is None:
                options = "\n".join(
                    f"{index}. {item['name']} ({item['code']})" for index, item in enumerate(candidates, start=1)
                )
                message = "Hãy chỉ định chính xác trạm muốn sạc:\n" + options
                return {
                    "missing_fields": ["station_query"],
                    "validation_message": message,
                    "pending_station_candidates": candidates,
                    "next_action": "ask_missing_information",
                }
            selected_station_id = uuid.UUID(str(station["id"]))
        elif extraction.use_selected_station:
            selected_station_id = state.get("selected_station_id")
            if selected_station_id is None:
                return {
                    "missing_fields": ["station_query"],
                    "validation_message": (
                        "Mình chưa có trạm nào đang được chọn. Bạn hãy cho biết " "tên hoặc mã trạm muốn sạc."
                    ),
                    "next_action": "ask_missing_information",
                }
        if selected_station_id is not None:
            extracted["preferred_station_id"] = selected_station_id
            extracted["station_constraint"] = {
                "station_id": selected_station_id,
                "strength": extraction.station_constraint_strength or "required",
            }
        update: dict[str, Any] = {
            "extracted_data": extracted,
            # A station highlighted by an earlier map search is UI context,
            # not a charging preference for this request.
            "preferred_station_id": selected_station_id,
            "validation_message": None,
            "next_action": "resolve_vehicle",
        }
        if location_update is not None:
            update.update(location_update)
            update["next_action"] = "resolve_vehicle"
        if selected_station_id is not None:
            update["selected_station_id"] = selected_station_id
            update["preferred_station_id"] = selected_station_id
            update["pending_station_candidates"] = []
        return update
    except Exception as exc:
        return _unexpected_error(exc)


async def resolve_vehicle_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Validate the vehicle selected by the authenticated UI context."""

    try:
        user_id, db = _runtime(state, config)
        extracted = dict(state.get("extracted_data", {}))
        selected_vehicle_id = state.get("selected_vehicle_id")
        if selected_vehicle_id is None:
            return {
                "error_code": "vehicle_not_selected",
                "error_message": ("Bạn chưa chọn xe. Hãy chọn xe trên giao diện trước khi " "bắt đầu yêu cầu sạc."),
                "retryable": False,
                "next_action": "handle_error",
            }
        result = await list_user_vehicles.ainvoke(
            {
                "active_only": True,
                "available_for_new_request": True,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể xác thực xe đã chọn")
        if error:
            return error
        matches = [vehicle for vehicle in result.get("data", []) if str(vehicle.get("id")) == str(selected_vehicle_id)]
        if len(matches) != 1:
            return {
                "error_code": "selected_vehicle_unavailable",
                "error_message": (
                    "Xe đã chọn không còn khả dụng để tạo yêu cầu sạc mới. "
                    "Hãy chọn lại xe trên giao diện hoặc cập nhật lịch hiện tại."
                ),
                "retryable": False,
                "next_action": "handle_error",
            }
        vehicle_id = uuid.UUID(str(selected_vehicle_id))
        extracted["vehicle_id"] = vehicle_id
        return {
            "vehicle_id": vehicle_id,
            "extracted_data": extracted,
            "missing_fields": [],
            "next_action": "validate_required_data",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def list_user_vehicles_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Return the authenticated user's active vehicles without LLM inference."""

    try:
        user_id, db = _runtime(state, config)
        result = await list_user_vehicles.ainvoke({"active_only": True, "user_id": user_id, "db": db})
        error = _tool_error(result, "Không thể lấy danh sách xe")
        if error:
            return error
        vehicles = result.get("data", [])
        if not vehicles:
            message = "Bạn chưa có xe đang hoạt động trong tài khoản."
        else:
            lines = []
            for index, vehicle in enumerate(vehicles, start=1):
                name = _vehicle_label(vehicle)
                plate = vehicle.get("license_plate") or "chưa có biển số"
                capacity = vehicle.get("battery_capacity_kwh")
                current_soc = vehicle.get("current_soc")
                soc_text = (
                    f"pin hiện tại {_display_number(current_soc)}%"
                    if current_soc is not None
                    else "chưa có dữ liệu pin hiện tại"
                )
                lines.append(
                    f"{index}. {name} – {plate}, {soc_text}; "
                    f"dung lượng pin {_display_number(capacity)} kWh"
                )
            message = "Các xe đang hoạt động của bạn:\n" + "\n".join(lines)
        return {
            "messages": [AIMessage(content=message)],
            "tool_result": result,
            "next_action": "end",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def validate_required_data_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Validate conversational charging data before creating a domain request."""

    del config
    extracted = dict(state.get("extracted_data", {}))
    if state.get("vehicle_id") is not None:
        extracted["vehicle_id"] = state["vehicle_id"]
    missing = [field for field in REQUIRED_CHARGING_FIELDS if extracted.get(field) is None]
    if extracted.get("charge_immediately") is None:
        if extracted.get("departure_time") is not None:
            extracted["charge_immediately"] = False
        else:
            missing.append("charging_preference")
    if extracted.get("charge_immediately") is False and extracted.get("departure_time") is None:
        missing.append("departure_time")
    location = state.get("current_location") or {}
    if location.get("latitude") is None or location.get("longitude") is None:
        missing.append("current_location_text")
        validation_message = (
            "Bạn chưa cấp quyền vị trí cho trình duyệt. Hãy cấp quyền rồi thử "
            "lại, hoặc nhập địa chỉ/khu vực hiện tại để mình xác nhận."
            if state.get("location_permission_denied")
            else "Mình chưa nhận được vị trí thực từ trình duyệt. Hãy đợi định "
            "vị hoàn tất hoặc nhập địa chỉ/khu vực hiện tại để mình xác nhận."
        )
    else:
        validation_message = None
    current_soc = extracted.get("current_soc")
    target_soc = extracted.get("target_soc")
    if current_soc is not None and target_soc is not None and Decimal(str(target_soc)) <= Decimal(str(current_soc)):
        if Decimal(str(current_soc)) >= Decimal("100"):
            # A completed session records 100% as the last observation, but the
            # vehicle may have been driven since then. Preserve the requested
            # target and ask for a fresh current SoC so the dialogue can recover.
            extracted.pop("current_soc", None)
            if "current_soc" not in missing:
                missing.append("current_soc")
            validation_message = (
                "Lần cập nhật gần nhất xe ở mức 100%. Nếu xe đã di chuyển, "
                "hãy cho mình biết mức pin hiện tại để tiếp tục lập kế hoạch sạc."
            )
        else:
            extracted.pop("target_soc", None)
            if "target_soc" not in missing:
                missing.append("target_soc")
            validation_message = (
                f"Mức pin mục tiêu phải lớn hơn mức pin hiện tại {current_soc}%. "
                "Bạn muốn sạc lên bao nhiêu phần trăm?"
            )
    return {
        "extracted_data": extracted,
        "missing_fields": missing,
        "validation_message": validation_message,
        "next_action": "ask_missing_information" if missing else "create_charging_request",
    }


async def ask_missing_information_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Ask a concise follow-up containing only fields still required."""

    try:
        missing = state.get("missing_fields", [])
        validation_message = state.get("validation_message")
        if validation_message:
            clarification = clarification_update(state, missing, validation_message)
            return {
                "messages": [AIMessage(content=clarification.pop("message"))],
                "validation_message": None,
                "next_action": "wait_for_user",
                **clarification,
            }
        if "current_location_text" in missing:
            clarification = clarification_update(
                state,
                missing,
                "Mình chưa có vị trí để tìm trạm phù hợp. Bạn hãy nhập địa chỉ, khu đô thị hoặc địa điểm gần bạn.",
            )
            return {
                "messages": [AIMessage(content=clarification.pop("message"))],
                "next_action": "wait_for_user",
                **clarification,
            }
        if state.get("clarification_exhausted"):
            clarification = clarification_update(state, missing, "")
            return {
                "messages": [AIMessage(content=clarification.pop("message"))],
                "next_action": "wait_for_user",
                **clarification,
            }
        if set(missing) & PUBLIC_CHARGING_FIELDS:
            clarification = clarification_update(
                state,
                missing,
                "Bạn vui lòng cung cấp thêm thông tin sau để mình tiếp tục:",
            )
            return {
                "messages": [AIMessage(content=clarification.pop("message"))],
                "next_action": "wait_for_user",
                **clarification,
            }
        context = HumanMessage(
            content=json.dumps(
                {"missing_fields": missing},
                ensure_ascii=False,
                default=str,
            )
        )
        response = await _llm(config).ainvoke([SystemMessage(content=MISSING_INFORMATION_SYSTEM_PROMPT), context])
        clarification = clarification_update(state, missing, _content(response))
        return {
            "messages": [AIMessage(content=clarification.pop("message"))],
            "next_action": "wait_for_user",
            **clarification,
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def create_charging_request_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Call the charging-request tool after required data has been collected."""

    try:
        user_id, db = _runtime(state, config)
        data = state.get("extracted_data", {})
        current_location = state.get("current_location") or {}
        idempotency_key = state.get("create_request_idempotency_key")
        if not idempotency_key:
            idempotency_key = _create_request_idempotency_key(
                state,
                user_id,
                data,
                current_location,
            )
        result = await create_charging_request.ainvoke(
            {
                "vehicle_id": data["vehicle_id"],
                "current_soc": data["current_soc"],
                "target_soc": data["target_soc"],
                "departure_time": data.get("departure_time"),
                "charge_immediately": bool(data.get("charge_immediately")),
                "origin_latitude": current_location.get("latitude"),
                "origin_longitude": current_location.get("longitude"),
                "location_accuracy_m": current_location.get("accuracy_m"),
                "location_observed_at": current_location.get("observed_at"),
                "preferred_station_id": data.get("preferred_station_id"),
                "max_search_radius_km": state.get("max_search_radius_km") or 10,
                "idempotency_key": idempotency_key,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể tạo yêu cầu sạc")
        if error:
            return error
        request_id = uuid.UUID(str(result["data"]["id"]))
        return {
            "charging_request_id": request_id,
            "create_request_idempotency_key": idempotency_key,
            "tool_result": result,
            "next_action": "optimize_charging_request",
        }
    except Exception as exc:
        return _unexpected_error(exc)


__all__ = [
    "ask_missing_information_node",
    "create_charging_request_node",
    "extract_charging_request_node",
    "list_user_vehicles_node",
    "resolve_vehicle_node",
    "validate_required_data_node",
]
