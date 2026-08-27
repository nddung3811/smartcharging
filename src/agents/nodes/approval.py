"""Approval agent nodes."""

import re
import uuid
from typing import Any, Optional

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from src.agents.dialogue import clarification_update, dialogue_frame
from src.agents.formatting import (
    display_schedule_time as _display_schedule_time,
)
from src.agents.formatting import (
    vehicle_label as _vehicle_label,
)
from src.agents.nodes._shared import (
    _configurable,
    _latest_user_content,
    _runtime,
    _structured,
    _tool_error,
    _unexpected_error,
)
from src.agents.policy import planned_arguments
from src.agents.schemas import (
    ApprovalResume,
    SensitiveActionExtraction,
    validate_pending_action,
)
from src.agents.state import AgentState
from src.agents.tools import approve_action, get_active_charging_session, reject_action
from src.agents.tools import create_approval_request as create_approval_request_tool

SENSITIVE_ACTION_EXTRACTION_PROMPT = """Trích xuất action nhạy cảm mà người dùng
muốn áp dụng cho phiên sạc đang chạy. Chỉ hỗ trợ reduce_power, pause_charging,
stop_charging và reschedule. Không tự tạo session ID hay giá trị đề xuất. Với
reduce_power phải trích xuất proposed_power_kw. Dữ liệu reschedule đặt trong
proposed_value. Yêu cầu rút đầu sạc dùng stop_charging; hệ thống sẽ bổ sung cờ
unplug_after_stop một cách xác định. Chỉ trả structured output theo schema."""


async def extract_sensitive_action_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Extract a sensitive action and resolve its owned active session."""

    try:
        planned = planned_arguments(state, "request_sensitive_action")
        if planned is not None and state.get("sensitive_action_draft"):
            planned = {
                **state["sensitive_action_draft"],
                **planned,
            }
        extraction = (
            SensitiveActionExtraction.model_validate(planned)
            if planned is not None
            else await _structured(state, config, SENSITIVE_ACTION_EXTRACTION_PROMPT, SensitiveActionExtraction)
        )
        user_id, db = _runtime(state, config)
        sessions_result = await get_active_charging_session.ainvoke({"user_id": user_id, "db": db})
        error = _tool_error(sessions_result, "Không thể tìm phiên sạc đang chạy")
        if error:
            return error
        sessions = sessions_result.get("data", [])
        if extraction.charging_session_id is not None:
            sessions = [item for item in sessions if item["id"] == str(extraction.charging_session_id)]
        latest = _latest_user_content(state).casefold().strip()
        compact = "".join(character for character in latest if character.isalnum())
        if len(sessions) > 1:
            selected = []
            if latest.isdigit() and 1 <= int(latest) <= len(sessions):
                selected = [sessions[int(latest) - 1]]
            else:
                for item in sessions:
                    label = _vehicle_label(item).casefold()
                    plate = str(item.get("license_plate") or "").casefold()
                    compact_plate = "".join(character for character in plate if character.isalnum())
                    if (label and label in latest) or (compact_plate and compact_plate in compact):
                        selected.append(item)
            if len(selected) == 1:
                sessions = selected
        if len(sessions) != 1:
            options = "\n".join(
                f"{index}. {_vehicle_label(item)} – " f"{item.get('license_plate') or 'chưa có biển số'}"
                for index, item in enumerate(sessions, start=1)
            )
            message = (
                "Bạn đang có nhiều phiên sạc. Hãy gửi lại yêu cầu kèm biển số " f"hoặc mẫu xe:\n{options}"
                if sessions
                else "Bạn không có phiên sạc nào đang chiếm trụ."
            )
            if not sessions:
                return {
                    "error_code": "active_session_not_resolved",
                    "error_message": message,
                    "retryable": False,
                    "next_action": "handle_error",
                }
            clarification = clarification_update(state, ["charging_session_id"], message)
            return {
                "messages": [AIMessage(content=clarification["message"])],
                "missing_fields": ["charging_session_id"],
                "dialogue_frame": dialogue_frame(
                    "request_sensitive_action",
                    awaiting="session_selection_for_action",
                    expected_fields=["charging_session_id"],
                    base=clarification.get("dialogue_frame"),
                ),
                "clarification_attempts": clarification["clarification_attempts"],
                "clarification_exhausted": clarification["clarification_exhausted"],
                "sensitive_action_draft": extraction.model_dump(mode="json", exclude_none=True),
                "next_action": "wait_for_user",
            }
        proposed_value = dict(extraction.proposed_value)
        if re.search(r"\b(rút|tháo|ngắt kết nối|trả trụ)\b", latest):
            proposed_value["unplug_after_stop"] = True
        if extraction.proposed_power_kw is not None:
            proposed_value["current_power_kw"] = str(extraction.proposed_power_kw)
        if extraction.action_type == "reduce_power" and "current_power_kw" not in proposed_value:
            raise ValueError("proposed_power_kw is required for reduce_power")
        if extraction.action_type == "reschedule" and not proposed_value:
            raise ValueError("proposed_value is required for reschedule")
        session_id = uuid.UUID(str(sessions[0]["id"]))
        pending_action = validate_pending_action(
            {
                "action_type": extraction.action_type,
                "charging_session_id": str(session_id),
                "proposed_value": proposed_value,
                "current_power_kw": str(sessions[0].get("current_power_kw", "")),
                "reason": extraction.reason or f"Người dùng yêu cầu {extraction.action_type}",
            }
        )
        return {
            "charging_session_id": session_id,
            "pending_action": pending_action,
            "sensitive_action_draft": None,
            "missing_fields": [],
            "next_action": "create_approval_request",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def create_approval_request_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Create one pending approval before entering the interrupt node."""

    if state.get("approval_request_id") and state.get("awaiting_approval"):
        return {"next_action": "request_approval"}
    try:
        user_id, db = _runtime(state, config)
        action = state.get("pending_action") or {}
        result = await create_approval_request_tool.ainvoke(
            {
                "action_type": action["action_type"],
                "reason": action["reason"],
                "proposed_value": action.get("proposed_value", {}),
                "charging_session_id": action["charging_session_id"],
                "conversation_id": _configurable(config).get("thread_id"),
                "station_id": action.get("station_id"),
                "trigger_source": state.get("trigger_source", "user"),
                "trigger_reason": state.get("event_type"),
                "trigger_context": state.get("trigger_context"),
                "expires_at": action.get("expires_at"),
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể tạo yêu cầu phê duyệt")
        if error:
            return error
        return {
            "approval_request_id": uuid.UUID(str(result["data"]["id"])),
            "tool_result": result,
            "awaiting_approval": True,
            "next_action": "request_approval",
        }
    except Exception as exc:
        return _unexpected_error(exc)


async def request_approval_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Pause the graph and resume only with a validated approve/reject decision."""

    del config
    action = state.get("pending_action") or {}
    action_type = action.get("action_type")
    proposed = action.get("proposed_value") or {}
    if action_type == "reduce_power":
        prefix = f"{action.get('reason')}. " if state.get("trigger_source") == "system" else ""
        message = (
            f"{prefix}Phiên đang sạc ở {action.get('current_power_kw')} kW. "
            f"Bạn có xác nhận giảm xuống {proposed.get('current_power_kw')} kW không?"
        )
    elif action_type == "stop_charging" and proposed.get("unplug_after_stop"):
        message = "Bạn có xác nhận rút đầu sạc, kết thúc phiên và trả trụ không?"
    elif action_type == "stop_charging" and action.get("cancel_schedule"):
        message = "Phiên sạc đang chạy. Bạn có xác nhận dừng phiên và hủy lịch sạc không?"
    elif action_type == "pause_charging":
        message = "Bạn có xác nhận tạm dừng phiên sạc đang chạy không?"
    elif action_type == "stop_charging":
        message = "Bạn có xác nhận dừng hẳn phiên sạc đang chạy không?"
    elif action_type == "reschedule":
        target = proposed.get("target_soc")
        departure = proposed.get("departure_time")
        details = []
        if target is not None:
            details.append(f"mức pin mục tiêu thành {target}%")
        if departure is not None:
            details.append(f"deadline thành {_display_schedule_time(departure)}")
        message = (
            "Lịch này đã được xác nhận hoặc đang có phiên sạc. " "Bạn có xác nhận " + " và ".join(details) + " không?"
        )
    else:
        message = "Hành động này cần bạn phê duyệt trước khi thực hiện."
    resume = ApprovalResume.model_validate(
        interrupt(
            {
                "kind": "approval_required",
                "action": action,
                "message": message,
            }
        )
    )
    return {
        "approval_decision": resume.decision,
        "approval_response_note": resume.response_note,
        "awaiting_approval": False,
        "next_action": "approve_action" if resume.decision == "approve" else "reject_action",
    }


async def approve_action_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Approve the pending approval request referenced by AgentState."""

    return await _approval_action_node(state, config, approve=True)


async def reject_action_node(state: AgentState, config: Optional[RunnableConfig] = None) -> dict[str, Any]:
    """Reject the pending approval request referenced by AgentState."""

    return await _approval_action_node(state, config, approve=False)


async def _approval_action_node(
    state: AgentState,
    config: Optional[RunnableConfig],
    *,
    approve: bool,
) -> dict[str, Any]:
    try:
        user_id, db = _runtime(state, config)
        approval_id = state.get("approval_request_id")
        if approval_id is None:
            raise ValueError("approval_request_id is required")
        selected_tool = approve_action if approve else reject_action
        result = await selected_tool.ainvoke(
            {
                "approval_request_id": approval_id,
                "response_note": state.get("approval_response_note"),
                "user_id": user_id,
                "db": db,
            }
        )
        error = _tool_error(result, "Không thể xử lý yêu cầu phê duyệt")
        if error:
            return error
        return {"tool_result": result, "next_action": "action_response"}
    except Exception as exc:
        return _unexpected_error(exc)


__all__ = [
    "approve_action_node",
    "create_approval_request_node",
    "extract_sensitive_action_node",
    "reject_action_node",
    "request_approval_node",
]
