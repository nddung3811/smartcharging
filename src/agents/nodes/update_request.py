"""Update Request agent nodes."""

import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from src.agents.dialogue import clarification_update, dialogue_frame
from src.agents.formatting import (
    display_schedule_time as _display_schedule_time,
)
from src.agents.formatting import (
    vehicle_label as _vehicle_label,
)
from src.agents.nodes._shared import (
    _latest_user_content,
    _runtime,
    _structured,
    _tool_error,
    _unexpected_error,
)
from src.agents.policy import planned_arguments
from src.agents.prompts import CHARGING_REQUEST_UPDATE_EXTRACTION_SYSTEM_PROMPT
from src.agents.schemas import ChargingRequestUpdateExtraction, validate_pending_action
from src.agents.state import AgentState
from src.agents.tools import (
    get_active_charging_session,
    list_updatable_charging_requests,
    update_charging_request,
)
from src.core.timezone import APP_TIMEZONE_NAME, local_now


async def extract_charging_request_update_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Extract only target/deadline changes for an existing request."""

    try:
        current_time = local_now()
        prompt = (
            f"{CHARGING_REQUEST_UPDATE_EXTRACTION_SYSTEM_PROMPT}\n\n"
            f"Thời điểm hiện tại là {current_time.isoformat()} "
            f"({APP_TIMEZONE_NAME}). departure_time phải kèm offset +07:00."
        )
        planned = planned_arguments(state, "update_charging_request")
        extraction = (
            ChargingRequestUpdateExtraction.model_validate(planned)
            if planned is not None
            else await _structured(state, config, prompt, ChargingRequestUpdateExtraction)
        )
        extracted = dict(state.get("extracted_data", {}))
        extracted.update(extraction.model_dump(exclude_none=True))
        update: dict[str, Any] = {
            "extracted_data": extracted,
            "validation_message": None,
            "next_action": "resolve_charging_request_update",
        }
        if extraction.charging_request_id is not None:
            update["charging_request_id"] = extraction.charging_request_id
        if extraction.vehicle_id is not None:
            update["vehicle_id"] = extraction.vehicle_id
        return update
    except Exception as exc:
        return _unexpected_error(exc)


async def resolve_charging_request_update_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Resolve exactly one owned non-terminal request without guessing."""

    try:
        user_id, db = _runtime(state, config)
        result = await list_updatable_charging_requests.ainvoke({"user_id": user_id, "db": db})
        error = _tool_error(result, "Không thể lấy các yêu cầu sạc có thể sửa")
        if error:
            return error
        requests = list(result.get("data", []))
        if not requests:
            return {
                "error_code": "resource_not_found",
                "error_message": "Bạn không có yêu cầu sạc nào đang hoạt động để cập nhật.",
                "retryable": False,
                "next_action": "handle_error",
            }

        extracted = dict(state.get("extracted_data", {}))
        explicit_id = extracted.get("charging_request_id")
        contextual_id = state.get("charging_request_id")
        vehicle_id = extracted.get("vehicle_id") or state.get("vehicle_id")
        latest = _latest_user_content(state).casefold().strip()
        compact = "".join(character for character in latest if character.isalnum())

        matches: list[dict[str, Any]] = []
        if explicit_id is not None:
            matches = [item for item in requests if str(item.get("id")) == str(explicit_id)]
        elif vehicle_id is not None:
            matches = [item for item in requests if str(item.get("vehicle_id")) == str(vehicle_id)]
        elif latest.isdigit() and 1 <= int(latest) <= len(requests):
            matches = [requests[int(latest) - 1]]
        else:
            for item in requests:
                name = _vehicle_label(item).casefold()
                plate = str(item.get("license_plate") or "").casefold()
                compact_name = "".join(character for character in name if character.isalnum())
                name_parts = re.findall(r"[a-z0-9]+", name)
                compact_aliases = {"".join(name_parts[index:]) for index in range(len(name_parts))}
                compact_plate = "".join(character for character in plate if character.isalnum())
                tokens = [
                    token for token in name.replace("-", " ").split() if len(token) >= 3 and token not in {"xe", "car"}
                ]
                if (
                    (name and name in latest)
                    or any(token in latest for token in tokens)
                    or (compact_name and compact_name in compact)
                    or any(len(alias) >= 3 and alias in compact for alias in compact_aliases)
                    or (compact_plate and compact_plate in compact)
                ):
                    matches.append(item)
            if not matches and contextual_id is not None:
                matches = [item for item in requests if str(item.get("id")) == str(contextual_id)]
            if not matches and len(requests) == 1:
                matches = requests

        if len(matches) == 1:
            request_id = uuid.UUID(str(matches[0]["id"]))
            extracted["charging_request_id"] = request_id
            return {
                "charging_request_id": request_id,
                "vehicle_id": uuid.UUID(str(matches[0]["vehicle_id"])),
                "extracted_data": extracted,
                "missing_fields": [],
                "tool_result": {"ok": True, "data": matches[0]},
                "next_action": "validate_charging_request_update",
            }
        if explicit_id is not None and not matches:
            return {
                "error_code": "resource_not_found",
                "error_message": "Không tìm thấy yêu cầu sạc đang hoạt động phù hợp.",
                "retryable": False,
                "next_action": "handle_error",
            }
        return {
            "extracted_data": extracted,
            "missing_fields": ["charging_request_id"],
            "tool_result": {"ok": True, "data": requests},
            "next_action": "ask_charging_request_update_information",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def validate_charging_request_update_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Validate mutable fields against the user-provided request SoC."""

    try:
        del config
        extracted = dict(state.get("extracted_data", {}))
        missing = []
        validation_message = None
        target_soc = extracted.get("target_soc")
        request_data = (state.get("tool_result") or {}).get("data", {})
        current_soc = request_data.get("current_soc")

        if target_soc is not None and current_soc is not None and Decimal(str(target_soc)) <= Decimal(str(current_soc)):
            extracted.pop("target_soc", None)
            missing.append("update_fields")
            validation_message = (
                f"Mức pin mục tiêu phải lớn hơn mức pin hiện tại {current_soc}%. "
                "Bạn muốn đổi mục tiêu thành bao nhiêu phần trăm?"
            )
        elif target_soc is None and extracted.get("departure_time") is None:
            missing.append("update_fields")
        return {
            "extracted_data": extracted,
            "missing_fields": missing,
            "validation_message": validation_message,
            "next_action": ("ask_charging_request_update_information" if missing else "update_charging_request"),
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def ask_charging_request_update_information_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Ask a deterministic follow-up for request choice or changed values."""

    del config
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
    if "charging_request_id" in missing:
        options = (state.get("tool_result") or {}).get("data", [])
        lines = []
        for index, item in enumerate(options, start=1):
            name = _vehicle_label(item)
            plate = item.get("license_plate") or "chưa có biển số"
            target = item.get("target_soc")
            deadline = _display_schedule_time(item.get("departure_time"))
            lines.append(f"{index}. {name} – {plate}, mục tiêu {target}%, hạn {deadline}")
        message = (
            "Bạn muốn sửa yêu cầu nào?\n" + "\n".join(lines) + "\nHãy trả lời bằng số thứ tự, tên xe hoặc biển số."
        )
    else:
        message = (
            "Bạn muốn đổi mức pin mục tiêu thành bao nhiêu phần trăm, " "deadline thành thời điểm nào, hoặc cả hai?"
        )
    clarification = clarification_update(state, missing, message)
    return {
        "messages": [AIMessage(content=clarification.pop("message"))],
        "next_action": "wait_for_user",
        **clarification,
        "dialogue_frame": dialogue_frame(
            "update_charging_request",
            awaiting="request_selection_for_update",
            expected_fields=missing,
            base=clarification.get("dialogue_frame", {}),
        ),
    }


async def update_charging_request_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Update in place, or request approval when a physical session exists."""

    try:
        user_id, db = _runtime(state, config)
        request_id = state.get("charging_request_id")
        if request_id is None:
            raise ValueError("charging_request_id is required")
        data = state.get("extracted_data", {})
        changes = {key: data[key] for key in ("target_soc", "departure_time") if data.get(key) is not None}
        sessions_result = await get_active_charging_session.ainvoke({"user_id": user_id, "db": db})
        sessions_error = _tool_error(sessions_result, "Không thể kiểm tra phiên sạc của yêu cầu")
        if sessions_error:
            return sessions_error
        matching_sessions = [
            item for item in sessions_result.get("data", []) if str(item.get("request_id")) == str(request_id)
        ]
        if matching_sessions:
            active = matching_sessions[0]
            if active.get("status") not in {"starting", "charging", "paused"}:
                return {
                    "error_code": "invalid_state",
                    "error_message": (
                        "Phiên sạc đã kết thúc cấp điện hoặc đang chờ rút đầu nối; "
                        "không thể sửa mục tiêu/deadline của yêu cầu này."
                    ),
                    "retryable": False,
                    "next_action": "handle_error",
                }
            proposed_value = {
                key: value.isoformat() if isinstance(value, datetime) else str(value) for key, value in changes.items()
            }
            return {
                "charging_session_id": uuid.UUID(str(active["id"])),
                "pending_action": validate_pending_action(
                    {
                        "action_type": "reschedule",
                        "charging_session_id": str(active["id"]),
                        "proposed_value": proposed_value,
                        "current_power_kw": str(active.get("current_power_kw", "")),
                        "reason": "Người dùng yêu cầu cập nhật mục tiêu hoặc deadline của lịch đã xác nhận",
                    }
                ),
                "next_action": "create_approval_request",
            }

        result = await update_charging_request.ainvoke(
            {
                "charging_request_id": request_id,
                "target_soc": changes.get("target_soc"),
                "departure_time": changes.get("departure_time"),
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể cập nhật yêu cầu sạc")
        if error:
            return error
        return {
            "tool_result": result,
            "next_action": "optimize_charging_request",
        }
    except Exception as exc:
        return _unexpected_error(exc)


__all__ = [
    "ask_charging_request_update_information_node",
    "extract_charging_request_update_node",
    "resolve_charging_request_update_node",
    "update_charging_request_node",
    "validate_charging_request_update_node",
]
