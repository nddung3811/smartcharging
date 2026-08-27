"""Cancel Request agent nodes."""

import re
import uuid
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
from src.agents.prompts import CANCEL_CHARGING_REQUEST_EXTRACTION_SYSTEM_PROMPT
from src.agents.schemas import CancelChargingRequestExtraction, validate_pending_action
from src.agents.state import AgentState
from src.agents.tools import (
    cancel_charging_request,
    get_active_charging_session,
    list_updatable_charging_requests,
)


async def resolve_cancel_charging_request_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Resolve one owned non-terminal request before cancellation."""

    try:
        planned = planned_arguments(state, "cancel_charging_request")
        extraction = (
            CancelChargingRequestExtraction.model_validate(planned)
            if planned is not None
            else await _structured(
                state,
                config,
                CANCEL_CHARGING_REQUEST_EXTRACTION_SYSTEM_PROMPT,
                CancelChargingRequestExtraction,
            )
        )
        user_id, db = _runtime(state, config)
        result = await list_updatable_charging_requests.ainvoke({"user_id": user_id, "db": db})
        error = _tool_error(result, "Không thể lấy các yêu cầu sạc có thể hủy")
        if error:
            return error
        requests = list(result.get("data", []))
        if not requests:
            return {
                "error_code": "resource_not_found",
                "error_message": "Bạn không có yêu cầu sạc nào đang hoạt động để hủy.",
                "retryable": False,
                "next_action": "handle_error",
            }

        explicit_id = extraction.charging_request_id
        contextual_id = state.get("charging_request_id")
        latest = _latest_user_content(state).casefold().strip()
        compact = "".join(character for character in latest if character.isalnum())
        matches: list[dict[str, Any]] = []
        if explicit_id is not None:
            matches = [item for item in requests if str(item.get("id")) == str(explicit_id)]
        elif extraction.vehicle_id is not None:
            matches = [item for item in requests if str(item.get("vehicle_id")) == str(extraction.vehicle_id)]
        elif latest.isdigit() and 1 <= int(latest) <= len(requests):
            matches = [requests[int(latest) - 1]]
        else:
            for item in requests:
                name = _vehicle_label(item).casefold()
                plate = str(item.get("license_plate") or "").casefold()
                compact_plate = "".join(character for character in plate if character.isalnum())
                name_parts = re.findall(r"[a-z0-9]+", name)
                aliases = {"".join(name_parts[index:]) for index in range(len(name_parts))}
                if (
                    (name and name in latest)
                    or any(len(alias) >= 3 and alias in compact for alias in aliases)
                    or (compact_plate and compact_plate in compact)
                ):
                    matches.append(item)
            if not matches and contextual_id is not None:
                matches = [item for item in requests if str(item.get("id")) == str(contextual_id)]
            if not matches and len(requests) == 1:
                matches = requests

        if len(matches) == 1:
            request_id = uuid.UUID(str(matches[0]["id"]))
            return {
                "charging_request_id": request_id,
                "vehicle_id": uuid.UUID(str(matches[0]["vehicle_id"])),
                "missing_fields": [],
                "tool_result": {"ok": True, "data": matches[0]},
                "next_action": "cancel_charging_request",
            }
        if explicit_id is not None and not matches:
            return {
                "error_code": "resource_not_found",
                "error_message": "Không tìm thấy yêu cầu sạc đang hoạt động phù hợp.",
                "retryable": False,
                "next_action": "handle_error",
            }
        return {
            "missing_fields": ["charging_request_id"],
            "tool_result": {"ok": True, "data": requests},
            "next_action": "ask_cancel_charging_request_information",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def ask_cancel_charging_request_information_node(
    state: AgentState, config: Optional[RunnableConfig] = None
) -> dict[str, Any]:
    """Ask the user to disambiguate multiple cancellable requests."""

    del config
    options = (state.get("tool_result") or {}).get("data", [])
    lines = []
    for index, item in enumerate(options, start=1):
        name = _vehicle_label(item)
        plate = item.get("license_plate") or "chưa có biển số"
        deadline = _display_schedule_time(item.get("departure_time"))
        lines.append(f"{index}. {name} – {plate}, hạn {deadline}")
    message = "Bạn muốn hủy lịch nào?\n" + "\n".join(lines) + "\nHãy trả lời bằng số thứ tự, tên xe hoặc biển số."
    clarification = clarification_update(state, state.get("missing_fields", []), message)
    return {
        "messages": [AIMessage(content=clarification.pop("message"))],
        "next_action": "wait_for_user",
        **clarification,
        "dialogue_frame": dialogue_frame(
            "cancel_charging_request",
            awaiting="request_selection_for_cancel",
            expected_fields=state.get("missing_fields", []),
            base=clarification.get("dialogue_frame", {}),
        ),
    }


async def cancel_charging_request_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Cancel the current user's charging request through the domain tool."""

    try:
        user_id, db = _runtime(state, config)
        request_id = state.get("charging_request_id")
        if request_id is None:
            raise ValueError("charging_request_id is required")
        sessions_result = await get_active_charging_session.ainvoke({"user_id": user_id, "db": db})
        sessions_error = _tool_error(sessions_result, "Không thể kiểm tra phiên sạc đang chạy")
        if sessions_error:
            return sessions_error
        matching_sessions = [
            item for item in sessions_result.get("data", []) if str(item.get("request_id")) == str(request_id)
        ]
        if matching_sessions and matching_sessions[0].get("status") != "starting":
            active = matching_sessions[0]
            if active.get("status") not in {"charging", "paused"}:
                return {
                    "error_code": "invalid_state",
                    "error_message": (
                        "Phiên đã dừng cấp điện hoặc đang chờ rút đầu nối. "
                        "Vui lòng kết thúc phiên và trả trụ thay vì hủy lịch."
                    ),
                    "retryable": False,
                    "next_action": "handle_error",
                }
            return {
                "charging_session_id": uuid.UUID(str(active["id"])),
                "pending_action": validate_pending_action(
                    {
                        "action_type": "stop_charging",
                        "charging_session_id": str(active["id"]),
                        "proposed_value": {
                            "cancel_schedule": True,
                            "charging_request_id": str(request_id),
                            "charging_schedule_id": active.get("schedule_id"),
                        },
                        "current_power_kw": str(active.get("current_power_kw", "")),
                        "cancel_schedule": True,
                        "reason": "Người dùng yêu cầu hủy lịch có phiên sạc đang chạy",
                    }
                ),
                "next_action": "create_approval_request",
            }
        result = await cancel_charging_request.ainvoke(
            {
                "charging_request_id": request_id,
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể hủy yêu cầu sạc")
        if error:
            return error
        return {"tool_result": result, "next_action": "action_response"}
    except Exception as exc:
        return _unexpected_error(exc)


__all__ = [
    "ask_cancel_charging_request_information_node",
    "cancel_charging_request_node",
    "resolve_cancel_charging_request_node",
]
